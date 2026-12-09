#!/usr/bin/env python3
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from miner_api import apply_settings, normalized_stats
from miner_log import DailyLog, migrate_legacy
from miner_telemetry import get_hashrate_th, get_reject_pct
from office_status import OFFICE_MINERS, STALE_AFTER_SECONDS
from thermal_locks import active_lock_for, load_locks, lock_reason

APP_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("MINER_DASHBOARD_DATA_DIR", APP_DIR))
DATA_DIR.mkdir(parents=True, exist_ok=True)

CHECK_INTERVAL = int(os.environ.get("THERMAL_CHECK_INTERVAL", "60"))
FREQUENCY_TOLERANCE_MHZ = int(os.environ.get("THERMAL_FREQUENCY_TOLERANCE_MHZ", "10"))
VOLTAGE_TOLERANCE_MV = int(os.environ.get("THERMAL_VOLTAGE_TOLERANCE_MV", "75"))
REQUEST_TIMEOUT = 5
CONFIG_PATH = DATA_DIR / "miners_v2.json"
LOCKS_PATH = DATA_DIR / "thermal_locks.json"
HEARTBEAT_PATH = DATA_DIR / "thermal_heartbeat"
TZ = ZoneInfo("America/Tegucigalpa")
OFFICE_CACHE_PATH = DATA_DIR / "office_status_cache.json"
BRAIINS_CACHE_PATH = DATA_DIR / "braiins_workers_cache.json"
BRAIINS_CACHE_MAX_AGE = 10 * 60

class Tee:
    def __init__(self, *streams):
        self.streams = streams

    def write(self, data):
        for stream in self.streams:
            stream.write(data)
            stream.flush()

    def flush(self):
        for stream in self.streams:
            stream.flush()


# Daily files in DATA_DIR/logs, 7-day retention, each line timestamped.
DAILY_LOG = DailyLog(DATA_DIR, TZ)
sys.stdout = Tee(sys.stdout, DAILY_LOG)
sys.stderr = Tee(sys.stderr, DAILY_LOG)


def load_miners():
    with CONFIG_PATH.open("r") as f:
        return json.load(f)

# Office miners are controlled by the office Pi; this loop must never command them.
OFFICE_PI_MINERS = {name.casefold() for name in OFFICE_MINERS}


def thermal_eligible(miner):
    if str(miner.get("name") or "").strip().casefold() in OFFICE_PI_MINERS:
        return False
    return str(miner.get("telemetry_source") or "LOCAL_API").upper() == "LOCAL_API" and miner.get("enabled", True)


def should_skip_for_lock(miner, locks):
    lock = active_lock_for(miner["name"], locks)
    if not lock:
        return False
    print(f"{miner['name']} | SKIP thermal lock ({lock_reason(lock)})", flush=True)
    return True


def human_diff(value):
    try:
        value = float(value)
    except (TypeError, ValueError):
        return str(value)

    units = ["", "K", "M", "G", "T", "P"]
    unit = 0
    while value >= 1000 and unit < len(units) - 1:
        value /= 1000.0
        unit += 1
    return f"{value:.2f}{units[unit]}"


def get_stats(miner):
    return normalized_stats(miner, timeout=REQUEST_TIMEOUT)


def state_profile(miner, state):
    base_volt = miner.get("base_volt")
    frequency = miner[f"{state}_freq"]
    voltage = miner.get(f"{state}_volt", base_volt)
    return int(frequency), int(voltage)


def apply_profile(miner, frequency, voltage):
    apply_settings(miner, frequency=frequency, voltage=voltage, timeout=REQUEST_TIMEOUT)


def profile_matches(stats, frequency, voltage):
    return (
        abs(float(stats["freq"]) - float(frequency)) <= FREQUENCY_TOLERANCE_MHZ
        and abs(float(stats["volt"]) - float(voltage)) <= VOLTAGE_TOLERANCE_MV
    )


