import csv
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import app_v2

OLD_FIELDS = ["epoch", "timestamp", "miner", "th", "temp"]


def home_row(**overrides):
    row = {
        "name": "Bitaxe3", "online": True, "th": 1.12, "temp": 60.125, "vr_temp": 63.0,
        "freq": 550, "volt": 1150, "status": "STABLE", "thermal_status": "STABLE",
        "location_scope": "LOCAL", "telemetry_source": "LOCAL_API",
    }
    row.update(overrides)
    return row


def office_row(stale=False, **overrides):
    row = {
        "name": "Bitaxe8", "online": True, "th": 1.031, "temp": None, "vr_temp": None,
        "freq": None, "volt": None, "status": "OFF-SITE", "thermal_status": "COOLING",
        "location_scope": "OFF-SITE", "telemetry_source": "BRAIINS",
        "th_source": "BRAIINS_60M" if stale else "OFFICE_PI",
        "office": {"asic_temp": 70.25, "vr_temp": 72.0, "freq": 500,
                   "thermal_status": "STALE" if stale else "COOLING", "stale": stale},
    }
    row.update(overrides)
    return row


def read_rows(path):
    with path.open(newline="") as stream:
        reader = csv.DictReader(stream)
        return reader.fieldnames, list(reader)


class HistoryRowTests(unittest.TestCase):
    def test_online_home_miner_gets_every_column(self):
        row = app_v2.history_row(home_row(), 1.0, "t")
        self.assertEqual(row["temp"], 60.12)
        self.assertEqual(row["vr_temp"], 63.0)
        self.assertEqual(row["freq"], 550)
        self.assertEqual(row["volt"], 1150)
        self.assertEqual(row["thermal_state"], "STABLE")
        self.assertEqual(row["source"], "LOCAL_API")
        self.assertEqual(row["online"], "yes")

    def test_offline_home_miner_writes_blanks_not_zero(self):
        offline = home_row(online=False, th=0, temp=0, vr_temp=-1, freq=0, volt=0,
                           status="OFFLINE", thermal_status="OFFLINE")
        row = app_v2.history_row(offline, 1.0, "t")
        for field in ("temp", "vr_temp", "freq", "volt"):
            self.assertEqual(row[field], "", field)
        self.assertEqual(row["th"], 0)
        self.assertEqual(row["online"], "no")
        self.assertEqual(row["thermal_state"], "OFFLINE")

    def test_missing_vr_sensor_is_blank(self):
        self.assertEqual(app_v2.history_row(home_row(vr_temp=-1), 1.0, "t")["vr_temp"], "")

    def test_fresh_office_miner_uses_office_pi_readings(self):
        row = app_v2.history_row(office_row(), 1.0, "t")
        self.assertEqual(row["temp"], 70.25)
        self.assertEqual(row["vr_temp"], 72.0)
        self.assertEqual(row["freq"], 500)
        self.assertEqual(row["volt"], "")
        self.assertEqual(row["thermal_state"], "COOLING")
        self.assertEqual(row["source"], "OFFICE_PI")
        self.assertEqual(row["th"], 1.031)

    def test_stale_office_miner_does_not_repeat_old_readings(self):
        row = app_v2.history_row(office_row(stale=True, th=0.95), 1.0, "t")
        for field in ("temp", "vr_temp", "freq", "volt"):
            self.assertEqual(row[field], "", field)
        self.assertEqual(row["thermal_state"], "STALE")
        self.assertEqual(row["source"], "BRAIINS_60M")

    def test_no_pool_or_share_columns(self):
        self.assertEqual(app_v2.HISTORY_FIELDS, [
            "epoch", "timestamp", "miner", "th", "temp",
            "vr_temp", "freq", "volt", "thermal_state", "source", "online",
        ])


class HistoryFileTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "history_v2.csv"
        for name, value in (("HISTORY_PATH", self.path), ("LAST_HISTORY_WRITE", 0),
                            ("LAST_HISTORY_CLEANUP", 0)):
            patcher = patch.object(app_v2, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def write_old_file(self, rows):
        with self.path.open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=OLD_FIELDS)
            writer.writeheader()
            writer.writerows(rows)

    def test_new_file_gets_new_header(self):
        app_v2.record_history([home_row()])
        fields, rows = read_rows(self.path)
        self.assertEqual(fields, app_v2.HISTORY_FIELDS)
        self.assertEqual(rows[0]["volt"], "1150")

    def test_old_file_is_upgraded_keeping_recent_rows(self):
        now = time.time()
        self.write_old_file([
            {"epoch": now - 8 * 86400, "timestamp": "old", "miner": "Bitaxe3", "th": "1.0", "temp": "60"},
            {"epoch": now - 3600, "timestamp": "recent", "miner": "Bitaxe3", "th": "1.1", "temp": "61"},
        ])
        app_v2.record_history([home_row()])
        fields, rows = read_rows(self.path)
        self.assertEqual(fields, app_v2.HISTORY_FIELDS)
        self.assertEqual([row["timestamp"] for row in rows[:1]], ["recent"])
        self.assertEqual(rows[0]["temp"], "61")
        self.assertEqual(rows[0]["volt"], "")
        self.assertEqual(len(rows), 2)

    def test_performance_reads_upgraded_file(self):
        now = time.time()
        self.write_old_file([
            {"epoch": now - 60, "timestamp": "", "miner": "Bitaxe3", "th": "1.0", "temp": "60"},
        ])
        app_v2.record_history([home_row(th=1.2, temp=62.0)])
        with patch.object(app_v2, "load_miners", return_value=[{"name": "Bitaxe3"}]):
            perf = app_v2.get_performance({"miners": []})
        self.assertAlmostEqual(perf[0]["th_60m"], 1.1)
        self.assertAlmostEqual(perf[0]["temp_60m"], 61.0)

    def test_offline_rows_do_not_drag_temperature_average(self):
        app_v2.record_history([home_row(temp=60.0)])
        app_v2.LAST_HISTORY_WRITE = 0
        app_v2.record_history([home_row(online=False, th=0, temp=0, status="OFFLINE",
                                        thermal_status="OFFLINE")])
        with patch.object(app_v2, "load_miners", return_value=[{"name": "Bitaxe3"}]):
            perf = app_v2.get_performance({"miners": []})
        self.assertAlmostEqual(perf[0]["temp_60m"], 60.0)
        self.assertAlmostEqual(perf[0]["th_60m"], 0.56)

    def test_cleanup_runs_hourly_not_every_minute(self):
        app_v2.record_history([home_row()])
        with patch.object(app_v2, "cleanup_history") as cleanup:
            app_v2.LAST_HISTORY_WRITE = 0
            app_v2.LAST_HISTORY_CLEANUP = time.time()
            app_v2.record_history([home_row()])
            cleanup.assert_not_called()
            app_v2.LAST_HISTORY_WRITE = 0
            app_v2.LAST_HISTORY_CLEANUP = time.time() - 3601
            app_v2.record_history([home_row()])
            cleanup.assert_called_once()

    def test_failed_cleanup_leaves_original_file_intact(self):
        now = time.time()
        self.write_old_file([
            {"epoch": now - 60, "timestamp": "keep", "miner": "Bitaxe3", "th": "1.0", "temp": "60"},
        ])
        original = self.path.read_bytes()
        with patch.object(app_v2.os, "replace", side_effect=OSError("disk full")):
            app_v2.cleanup_history(now)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertFalse(self.path.with_name("history_v2.csv.tmp").exists())

    def test_never_appends_new_rows_under_old_header(self):
        self.write_old_file([
            {"epoch": time.time(), "timestamp": "", "miner": "Bitaxe3", "th": "1.0", "temp": "60"},
        ])
        original = self.path.read_bytes()
        with patch.object(app_v2, "cleanup_history"):
            app_v2.record_history([home_row()])
        self.assertEqual(self.path.read_bytes(), original)

    def test_alert_baselines_still_read_th(self):
        app_v2.record_history([home_row(th=1.25)])
        manager = app_v2.DiscordAlertManager(self.temp.name, self.path, Path(self.temp.name) / "none.db")
        self.assertEqual(manager._get_online_24h_averages(1, time.time()), {"Bitaxe3": 1.25})


if __name__ == "__main__":
    unittest.main()
