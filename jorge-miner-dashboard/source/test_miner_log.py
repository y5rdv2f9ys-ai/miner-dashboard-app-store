import contextlib
import io
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

from miner_log import DailyLog, migrate_legacy

TZ = ZoneInfo("America/Tegucigalpa")


def epoch(text):
    return datetime.strptime(text, "%Y-%m-%d %H:%M:%S").replace(tzinfo=TZ).timestamp()


class Clock:
    def __init__(self, text):
        self.now = epoch(text)

    def set(self, text):
        self.now = epoch(text)

    def __call__(self):
        return self.now


class DailyLogTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.clock = Clock("2026-12-09 08:30:00")
        self.log = DailyLog(self.temp.name, TZ, clock=self.clock)

    def read(self, day):
        return self.log.path_for(day).read_text()

    def test_lines_are_timestamped_into_todays_file(self):
        self.log.write("Bitaxe3 | HOLD (base)\n")
        self.assertEqual(self.read("2026-12-09"), "2026-12-09 08:30:00 | Bitaxe3 | HOLD (base)\n")

    def test_partial_writes_are_joined_and_blank_lines_dropped(self):
        self.log.write("Bitaxe3 | Temp ")
        self.log.write("60.1°C\n\n")
        self.log.write("\n==== THERMAL MODE 2026-12-09 08:30:00 ====\n")
        self.assertEqual(self.read("2026-12-09"),
                         "2026-12-09 08:30:00 | Bitaxe3 | Temp 60.1°C\n==== THERMAL MODE 2026-12-09 08:30:00 ====\n")

    def test_midnight_rolls_to_a_new_file(self):
        self.log.log("before")
        self.clock.set("2026-12-10 00:00:05")
        self.log.log("after")
        self.assertIn("before", self.read("2026-12-09"))
        self.assertNotIn("after", self.read("2026-12-09"))
        self.assertIn("2026-12-10 00:00:05 | after", self.read("2026-12-10"))

    def test_files_older_than_seven_days_are_deleted(self):
        self.log.dir.mkdir(parents=True)
        for day in ("2026-11-30", "2026-12-01", "2026-12-02", "2026-12-08"):
            self.log.path_for(day).write_text("x\n")
        (self.log.dir / "notes.txt").write_text("keep")
        self.log.log("today")
        days = [day for day, _ in self.log.files()]
        self.assertEqual(days, ["2026-12-02", "2026-12-08", "2026-12-09"])
        self.assertTrue((self.log.dir / "notes.txt").exists())

    def test_prune_runs_once_per_day_not_every_line(self):
        with patch.object(self.log, "prune", wraps=self.log.prune) as prune:
            for _ in range(5):
                self.log.log("line")
            self.assertEqual(prune.call_count, 1)
            self.clock.set("2026-12-10 00:01:00")
            self.log.log("line")
            self.assertEqual(prune.call_count, 2)

    def test_tail_spans_daily_files_and_drops_cut_line(self):
        self.log.log("day one line")
        self.clock.set("2026-12-10 01:00:00")
        self.log.log("day two line")
        lines = self.log.tail_text(65536)
        self.assertEqual([line.split(" | ", 1)[1] for line in lines], ["day one line", "day two line"])
        short = self.log.tail_text(20)
        self.assertTrue(all("day one" not in line for line in short))

    def test_clear_removes_daily_and_legacy_files(self):
        self.log.log("x")
        self.log.legacy_path().write_text("old")
        self.log.clear()
        self.assertEqual(self.log.files(), [])
        self.assertFalse(self.log.legacy_path().exists())

    def test_unwritable_directory_never_raises(self):
        blocked = Path(self.temp.name) / "logs"
        blocked.write_text("a file where the folder should be")
        self.log.log("still fine")  # must not raise into the thermal loop


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.log = DailyLog(self.temp.name, TZ, clock=Clock("2026-12-09 15:00:00"))

    def write_legacy(self, text):
        self.log.legacy_path().write_text(text)

    def test_keeps_only_last_seven_days_and_stamps_lines(self):
        self.write_legacy(
            "\n==== THERMAL MODE 2026-08-15 17:52:08 ====\n"
            "Bitaxe1 | HOLD (base)\n"
            "\n==== THERMAL MODE 2026-12-01 23:59:00 ====\n"
            "Bitaxe1 | dropped, older than 7 days\n"
            "\n==== THERMAL MODE 2026-12-02 00:00:30 ====\n"
            "Bitaxe1 | Temp 60.0°C\n"
            "Bitaxe1 | HOLD (base)\n"
            "\n==== THERMAL MODE 2026-12-09 14:59:00 ====\n"
            "DGB Core | AUTO RESUMED AFTER UNCLEAN SHUTDOWN\n"
        )
        result = migrate_legacy(self.log)
        self.assertEqual(result, {"days": ["2026-12-02", "2026-12-09"], "lines": 3})
        self.assertFalse(self.log.legacy_path().exists())
        self.assertEqual(
            self.log.path_for("2026-12-02").read_text(),
            "==== THERMAL MODE 2026-12-02 00:00:30 ====\n"
            "2026-12-02 00:00:30 | Bitaxe1 | Temp 60.0°C\n"
            "2026-12-02 00:00:30 | Bitaxe1 | HOLD (base)\n",
        )
        self.assertNotIn("dropped", "".join(p.read_text() for p in self.log.iter_files()))

    def test_lines_written_since_startup_stay_after_migrated_ones(self):
        self.log.log("new line")
        self.write_legacy("==== THERMAL MODE 2026-12-09 14:00:00 ====\nold line\n")
        migrate_legacy(self.log)
        text = self.log.path_for("2026-12-09").read_text()
        self.assertLess(text.index("old line"), text.index("new line"))

    def test_nothing_to_migrate(self):
        self.assertIsNone(migrate_legacy(self.log))

    def test_failure_keeps_old_file(self):
        self.write_legacy("==== THERMAL MODE 2026-12-09 14:00:00 ====\nold line\n")
        with patch("miner_log.os.replace", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                migrate_legacy(self.log)
        self.assertTrue(self.log.legacy_path().exists())


class ThermalLogLineTests(unittest.TestCase):
    """The thermal service's log output: pool on home lines, office lines."""

    @classmethod
    def setUpClass(cls):
        import miner_thermal_mode
        cls.tm = miner_thermal_mode

    def test_pool_label(self):
        self.assertEqual(self.tm.pool_label({"stratumURL": "sha256.unmineable.com", "stratumPort": 3333}),
                         "sha256.unmineable.com:3333")
        self.assertEqual(self.tm.pool_label({
            "stratumURL": "a", "stratumPort": 1, "isUsingFallbackStratum": 1,
            "fallbackStratumURL": "192.168.0.200", "fallbackStratumPort": 2018}),
            "192.168.0.200:2018 FALLBACK")
        self.assertEqual(self.tm.pool_label({}), "—")

    def test_home_stats_line_ends_with_pool(self):
        stats = {"temp": 60.1, "vr_temp": 63.0, "freq": 550, "volt": 1150, "th": 1.12,
                 "reject": 0.16, "sharesAccepted": 1, "sharesRejected": 0, "bestDiff": 1, "bestSessionDiff": 1,
                 "stratumURL": "us1.letsmine.it", "stratumPort": 3432}
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.tm.log_stats({"name": "Bitaxe403"}, stats)
        self.assertTrue(out.getvalue().startswith("Bitaxe403 | Temp 60.1°C | VR 63.0°C | Freq 550"))
        self.assertTrue(out.getvalue().rstrip().endswith("| Pool us1.letsmine.it:3432"))


class OfficeLoggerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import miner_thermal_mode
        cls.tm = miner_thermal_mode

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.dir = Path(self.temp.name)
        self.cache = self.dir / "office.json"
        self.braiins = self.dir / "braiins.json"
        self.now = 1_800_000_000.0
        self.logger = self.tm.OfficeLogger(self.cache, self.braiins, clock=lambda: self.now)
        patcher = patch.object(self.tm, "load_miners", return_value=[
            {"name": "Bitaxe8", "pool": "Braiins", "worker_name": "Bitaxe8"},
            {"name": "NQaxe", "pool": "Braiins", "worker_name": "NQaxe"},
        ])
        patcher.start()
        self.addCleanup(patcher.stop)

    def write_feed(self, updated, miners=None):
        miners = miners if miners is not None else [
            {"name": "Bitaxe8", "online": True, "asic_temp": 70.25, "vr_temp": 72.0, "frequency": 500,
             "hashrate_th": 1.031, "step": "COOLING", "step_level": 1, "steps_total": 3},
            {"name": "NQaxe", "online": True, "asic_temp": 65.9, "vr_temp": None, "frequency": 740,
             "hashrate_th": 6.038, "step": "BASE", "step_level": 0, "steps_total": 2},
            {"name": "SomeoneElse", "asic_temp": 1},
        ]
        self.cache.write_text(json.dumps({"fetched_at": updated, "data": {"updated_unix": updated, "miners": miners}}))

    def tick(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.logger.tick()
        return out.getvalue().splitlines()

    def test_one_line_per_miner_per_pi_update(self):
        self.write_feed(self.now - 120)
        self.braiins.write_text(json.dumps({"fetched_at": self.now - 30, "workers": [
            {"name": "Bitaxe8", "hash_rate_5m_th": 0.85, "hash_rate_60m_th": 1.06}]}))
        lines = self.tick()
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[0],
                         "Bitaxe8 | OFF-SITE Office Pi | Temp 70.2°C | VR 72.0°C | Freq 500 | TH 1.03 "
                         "| Step COOLING (1/3) | Online yes | Pool Braiins | Pool5m 0.85 | Pool60m 1.06 | Age 2m")
        self.assertIn("VR — ", lines[1])
        self.assertIn("Pool5m — | Pool60m —", lines[1])
        self.assertEqual(self.tick(), [])  # same Pi update: nothing repeated
        self.write_feed(self.now - 10)
        self.assertEqual(len(self.tick()), 2)

    def test_stale_logged_once_then_fresh_again(self):
        self.write_feed(self.now - 16 * 60)
        lines = self.tick()
        self.assertEqual(lines, ["Bitaxe8 | OFF-SITE Office Pi | STALE (data 16 min old)",
                                 "NQaxe | OFF-SITE Office Pi | STALE (data 16 min old)"])
        self.assertEqual(self.tick(), [])
        self.write_feed(self.now - 60)
        lines = self.tick()
        self.assertEqual(lines[0], "Office Pi | OFF-SITE | Office Pi data fresh again")
        self.assertEqual(len(lines), 3)

    def test_missing_cache_logs_once(self):
        self.assertEqual(self.tick(), ["Office Pi | OFF-SITE | STALE (no Office Pi data)"])
        self.assertEqual(self.tick(), [])

    def test_old_braiins_cache_is_ignored(self):
        self.write_feed(self.now - 60)
        self.braiins.write_text(json.dumps({"fetched_at": self.now - 3600, "workers": [
            {"name": "Bitaxe8", "hash_rate_5m_th": 9.9, "hash_rate_60m_th": 9.9}]}))
        self.assertNotIn("9.90", "\n".join(self.tick()))

    def test_office_lines_never_create_thermal_events(self):
        import app_v2
        self.write_feed(self.now - 60, [
            {"name": "Bitaxe8", "asic_temp": 71, "frequency": 500, "hashrate_th": 1, "step": "MAX COOLING",
             "step_level": 3, "steps_total": 3}])
        lines = [f"2026-12-09 08:00:00 | {line}" for line in self.tick()]
        with patch.object(app_v2.MINER_LOG, "tail_text", return_value=lines):
            self.assertEqual(app_v2.recent_thermal_events(), [])


class DownloadTests(unittest.TestCase):
    def setUp(self):
        import app_v2
        self.app = app_v2
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.log = DailyLog(self.temp.name, TZ, clock=Clock("2026-12-08 10:00:00"))
        self.log.log("first day")
        self.log.clock = Clock("2026-12-09 10:00:00")
        self.log.log("second day")
        patcher = patch.object(app_v2, "MINER_LOG", self.log)
        patcher.start()
        self.addCleanup(patcher.stop)

    def get(self, path):
        handler = self.app.Handler.__new__(self.app.Handler)
        handler.path = path
        handler.wfile = io.BytesIO()
        handler.headers = {}
        sent = {"headers": {}}
        handler.send_response = lambda status: sent.update(status=status)
        handler.send_header = lambda name, value: sent["headers"].update({name: value})
        handler.end_headers = lambda: None
        handler.do_GET()
        return sent, handler.wfile.getvalue()

    def test_download_all_days_in_order(self):
        sent, body = self.get("/download-log")
        self.assertEqual(sent["status"], 200)
        self.assertIn("miner_log_last_7_days.log", sent["headers"]["Content-Disposition"])
        text = body.decode()
        self.assertLess(text.index("first day"), text.index("second day"))
        self.assertEqual(int(sent["headers"]["Content-Length"]), len(body))

    def test_download_one_day(self):
        sent, body = self.get("/download-log?day=2026-12-09")
        self.assertIn("miner_log_2026-12-09.log", sent["headers"]["Content-Disposition"])
        self.assertNotIn(b"first day", body)
        self.assertIn(b"second day", body)

    def test_bad_day_is_rejected(self):
        sent, _ = self.get("/download-log?day=../../etc/passwd")
        self.assertEqual(sent["status"], 400)

    def test_logs_api_lists_days(self):
        sent, body = self.get("/api/logs")
        payload = json.loads(body)
        self.assertEqual([d["date"] for d in payload["days"]], ["2026-12-08", "2026-12-09"])
        self.assertEqual(payload["retention_days"], 7)


if __name__ == "__main__":
    unittest.main()