def pool_label(stats):
    """The pool the miner reports it is mining on, as host:port."""
    fallback = str(stats.get("isUsingFallbackStratum", "")).strip().lower() in ("1", "true")
    url = stats.get("fallbackStratumURL" if fallback else "stratumURL")
    port = stats.get("fallbackStratumPort" if fallback else "stratumPort")
    if not url:
        return "—"
    label = f"{url}:{port}" if port not in (None, "", 0) else str(url)
    return f"{label} FALLBACK" if fallback else label


def log_stats(miner, stats):
    accepted = stats.get("sharesAccepted", stats.get("accepted", stats.get("validShares", 0)))
    rejected = stats.get("sharesRejected", stats.get("rejected", stats.get("invalidShares", 0)))
    best_diff = stats.get(
        "bestDiff",
        stats.get("bestDifficulty", stats.get("bestShare", stats.get("bestShareDiff", "NA"))),
    )
    session_diff = stats.get("bestSessionDiff", stats.get("bestSessionDifficulty", "NA"))
    print(
        f"{miner['name']} | Temp {stats['temp']:.1f}°C | VR {stats['vr_temp']:.1f}°C "
        f"| Freq {stats['freq']} | Volt {stats['volt']} | TH {get_hashrate_th(stats):.2f} "
        f"| Reject {get_reject_pct(stats):.2f}% | Accepted {accepted} | Rejected {rejected} "
        f"| BestDiff {human_diff(best_diff)} | SessionDiff {human_diff(session_diff)} "
        f"| Pool {pool_label(stats)}",
        flush=True,
    )


