"""Daily miner log files with a 7-day retention.

Both the thermal service and the dashboard append to the log. Every line gets a
local timestamp prefix and goes to logs/miner_log_YYYY-MM-DD.log. Files older
than RETENTION_DAYS are deleted automatically. Writers open, append and close
per line, so the two processes never hold a file the other one rotates.
"""
from datetime import datetime, timedelta
from pathlib import Path
import os
import re
import threading
import time

RETENTION_DAYS = 7
FILE_PREFIX = "miner_log_"
FILE_RE = re.compile(r"^miner_log_(\d{4}-\d{2}-\d{2})\.log$")
LEGACY_NAME = "miner_thermal_mode.log"
HEADER_PREFIX = "==== THERMAL MODE "
TIMESTAMP_FORMAT = "%Y-%m-%d %H:%M:%S"
TIMESTAMP_RE = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) \| ")


class DailyLog:
    def __init__(self, data_dir, tz, clock=time.time, retention_days=RETENTION_DAYS):
        self.data_dir = Path(data_dir)
        self.dir = self.data_dir / "logs"
        self.tz = tz
        self.clock = clock
        self.retention_days = retention_days
        self.lock = threading.Lock()
        self._pending = ""
        self._last_pruned_day = None

    # ---------- paths ----------
    def path_for(self, day):
        return self.dir / f"{FILE_PREFIX}{day}.log"

    def legacy_path(self):
        return self.data_dir / LEGACY_NAME

    def files(self):
        """Daily files, oldest first, as (day, path)."""
        try:
            entries = list(self.dir.iterdir())
        except OSError:
            return []
        found = []
        for path in entries:
            match = FILE_RE.match(path.name)
            if match and path.is_file():
                found.append((match.group(1), path))
        return sorted(found)

    def summary(self):
        items = []
        for day, path in self.files():
            try:
                size = path.stat().st_size
            except OSError:
                continue
            items.append({"date": day, "bytes": size})
        return items

    def total_bytes(self):
        return sum(item["bytes"] for item in self.summary())

    # ---------- writing ----------
    def _now(self):
        return datetime.fromtimestamp(self.clock(), self.tz)

    def write(self, data):
        """File-like write: buffers partial lines, stamps and appends full ones."""
        with self.lock:
            self._pending += data
            if "\n" not in self._pending:
                return len(data)
            *lines, self._pending = self._pending.split("\n")
            self._append_lines(lines)
        return len(data)

    def flush(self):
        return None

    def log(self, message):
        with self.lock:
            self._append_lines(str(message).split("\n"))

    def _append_lines(self, lines):
        now = self._now()
        stamp = now.strftime(TIMESTAMP_FORMAT)
        out = []
        for line in lines:
            line = line.rstrip("\r")
            if not line.strip():
                continue
            if line.startswith(HEADER_PREFIX):
                out.append(line)  # the cycle header already carries its own time
            else:
                out.append(f"{stamp} | {line}")
        if not out:
            return
        day = now.strftime("%Y-%m-%d")
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            with self.path_for(day).open("a", encoding="utf-8") as stream:
                stream.write("\n".join(out) + "\n")
        except OSError:
            return
        if self._last_pruned_day != day:
            self._last_pruned_day = day
            self.prune(now)

    # ---------- retention ----------
    def cutoff_day(self, now=None):
        now = now or self._now()
        return (now.date() - timedelta(days=self.retention_days)).isoformat()

    def prune(self, now=None):
        """Delete daily files older than the retention window. Today is never touched."""
        cutoff = self.cutoff_day(now)
        removed = []
        for day, path in self.files():
            if day < cutoff:
                try:
                    path.unlink()
                    removed.append(day)
                except OSError:
                    pass
        return removed

    def clear(self):
        with self.lock:
            for _, path in self.files():
                try:
                    path.unlink()
                except OSError:
                    pass
            try:
                self.legacy_path().unlink()
            except OSError:
                pass

    # ---------- reading ----------
    def tail_text(self, max_bytes=65536):
        """The last max_bytes of the log across daily files, oldest first."""
        chunks = []
        remaining = max_bytes
        truncated = False
        for _, path in reversed(self.files()):
            if remaining <= 0:
                truncated = True
                break
            try:
                with path.open("rb") as stream:
                    stream.seek(0, os.SEEK_END)
                    size = stream.tell()
                    start = max(0, size - remaining)
                    stream.seek(start)
                    chunks.append(stream.read())
                    if start > 0:
                        truncated = True
                    remaining -= size - start
            except OSError:
                continue
        text = b"".join(reversed(chunks)).decode("utf-8", errors="replace")
        lines = text.splitlines()
        if truncated and lines:
            lines = lines[1:]  # first line may be cut in half
        return lines

    def iter_files(self, day=None):
        """Paths to download: one day, or all days oldest first."""
        files = self.files()
        if day is None:
            return [path for _, path in files]
        return [path for found, path in files if found == day]


def migrate_legacy(log, keep_days=RETENTION_DAYS):
    """One-time split of the old single log into daily files (option B).

    Keeps only cycles from the last keep_days days, stamping each line with the
    time of the cycle header it belongs to, then deletes the old file. Returns a
    short summary, or None when there is nothing to migrate. On any error the
    old file is left in place so nothing is lost; migration retries next start.
    """
    legacy = log.legacy_path()
    if not legacy.exists():
        return None
    cutoff = log.cutoff_day()
    current_stamp = None
    current_day = None
    out = {}
    kept = 0
    with legacy.open("r", encoding="utf-8", errors="replace") as source:
        for raw in source:
            line = raw.rstrip("\n").rstrip("\r")
            if line.startswith(HEADER_PREFIX):
                stamp = line[len(HEADER_PREFIX):].split(" ====", 1)[0].strip()
                try:
                    datetime.strptime(stamp, TIMESTAMP_FORMAT)
                except ValueError:
                    continue
                current_stamp, current_day = stamp, stamp[:10]
                if current_day >= cutoff:
                    out.setdefault(current_day, []).append(line)
                continue
            if current_day is None or current_day < cutoff or not line.strip():
                continue
            out.setdefault(current_day, []).append(f"{current_stamp} | {line}")
            kept += 1

    log.dir.mkdir(parents=True, exist_ok=True)
    for day in sorted(out):
        target = log.path_for(day)
        temp = target.with_name(target.name + ".migrating")
        with temp.open("w", encoding="utf-8") as stream:
            stream.write("\n".join(out[day]) + "\n")
            if target.exists():
                # Lines written since startup belong after the migrated history.
                with target.open("r", encoding="utf-8", errors="replace") as existing:
                    stream.write(existing.read())
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, target)
    legacy.unlink()
    return {"days": sorted(out), "lines": kept}


def parse_line_time(line):
    """Split a stamped log line into (datetime string, rest) or (None, line)."""
    match = TIMESTAMP_RE.match(line)
    if not match:
        return None, line
    return match.group(1), line[match.end():]
