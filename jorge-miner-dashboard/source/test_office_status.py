import io
import json
import tempfile
import unittest
from pathlib import Path
from urllib.error import HTTPError, URLError

import miner_thermal_mode
import office_status
from office_status import OfficeStatusClient, apply_office_status

NOW = 1796763600
TOKEN = "fake-test-credential-not-real"


def payload(updated_unix=NOW - 60, bitaxe8_step="COOLING", noct_step="REDUCED"):
    return {
        "site": "office", "controller": "PiMiner-Bridge", "updated_unix": updated_unix,
        "miners": [
            {"name": "Bitaxe8", "online": True, "hashrate_th": 0.971, "asic_temp": 70.0, "vr_temp": 61.5, "frequency": 500, "step": bitaxe8_step, "steps_total": 3, "control": "thermal"},
            {"name": "NQaxe", "asic_temp": 64.75, "vr_temp": None, "step": "REDUCED", "steps_total": 2, "control": "thermal"},
            {"name": "NOctaxe", "online": False, "hashrate_th": 0, "asic_temp": 58.9, "step": noct_step, "control": "monitor"},
        ],
    }


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeOpener:
    def __init__(self, result):
        self.result = result
        self.requests = []

    def open(self, request, timeout=None):
        self.requests.append(request)
        if isinstance(self.result, Exception):
            raise self.result
        return FakeResponse(json.dumps(self.result).encode())


def fleet_rows():
    rows = [{"name": name, "location_scope": "OFF-SITE", "telemetry_source": "BRAIINS",
             "management": "UNMANAGED", "thermal_status": "UNMANAGED", "online": True,
             "th": 1.0, "hash_rate_60m_th": 0.9, "temp": None} for name in ("Bitaxe8", "NQaxe", "NOctaxe")]
    rows.append({"name": "Bitaxe1", "location_scope": "LOCAL", "telemetry_source": "LOCAL_API",
                 "management": "MANAGED", "thermal_status": "STABLE", "th": 1.1, "temp": 60.0})
    return rows


class OfficeStatusTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        (self.dir / ".office_github_token").write_text(TOKEN + "\n")

    def tearDown(self):
        self.tmp.cleanup()

    def client(self, result):
        return OfficeStatusClient(self.dir, opener=FakeOpener(result), clock=lambda: NOW)

    def test_request_uses_required_headers_and_trimmed_token(self):
        client = self.client(payload())
        self.assertTrue(client.fetch_once())
        request = client.opener.requests[0]
        self.assertEqual(request.get_header("Authorization"), f"Bearer {TOKEN}")
        self.assertEqual(request.get_header("Accept"), "application/vnd.github.raw+json")
        self.assertEqual(request.get_header("X-github-api-version"), "2022-11-28")

    def test_fresh_data_maps_steps_and_labels(self):
        client = self.client(payload())
        client.fetch_once()
        fleet = {row["name"]: row for row in apply_office_status(fleet_rows(), client.state())}
        self.assertEqual(fleet["Bitaxe8"]["office"]["thermal_status"], "COOLING")
        self.assertEqual(fleet["NQaxe"]["office"]["thermal_status"], "COOLING")  # REDUCED
        self.assertEqual(fleet["NOctaxe"]["office"]["thermal_status"], "STABLE")  # monitor
        self.assertEqual(fleet["Bitaxe8"]["office"]["note"], "Remote · Office Pi")
        self.assertEqual(fleet["Bitaxe8"]["office"]["asic_temp"], 70.0)
        self.assertEqual(fleet["Bitaxe8"]["office"]["freq"], 500.0)
        self.assertIsNone(fleet["NQaxe"]["office"]["freq"])
        self.assertEqual(fleet["Bitaxe8"]["office"]["vr_temp"], 61.5)
        self.assertIsNone(fleet["NQaxe"]["office"]["vr_temp"])    # null
        self.assertIsNone(fleet["NOctaxe"]["office"]["vr_temp"])  # missing
        self.assertFalse(fleet["Bitaxe8"]["office"]["stale"])

    def test_pool_report_passes_through_only_when_fresh(self):
        data = payload()
        data["miners"][0].update({"pool_host": "stratum.braiins.com", "pool_port": 3333,
                                  "pool_fallback": False, "pool_worker": "Bitaxe8", "stratumUser": "acct.Bitaxe8"})
        client = self.client(data)
        client.fetch_once()
        fleet = {row["name"]: row for row in apply_office_status(fleet_rows(), client.state())}
        self.assertEqual(fleet["Bitaxe8"]["office"]["pool_report"],
                         {"pool_host": "stratum.braiins.com", "pool_port": 3333,
                          "pool_fallback": False, "pool_worker": "Bitaxe8"})
        self.assertIsNone(fleet["NQaxe"]["office"]["pool_report"])  # older feed: no fields
        stale = self.client(dict(data, updated_unix=NOW - 3600))
        stale.fetch_once()
        fleet = {row["name"]: row for row in apply_office_status(fleet_rows(), stale.state())}
        self.assertIsNone(fleet["Bitaxe8"]["office"]["pool_report"])

    def test_step_mapping(self):
        for step, label in (("BASE", "STABLE"), ("COOLING", "COOLING"),
                            ("REDUCED", "COOLING"), ("MAX COOLING", "MAX COOLING")):
            self.assertEqual(office_status.office_thermal({"step": step, "control": "thermal"}), label)

    def test_vr_temp_is_display_only(self):
        for control, step in (("thermal", "BASE"), ("monitor", "BASE"), ("thermal", "COOLING")):
            cool = office_status.office_thermal({"step": step, "control": control, "vr_temp": 40.0})
            hot = office_status.office_thermal({"step": step, "control": control, "vr_temp": 120.0})
            self.assertEqual(cool, hot)
        client = self.client(payload())
        client.fetch_once()
        rows = fleet_rows()
        before = {row["name"]: row.get("vr_temp") for row in rows}
        fleet = {row["name"]: row for row in apply_office_status(rows, client.state())}
        for name, value in before.items():
            self.assertEqual(fleet[name].get("vr_temp"), value)
        self.assertEqual(office_status._vr_temp({"vr_temp": -1}), None)

    def test_fresh_hashrate_replaces_pool_th(self):
        client = self.client(payload())
        client.fetch_once()
        fleet = {row["name"]: row for row in apply_office_status(fleet_rows(), client.state())}
        self.assertEqual(fleet["Bitaxe8"]["th"], 0.971)
        self.assertEqual(fleet["Bitaxe8"]["th_source"], "OFFICE_PI")
        self.assertTrue(fleet["Bitaxe8"]["online"])
        self.assertEqual(fleet["Bitaxe8"]["status"], "OFF-SITE")
        self.assertFalse(fleet["Bitaxe8"]["office"]["th_stale"])
        # Office Pi says offline / 0 TH: inactive even if the pool still shows shares.
        self.assertEqual(fleet["NOctaxe"]["th"], 0.0)
        self.assertFalse(fleet["NOctaxe"]["online"])
        self.assertEqual(fleet["NOctaxe"]["status"], "OFF-SITE INACTIVE")
        # No hashrate_th in the feed: fall back to the Braiins 60m average.
        self.assertEqual(fleet["NQaxe"]["th"], 0.9)
        self.assertEqual(fleet["NQaxe"]["th_source"], "BRAIINS_60M")
        self.assertTrue(fleet["NQaxe"]["office"]["th_stale"])
        self.assertEqual(fleet["Bitaxe1"]["th"], 1.1)
        self.assertNotIn("th_source", fleet["Bitaxe1"])

    def test_stale_data_falls_back_to_pool_60m(self):
        client = self.client(payload(updated_unix=NOW - 16 * 60))
        client.fetch_once()
        row = apply_office_status(fleet_rows(), client.state())[0]
        self.assertEqual(row["th"], 0.9)
        self.assertEqual(row["th_source"], "BRAIINS_60M")
        self.assertTrue(row["office"]["th_stale"])
        self.assertTrue(row["online"])  # stale: keep pool-derived online state

    def test_temps_left_for_thermal_and_alerts(self):
        client = self.client(payload())
        client.fetch_once()
        fleet = {row["name"]: row for row in apply_office_status(fleet_rows(), client.state())}
        self.assertIsNone(fleet["Bitaxe8"]["temp"])
        self.assertNotIn("office", fleet["Bitaxe1"])
        self.assertEqual(fleet["Bitaxe1"]["thermal_status"], "STABLE")

    def test_old_data_is_stale(self):
        client = self.client(payload(updated_unix=NOW - 16 * 60))
        client.fetch_once()
        row = apply_office_status(fleet_rows(), client.state())[0]
        self.assertEqual(row["office"]["thermal_status"], "STALE")
        self.assertTrue(row["office"]["stale"])
        self.assertEqual(row["office"]["note"], "Office Pi data 16 min old")
        self.assertEqual(row["office"]["asic_temp"], 70.0)

    def test_fetch_failure_keeps_cache_but_marks_stale_and_hides_token(self):
        client = self.client(payload(updated_unix=NOW - 120))
        client.fetch_once()
        for error in (HTTPError(client.url, 401, "Bad credentials", {}, None), URLError(OSError("down"))):
            again = OfficeStatusClient(self.dir, opener=FakeOpener(error), clock=lambda: NOW)
            self.assertIsNotNone(again.data)  # loaded from cache
            self.assertFalse(again.fetch_once())
            state = again.state()
            self.assertTrue(state["stale"])
            row = apply_office_status(fleet_rows(), state)[0]
            self.assertEqual(row["office"]["thermal_status"], "STALE")
            self.assertEqual(row["office"]["note"], "Office Pi data 2 min old")
            self.assertNotIn(TOKEN, json.dumps(again.diagnostics()))
        self.assertNotIn(TOKEN, (self.dir / "office_status_cache.json").read_text())

    def test_no_token_and_no_cache(self):
        (self.dir / ".office_github_token").unlink()
        client = self.client(payload())
        self.assertFalse(client.fetch_once())
        row = apply_office_status(fleet_rows(), client.state())[0]
        self.assertEqual(row["office"]["thermal_status"], "STALE")
        self.assertEqual(row["office"]["note"], "Office Pi data unavailable")
        self.assertIsNone(row["office"]["asic_temp"])
        self.assertFalse(client.diagnostics()["configured"])

    def test_invalid_payload_rejected(self):
        client = self.client({"miners": "nope"})
        self.assertFalse(client.fetch_once())
        self.assertIsNone(client.data)

    def test_home_thermal_loop_never_targets_office_miners(self):
        config = json.loads((Path(__file__).parent / "miners_v2.json").read_text())
        office_rows = [{"name": n, "telemetry_source": "BRAIINS", "enabled": False,
                        "location_scope": "OFF-SITE"} for n in office_status.OFFICE_MINERS]
        for miner in office_rows + [m for m in config if m.get("name") in office_status.OFFICE_MINERS]:
            self.assertFalse(miner_thermal_mode.thermal_eligible(miner))


if __name__ == "__main__":
    unittest.main()