def _number(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number and abs(number) != float("inf") else None


def _fmt(value, digits, suffix=""):
    number = _number(value)
    if number is None or number < 0:
        return "—"
    return f"{number:.{digits}f}{suffix}"


class OfficeLogger:
    """Logs the Office Pi miners from the dashboard's cached feed. Read-only:
    it never contacts or controls the office miners."""

    def __init__(self, cache_path=None, braiins_path=None, clock=time.time):
        self.cache_path = cache_path or OFFICE_CACHE_PATH
        self.braiins_path = braiins_path or BRAIINS_CACHE_PATH
        self.clock = clock
        self.last_updated = None
        self.stale = None

    def _read(self, path):
        try:
            return json.loads(path.read_text())
        except (OSError, ValueError):
            return None

    def _braiins_workers(self, now):
        cached = self._read(self.braiins_path) or {}
        fetched = _number(cached.get("fetched_at"))
        if fetched is None or now - fetched > BRAIINS_CACHE_MAX_AGE:
            return {}
        return {str(w.get("name", "")).casefold(): w for w in cached.get("workers", []) or []
                if isinstance(w, dict)}

    def _config(self):
        try:
            return {str(m.get("name", "")).casefold(): m for m in load_miners()}
        except Exception:
            return {}

    def tick(self):
        now = self.clock()
        cached = self._read(self.cache_path) or {}
        data = cached.get("data") if isinstance(cached.get("data"), dict) else {}
        updated = _number(data.get("updated_unix"))
        entries = [e for e in data.get("miners", []) or []
                   if isinstance(e, dict) and str(e.get("name", "")) in OFFICE_MINERS]
        if updated is None or not entries:
            if self.stale is not True:
                print("Office Pi | OFF-SITE | STALE (no Office Pi data)", flush=True)
            self.stale = True
            return
        age = max(0, now - updated)
        if age > STALE_AFTER_SECONDS:
            if self.stale is not True:
                for entry in entries:
                    print(f"{entry['name']} | OFF-SITE Office Pi | STALE (data {int(age // 60)} min old)", flush=True)
            self.stale = True
            return
        if self.stale is True:
            print("Office Pi | OFF-SITE | Office Pi data fresh again", flush=True)
        self.stale = False
        if updated == self.last_updated:
            return
        self.last_updated = updated
        braiins = self._braiins_workers(now)
        config = self._config()
        for entry in entries:
            name = entry["name"]
            miner = config.get(name.casefold(), {})
            worker = braiins.get(str(miner.get("worker_name") or name).casefold(), {})
            step = str(entry.get("step") or "—")
            level, total = entry.get("step_level"), entry.get("steps_total")
            if level is not None and total is not None:
                step = f"{step} ({level}/{total})"
            online = "yes" if entry.get("online") is not False else "no"
            print(
                f"{name} | OFF-SITE Office Pi | Temp {_fmt(entry.get('asic_temp'), 1, '°C')} "
                f"| VR {_fmt(entry.get('vr_temp'), 1, '°C')} | Freq {_fmt(entry.get('frequency'), 0)} "
                f"| TH {_fmt(entry.get('hashrate_th'), 2)} | Step {step} | Online {online} "
                f"| Pool {miner.get('pool') or '—'} | Pool5m {_fmt(worker.get('hash_rate_5m_th'), 2)} "
                f"| Pool60m {_fmt(worker.get('hash_rate_60m_th'), 2)} | Age {int(age // 60)}m",
                flush=True,
            )


def manage_miner(miner, states):
    name = miner["name"]
    try:
        stats = get_stats(miner)
        log_stats(miner, stats)
    except Exception as error:
        print(f"{name} | ERROR reading stats: {error}", flush=True)
        return

    temp = stats["temp"]
    frequency = stats["freq"]
    current_state = states.get(name, "base")

    try:
        if temp >= miner["critical_temp"]:
            target_freq, target_volt = state_profile(miner, "critical")
            if not profile_matches(stats, target_freq, target_volt):
                print(f"{name} | CRITICAL -> lowering", flush=True)
                apply_profile(miner, target_freq, target_volt)
            else:
                print(f"{name} | HOLD (critical)", flush=True)
            states[name] = "critical"
        elif temp >= miner["warn_temp"]:
            target_freq, target_volt = state_profile(miner, "hot")
            if not profile_matches(stats, target_freq, target_volt):
                print(f"{name} | HOT -> reducing", flush=True)
                apply_profile(miner, target_freq, target_volt)
            else:
                print(f"{name} | HOLD (hot)", flush=True)
            states[name] = "hot"
        elif temp <= miner["recover_temp"] and (
            current_state != "base" or not profile_matches(stats, *state_profile(miner, "base"))
        ):
            print(f"{name} | COOL -> restoring", flush=True)
            apply_profile(miner, *state_profile(miner, "base"))
            states[name] = "base"
        elif frequency < miner["base_freq"]:
            print(f"{name} | HOLD (reduced)", flush=True)
        else:
            print(f"{name} | HOLD ({current_state})", flush=True)
    except Exception as error:
        print(f"{name} | ERROR applying settings: {error}", flush=True)


def migrate_old_log():
    try:
        result = migrate_legacy(DAILY_LOG)
        if result:
            print(f"Log migration: kept {result['lines']} lines from the last 7 days "
                  f"({', '.join(result['days'])}); old single log removed", flush=True)
    except Exception as error:
        # Never block thermal management; the old log stays and migration retries next start.
        print(f"Log migration error: {error}", flush=True)


def main():
    states = {}
    HEARTBEAT_PATH.touch()
    migrate_old_log()
    office_logger = OfficeLogger()
    while True:
        HEARTBEAT_PATH.touch()
        print(f"\n==== THERMAL MODE {datetime.now(TZ):%Y-%m-%d %H:%M:%S} ====", flush=True)
        try:
            miners = load_miners()
        except Exception as error:
            print(f"CONFIG ERROR: {error}", flush=True)
            time.sleep(CHECK_INTERVAL)
            continue

        locks = load_locks(LOCKS_PATH)
        for miner in miners:
            if thermal_eligible(miner) and not should_skip_for_lock(miner, locks):
                manage_miner(miner, states)
        try:
            office_logger.tick()
        except Exception as error:
            print(f"Office Pi | OFF-SITE | log error: {error}", flush=True)
        HEARTBEAT_PATH.touch()
        time.sleep(CHECK_INTERVAL)


if __name__ == "__main__":
    main()
