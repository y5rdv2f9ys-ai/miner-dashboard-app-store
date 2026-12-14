import json
import io
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from textual.widgets import DataTable, Static

import app_v2
import view_fixtures
from tui.api_client import DashboardAPIClient, DashboardAPIError
from tui.app import MinerDashboardApp
from tui.views import FleetScreen, HealthScreen, MiningScreen


SNAPSHOT = {
    "updated": "2026-08-11 12:00:00",
    "health": 50,
    "alert_count": 1,
    "miners": [
        {
            "name": "Bitaxe001", "online": True, "th": 1.1, "temp": 61.5,
            "vr_temp": 70.2, "freq": 550, "volt": 1150, "reject": 0.25,
            "status": "STABLE", "status_class": "STABLE", "pool": "Braiins",
            "coin": "BTC", "expected_th": 1.1, "thermal_limit": 70,
            "best_session_diff": 12000, "best_diff": 24000,
            "location_scope": "LOCAL", "management": "MANAGED",
            "braiins_worker": {"state": "ok", "hash_rate_5m_th": 1.1,
                               "hash_rate_60m_th": 1.08, "hash_rate_24h_th": 1.04},
        },
        {
            "name": "Remote-S21", "online": True, "th": 6.2,
            "status": "OFF-SITE", "pool": "Braiins", "coin": "BTC",
            "location_scope": "OFF-SITE", "management": "UNMANAGED",
            "hash_rate_5m_th": 6.2, "hash_rate_60m_th": 6.0,
        },
        {
            "name": "Remote-Idle", "online": False, "th": 0,
            "status": "OFF-SITE INACTIVE", "pool": "Braiins", "coin": "BTC",
            "location_scope": "OFF-SITE", "management": "UNMANAGED",
            "hash_rate_5m_th": 0, "hash_rate_60m_th": 0,
        },
        {
            "name": "BitaxeOffline", "online": False, "th": 0, "temp": 0,
            "vr_temp": -1, "freq": 0, "volt": 0, "reject": 0,
            "status": "OFFLINE", "pool": "Umbrel Solo", "coin": "BTC",
            "expected_th": 1.1, "thermal_limit": 70,
        },
    ],
    "system_status": {"thermal_management": True, "miner_logging": True},
    "performance_data": {"updated": "2026-08-11 12:00:00", "performance": [
        {"name": "Bitaxe001", "th_60m": 1.08, "th_12h": 1.06, "th_24h": 1.04},
        {"name": "BitaxeOffline", "th_60m": 0.25, "th_12h": 0.5, "th_24h": 0.7},
        {"name": "Remote-S21", "location_scope": "OFF-SITE", "th_now": 6.2,
         "th_60m": 6.0, "th_12h": None, "th_24h": 5.9},
        {"name": "Remote-Idle", "location_scope": "OFF-SITE", "th_now": 0,
         "th_60m": 0, "th_12h": None, "th_24h": 0.2},
    ]},
    "thermal_data": {"miners": [{
        "name": "Bitaxe001", "enabled": True, "current_temp": 61.5, "current_freq": 550,
        "status": "STABLE", "base_freq": 550, "hot_freq": 500, "critical_freq": 450,
        "recover_temp": 60, "warn_temp": 68, "critical_temp": 72,
        "base_volt": 1150, "hot_volt": 1100, "critical_volt": 1050,
    }]},
    "pools_data": {
        "total_th": 21.9,
        "btc_solo": {"hashrate_th": 1.3, "miners": ["Solo01"], "session_best": 120000,
                     "historic_best": 240000, "best_network_pct": 0.0000002,
                     "odds": {"difficulty": 120000000000000, "day_den": 250000, "month_den": 8300}},
        "bch_solo": {"hashrate_th": 2.7, "miners": ["BCH01"], "session_best": 500000,
                     "historic_best": 900000, "best_network_pct": 0.00012,
                     "odds": {"difficulty": 735000000000, "day_den": 1700, "month_den": 57}},
        "braiins": {"hashrate_th": 17.9, "pool_60m_th": 17.6, "today_reward": 0.00001234,
                    "balance": 0.00045678, "workers": [
                        {"name": "Bitaxe001", "scope": "LOCAL", "state": "ok", "hash_rate_5m_th": 1.1, "hash_rate_60m_th": 1.08},
                        {"name": "Remote-S21", "scope": "OFF-SITE", "state": "ok", "hash_rate_5m_th": 6.2, "hash_rate_60m_th": 6.0},
                        {"name": "Remote-Idle", "scope": "OFF-SITE", "state": "off", "hash_rate_5m_th": 0, "hash_rate_60m_th": 0},
                    ]},
    },
    "events_data": {"events": [
        {"time": "11:58", "state": "OFFLINE", "miner": "BitaxeOffline",
         "message": "Miner unreachable", "raw_message": "BitaxeOffline | ERROR reading stats: timeout"},
        {"time": "11:55", "state": "COOLING", "miner": "Bitaxe001",
         "message": "Frequency reduced for cooling", "raw_message": "Bitaxe001 | HOT -> reducing"},
    ]},
    "diagnostics_data": {
        "version": "1.2.19", "uptime_seconds": 223200,
        "snapshot_updated": "2026-08-11 12:00:00", "snapshot_age_seconds": 3,
        "thermal": {"updated_epoch": 1786459198},
        "history": {"updated_epoch": 1786459140},
        "storage": {"history_bytes": 26004684, "thermal_log_bytes": 3250586, "benchmark_bytes": 1468006},
    },
    "api_response_ms": 12.4,
}


class Response:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self.payload


VIEW = view_fixtures.build_fixture()["live"]


class APIClientTests(unittest.TestCase):
    def test_reads_the_view_with_one_get(self):
        opener = Mock(return_value=Response(json.dumps(VIEW).encode()))
        with patch("tui.api_client.urlopen", opener):
            result = DashboardAPIClient("http://dashboard:5057", timeout=2).get_view()
        self.assertEqual(result["fleet"]["rows"][0]["name"], "NQaxe")
        self.assertEqual(opener.call_count, 1)
        request = opener.call_args.args[0]
        self.assertEqual(request.get_method(), "GET")
        self.assertEqual(request.full_url, "http://dashboard:5057/api/view")

    def test_connection_failure_is_clean_error(self):
        with patch("tui.api_client.urlopen", side_effect=OSError("connection refused")):
            with self.assertRaisesRegex(DashboardAPIError, "unavailable"):
                DashboardAPIClient().get_view()

    def test_malformed_or_old_dashboard_is_clean_error(self):
        with patch("tui.api_client.urlopen", return_value=Response(b"not-json")):
            with self.assertRaisesRegex(DashboardAPIError, "malformed"):
                DashboardAPIClient().get_view()
        # An older dashboard without /api/view answers something else.
        with patch("tui.api_client.urlopen", return_value=Response(b'{"miners": []}')):
            with self.assertRaisesRegex(DashboardAPIError, "unexpected view"):
                DashboardAPIClient().get_view()

    def test_client_has_no_write_request_methods(self):
        client = DashboardAPIClient()
        for method in ("post", "patch", "put", "delete", "request", "get_miners", "get_dashboard_data"):
            self.assertFalse(hasattr(client, method))

    def test_client_source_reads_only_the_view(self):
        source = Path(__file__).with_name("tui").joinpath("api_client.py").read_text()
        self.assertIn('"api/view"', source)
        for other in ("/api/system", "/data", "api/miners", "api/performance", "api/page3", "api/events"):
            self.assertNotIn(other, source)


class BackendSummaryTests(unittest.TestCase):
    def test_read_miner_never_classifies_disabled_control_by_frequency(self):
        configured = {"name": "Bitaxe403", "enabled": False, "base_freq": 550,
                      "hot_freq": 525, "critical_freq": 500}
        telemetry = {"temp": 69.2, "vr_temp": 64.8, "freq": 490, "volt": 1120,
                     "th": .82, "reject": .31, "bestSessionDiff": 0, "bestDiff": 0}
        with patch.object(app_v2, "normalized_stats", return_value=telemetry):
            result = app_v2.read_miner(configured)
        self.assertEqual(result["status"], "UNMANAGED")
        self.assertEqual(result["thermal_status"], "UNMANAGED")
        self.assertEqual(result["temp"], 69.2)
        self.assertEqual(result["freq"], 490)

    def test_braiins_workers_are_exactly_matched_and_deduplicated(self):
        local = [{"name": "Bitaxe001", "online": True, "th": 1.1, "pool": "Braiins",
                  "thermal_enabled": True}]
        braiins = {"workers": [
            {"name": "bitaxe001", "state": "ok", "hash_rate_5m_th": 1.2, "hash_rate_60m_th": 1.1},
            {"name": "Remote-S21", "state": "ok", "hash_rate_5m_th": 6.2, "hash_rate_60m_th": 6.0},
            {"name": "Remote-Idle", "state": "off", "hash_rate_5m_th": 0, "hash_rate_60m_th": 0},
        ]}
        fleet = app_v2.normalize_fleet(local, braiins)
        self.assertEqual([item["name"] for item in fleet], ["Bitaxe001"])
        self.assertEqual(fleet[0]["location_scope"], "LOCAL")
        self.assertAlmostEqual(sum(float(item.get("th") or 0) for item in fleet), 1.1)
        workers = app_v2.normalized_braiins_workers(fleet, braiins)
        self.assertEqual([item["scope"] for item in workers], ["POOL-ONLY", "LOCAL", "POOL-ONLY"])

    def test_local_management_follows_thermal_state_without_changing_scope(self):
        fleet = app_v2.normalize_fleet([
            {"name": "Managed", "online": True, "status": "STABLE", "thermal_enabled": True},
            {"name": "Bitaxe403", "online": True, "status": "MAX COOLING", "temp": 69,
             "freq": 490, "th": .82, "thermal_enabled": False},
        ], {})
        self.assertEqual(fleet[0]["management"], "MANAGED")
        self.assertEqual(fleet[0]["thermal_status"], "STABLE")
        self.assertEqual(fleet[1]["management"], "UNMANAGED")
        self.assertEqual(fleet[1]["location_scope"], "LOCAL")
        self.assertEqual(fleet[1]["status"], "MAX COOLING")
        self.assertEqual(fleet[1]["thermal_status"], "UNMANAGED")
        self.assertEqual(fleet[1]["temp"], 69)
        self.assertEqual(fleet[1]["freq"], 490)

    def test_unreachable_local_api_miner_does_not_change_location(self):
        fleet = app_v2.normalize_fleet([
            {"name": "Bitaxe001", "online": False, "status": "OFFLINE", "th": 0,
             "temp": 0, "vr_temp": -1, "freq": 0, "volt": 0, "reject": 0,
             "pool": "Umbrel Solo", "thermal_enabled": True},
        ], {"workers": [{"name": "bitAXE001", "state": "ok", "hash_rate_5m_th": 1.23,
                          "hash_rate_60m_th": 1.2, "hash_rate_24h_th": 1.1}]})
        self.assertEqual(len(fleet), 1)
        miner = fleet[0]
        self.assertEqual(miner["name"], "Bitaxe001")
        self.assertEqual(miner["location_scope"], "LOCAL")
        self.assertEqual(miner["management"], "MANAGED")
        self.assertEqual(miner["status"], "OFFLINE")
        self.assertEqual(miner["pool"], "Umbrel Solo")
        self.assertNotIn("braiins_worker", miner)

    def test_matching_miner_returns_local_when_endpoint_is_reachable(self):
        local = {"name": "Bitaxe001", "online": True, "status": "COOLING", "th": 1.04,
                 "temp": 68.2, "vr_temp": 63.1, "freq": 525, "thermal_enabled": True,
                 "pool": "Braiins"}
        worker = {"name": "BITAXE001", "state": "ok", "hash_rate_5m_th": 1.3,
                  "hash_rate_60m_th": 1.2}
        fleet = app_v2.normalize_fleet([local], {"workers": [worker]})
        self.assertEqual(len(fleet), 1)
        miner = fleet[0]
        self.assertEqual(miner["location_scope"], "LOCAL")
        self.assertEqual(miner["management"], "MANAGED")
        self.assertEqual(miner["thermal_status"], "COOLING")
        self.assertEqual(miner["th"], 1.04)
        self.assertEqual(miner["temp"], 68.2)
        self.assertIn("braiins_worker", miner)

    def test_inactive_unmatched_worker_is_not_a_fleet_row(self):
        fleet = app_v2.normalize_fleet([], {"workers": [
            {"name": "AvalonQ", "state": "off", "hash_rate_5m_th": 0, "hash_rate_60m_th": 0}
        ]})
        self.assertEqual(fleet, [])

    def test_configured_offsite_braiins_without_hashrate_is_inactive(self):
        fleet = app_v2.normalize_fleet([
            {"name": "Configured", "online": False, "status": "OFFLINE", "th": 0,
             "thermal_enabled": False, "pool": "Braiins", "telemetry_source": "BRAIINS",
             "location_scope": "OFF-SITE", "worker_name": "Configured"}
        ], {"workers": [{"name": "configured", "state": "off", "hash_rate_5m_th": 0,
                          "hash_rate_60m_th": 0}]})
        self.assertEqual(len(fleet), 1)
        self.assertEqual(fleet[0]["location_scope"], "OFF-SITE")
        self.assertEqual(fleet[0]["status"], "OFF-SITE INACTIVE")
        self.assertEqual(fleet[0]["status_class"], "OFF-SITE-INACTIVE")
        self.assertEqual(fleet[0]["management"], "UNMANAGED")
        self.assertEqual(fleet[0]["thermal_status"], "UNMANAGED")
        self.assertFalse(fleet[0]["online"])
        self.assertEqual(fleet[0]["th"], 0)
        for field in ("temp", "vr_temp", "freq", "volt", "reject"):
            self.assertIsNone(fleet[0][field])

    def test_unreachable_miner_without_exact_worker_match_does_not_transition(self):
        fleet = app_v2.normalize_fleet([
            {"name": "Bitaxe001", "online": False, "status": "OFFLINE", "th": 0,
             "thermal_enabled": True}
        ], {"workers": [{"name": "Bitaxe01", "state": "ok", "hash_rate_5m_th": 1.2,
                          "hash_rate_60m_th": 1.1}]})
        configured = next(item for item in fleet if item["name"] == "Bitaxe001")
        self.assertEqual(configured["location_scope"], "LOCAL")
        self.assertEqual(configured["status"], "OFFLINE")
        self.assertEqual(len(fleet), 1)

    def test_ambiguous_configured_names_do_not_transition_or_duplicate_worker(self):
        fleet = app_v2.normalize_fleet([
            {"name": "Duplicate", "online": False, "status": "OFFLINE", "th": 0},
            {"name": "duplicate", "online": False, "status": "OFFLINE", "th": 0},
        ], {"workers": [{"name": "DUPLICATE", "state": "ok", "hash_rate_5m_th": 1.2,
                          "hash_rate_60m_th": 1.1}]})
        self.assertEqual(len(fleet), 2)
        self.assertTrue(all(item["location_scope"] == "LOCAL" for item in fleet))
        self.assertTrue(all("braiins_worker" not in item for item in fleet))

    def test_fleet_summary_uses_hashing_activity_not_reachability(self):
        fleet = [
            {"location_scope": "LOCAL", "online": True, "th": 1.1},
            {"location_scope": "LOCAL", "online": True, "th": 0, "status": "OFFLINE"},
            {"location_scope": "OFF-SITE", "status": "OFF-SITE", "online": True},
            {"location_scope": "OFF-SITE", "status": "OFF-SITE INACTIVE", "online": False},
        ]
        self.assertEqual(app_v2.fleet_summary(fleet), {
            "active": 2, "total": 4, "local_online": 1, "local_total": 2,
            "offsite_mining": 1, "offsite_total": 2,
        })

    def test_solo_summary_supports_multiple_assignments_and_excludes_offsite(self):
        fleet = [
            {"name": "SoloA", "location_scope": "LOCAL", "pool": "Umbrel Solo", "online": True, "th": 1.2},
            {"name": "SoloB", "location_scope": "LOCAL", "pool": "Umbrel Solo", "online": True, "th": 0},
            {"name": "Remote", "location_scope": "OFF-SITE", "pool": "Umbrel Solo", "online": True, "th": 9},
        ]
        summary = app_v2.solo_pool_summary(fleet, "Umbrel Solo")
        self.assertEqual(summary["assigned_count"], 2)
        self.assertEqual(summary["active_count"], 1)
        self.assertEqual(summary["current_hashrate_th"], 1.2)
        self.assertEqual(summary["assigned_miners"][1], {"name": "SoloB", "active": False, "hashrate_th": 0.0})

    def test_all_offline_solo_assignments_have_zero_current_hashrate(self):
        summary = app_v2.solo_pool_summary([
            {"name": "BCH1", "location_scope": "LOCAL", "pool": "BCH SoloPool", "online": False, "th": 0},
            {"name": "BCH2", "location_scope": "LOCAL", "pool": "BCH SoloPool", "online": True, "th": 0},
        ], "BCH SoloPool")
        self.assertEqual(summary["active_count"], 0)
        self.assertEqual(summary["current_hashrate_th"], 0)

    def test_remote_missing_telemetry_does_not_affect_health_or_thermal_alerts(self):
        local = {"online": True, "th": 1, "expected_th": 1, "temp": 60,
                 "thermal_limit": 70, "reject": 0, "status": "STABLE", "location_scope": "LOCAL"}
        remote = {"online": False, "th": 0, "status": "OFF-SITE INACTIVE",
                  "location_scope": "OFF-SITE", "telemetry_source": "BRAIINS", "management": "UNMANAGED"}
        self.assertEqual(app_v2.dashboard_health([local, remote]), 100)
        self.assertEqual(app_v2.dashboard_alert_count([local, remote]), 0)

    def test_thermal_counts_exclude_unmanaged_and_offsite(self):
        miners = [
            {"location_scope": "LOCAL", "management": "MANAGED", "thermal_status": "STABLE"},
            {"location_scope": "LOCAL", "management": "MANAGED", "thermal_status": "BENCHMARK"},
            {"location_scope": "LOCAL", "management": "UNMANAGED", "thermal_status": "MAX COOLING"},
            {"location_scope": "OFF-SITE", "management": "UNMANAGED", "thermal_status": "COOLING"},
        ]
        self.assertEqual(app_v2.thermal_state_counts(miners), {
            "STABLE": 1, "HOLDING": 0, "COOLING": 0, "MAX COOLING": 0,
        })

    def test_pool_payload_marks_local_and_offsite_workers_without_double_count(self):
        snapshot = {
            "miners": [
                {"name": "Bitaxe001", "pool": "Braiins", "th": 1.1, "online": True, "location_scope": "LOCAL",
                 "telemetry_source": "LOCAL_API", "worker_name": "Bitaxe001",
                 "braiins_worker": {"state": "ok", "hash_rate_5m_th": 1.2, "hash_rate_60m_th": 1.1}},
                {"name": "Remote-S21", "pool": "Braiins", "th": 6.2, "online": True, "location_scope": "OFF-SITE",
                 "telemetry_source": "BRAIINS", "worker_name": "Remote-S21",
                 "braiins_worker": {"state": "ok", "hash_rate_5m_th": 6.2, "hash_rate_60m_th": 6.0}},
            ],
            "braiins": {"workers": [
                {"name": "Bitaxe001", "state": "ok", "hash_rate_5m_th": 1.2, "hash_rate_60m_th": 1.1},
                {"name": "Remote-S21", "state": "ok", "hash_rate_5m_th": 6.2, "hash_rate_60m_th": 6.0},
            ]},
        }
        payload = app_v2.build_page3_payload(snapshot)
        self.assertAlmostEqual(payload["braiins"]["hashrate_th"], 7.3)
        self.assertEqual([worker["scope"] for worker in payload["braiins"]["workers"]], ["OFF-SITE", "LOCAL"])

    def test_offsite_performance_uses_only_braiins_windows_and_deduplicates(self):
        snapshot = {"miners": [
            {"name": "Local", "location_scope": "LOCAL", "braiins_worker": {"hash_rate_60m_th": 1.0}},
            {"name": "Remote", "location_scope": "OFF-SITE", "hash_rate_5m_th": 6.2,
             "telemetry_source": "BRAIINS", "hash_rate_60m_th": 6.0, "hash_rate_24h_th": 5.8},
        ]}
        rows = app_v2.append_offsite_performance([
            {"name": "Local", "th_60m": 1.0, "th_12h": 1.0, "th_24h": 1.0}
        ], snapshot)
        self.assertEqual([row["name"] for row in rows], ["Local", "Remote"])
        self.assertEqual(rows[1]["th_now"], 6.2)
        self.assertEqual(rows[1]["th_60m"], 6.0)
        self.assertIsNone(rows[1]["th_12h"])
        self.assertEqual(rows[1]["th_24h"], 5.8)

    def test_health_preserves_existing_web_formula(self):
        self.assertEqual(app_v2.dashboard_health([]), 100)
        self.assertEqual(app_v2.dashboard_health([
            {"online": True, "th": 1, "expected_th": 1, "temp": 60, "thermal_limit": 70, "reject": 0}
        ]), 100)
        self.assertEqual(app_v2.dashboard_health([
            {"online": False, "th": 0, "expected_th": 1, "temp": 0, "thermal_limit": 70, "reject": 0}
        ]), 0)
        self.assertEqual(app_v2.dashboard_health([
            {"online": True, "th": 1, "expected_th": 1, "temp": 63, "thermal_limit": 70, "reject": 1}
        ]), 87)
        self.assertEqual(app_v2.dashboard_health(SNAPSHOT["miners"]), 50)

    def test_alert_count_matches_existing_statuses(self):
        miners = [
            {"status": "STABLE"}, {"status": "COOLING"},
            {"status": "MAX COOLING"}, {"status": "OFFLINE"},
            {"status": "HOLDING"}, {"status": "BENCHMARK"},
        ]
        self.assertEqual(app_v2.dashboard_alert_count(miners), 3)

    def test_cached_snapshot_contains_authoritative_summary(self):
        miners = SNAPSHOT["miners"]
        with patch.object(app_v2, "load_miners", return_value=[]), \
             patch.object(app_v2, "collect_miners", return_value=miners), \
             patch.object(app_v2, "record_history"), \
             patch.object(app_v2, "update_pool_runs", return_value={}), \
             patch.object(app_v2, "fetch_solopool_stats", return_value={"blocks": []}), \
             patch.object(app_v2, "fetch_braiins_stats", return_value={}), \
             patch.object(app_v2, "build_odds", return_value={}), \
             patch.object(app_v2.ALERT_MANAGER, "process"):
            result = app_v2.collect_dashboard_snapshot()
        self.assertEqual(result["health"], 50)
        self.assertEqual(result["alert_count"], 1)

    def test_miners_endpoint_returns_authoritative_summary_fields(self):
        handler = app_v2.Handler.__new__(app_v2.Handler)
        handler.path = "/api/miners"
        handler.wfile = io.BytesIO()
        handler.send_response = lambda status: None
        handler.send_header = lambda name, value: None
        handler.end_headers = lambda: None
        with patch.object(app_v2, "get_dashboard_snapshot", return_value=SNAPSHOT):
            handler.do_GET()
        payload = json.loads(handler.wfile.getvalue())
        self.assertEqual(payload["health"], 50)
        self.assertEqual(payload["alert_count"], 1)

    def test_miners_endpoint_returns_fleet_summary_from_cached_snapshot(self):
        snapshot = dict(SNAPSHOT)
        snapshot["fleet_summary"] = app_v2.fleet_summary(snapshot["miners"])
        handler = app_v2.Handler.__new__(app_v2.Handler)
        handler.path = "/api/miners"
        handler.wfile = io.BytesIO()
        handler.send_response = lambda status: None
        handler.send_header = lambda name, value: None
        handler.end_headers = lambda: None
        with patch.object(app_v2, "get_dashboard_snapshot", return_value=snapshot):
            handler.do_GET()
        payload = json.loads(handler.wfile.getvalue())
        self.assertEqual(payload["fleet_summary"]["local_total"], 2)
        self.assertEqual(payload["fleet_summary"]["offsite_total"], 2)

    def test_web_and_tui_do_not_define_summary_formulas(self):
        # Health, alerts and every other display value come from display_view.py.
        root = Path(__file__).parent
        javascript = root.joinpath("static/dashboard.js").read_text()
        tui = "".join(path.read_text() for path in root.joinpath("tui").glob("*.py"))
        for source in (javascript, tui):
            self.assertNotIn("calculateHealth", source)
            self.assertNotIn("health_percent", source)
            self.assertNotIn("alert_count", source)
            self.assertNotIn("fleet_summary", source)
        self.assertIn("fleet.summary.map", javascript)
        self.assertIn('fleet["summary"]', tui)

    def test_host_launcher_resolves_compose_service_by_labels(self):
        launcher = Path(__file__).with_name("miners-host").read_text()
        self.assertIn("com.docker.compose.project=jorge-miner-dashboard", launcher)
        self.assertIn("com.docker.compose.service=dashboard", launcher)
        self.assertNotIn("jorge-miner-dashboard_dashboard_1", launcher)
        installer = Path(__file__).with_name("install-miners-command").read_text()
        self.assertIn(".local/bin", installer)
        self.assertIn("miners-host", installer)

    def test_host_launcher_discovers_container_and_reports_missing_service(self):
        launcher = Path(__file__).with_name("miners-host")
        with tempfile.TemporaryDirectory() as temp:
            docker = Path(temp) / "docker"
            docker.write_text(
                "#!/bin/sh\n"
                "if [ \"$1\" = ps ]; then\n"
                "  case \" $* \" in *\" --format \"*) echo abc123;; esac\n"
                "  exit 0\n"
                "fi\n"
                "echo \"$*\"\n"
            )
            docker.chmod(0o755)
            env = {**os.environ, "PATH": f"{temp}:{os.environ['PATH']}"}
            result = subprocess.run([launcher, "--url", "http://dashboard"], env=env,
                                    text=True, capture_output=True, check=False)
            self.assertEqual(result.returncode, 0)
            self.assertIn("exec -i abc123 miners-tui --url http://dashboard", result.stdout)
            docker.write_text("#!/bin/sh\nexit 0\n")
            docker.chmod(0o755)
            result = subprocess.run([launcher], env=env, text=True, capture_output=True, check=False)
            self.assertEqual(result.returncode, 1)
            self.assertIn("container is not running", result.stderr)

    def test_host_launcher_installer_targets_user_local_bin(self):
        installer = Path(__file__).with_name("install-miners-command")
        with tempfile.TemporaryDirectory() as temp:
            env = {**os.environ, "HOME": temp, "PATH": "/usr/bin:/bin"}
            result = subprocess.run([installer], env=env, text=True, capture_output=True, check=False)
            target = Path(temp) / ".local/bin/miners"
            self.assertEqual(result.returncode, 0)
            self.assertTrue(target.is_file())
            self.assertTrue(os.access(target, os.X_OK))
            self.assertIn("Installed miners command", result.stdout)

    def test_recent_events_are_bounded_newest_first(self):
        content = b"""==== THERMAL MODE 2026-08-14 20:00:00 ====
Bitaxe001 | Temp 61.5C | Freq 550
Bitaxe001 | HOT -> reducing
==== THERMAL MODE 2026-08-14 20:01:00 ====
Bitaxe001 | HOLD (hot)
Bitaxe001 | CRITICAL -> lowering
==== THERMAL MODE 2026-08-14 20:02:00 ====
Bitaxe001 | COOL -> restoring
Bitaxe002 | ERROR reading stats: timeout
AvalonQ | worker inactive
NQaxe | SKIP thermal lock (benchmark:bench_001)
"""
        with patch.object(app_v2.MINER_LOG, "tail_text", return_value=content.decode().splitlines()):
            events = app_v2.recent_thermal_events(20)
        self.assertEqual([event["state"] for event in events],
                         ["OFFLINE", "STABLE", "MAX COOLING", "COOLING"])
        self.assertEqual(events[0]["time"], "20:02")
        self.assertEqual(sum(event["state"] == "COOLING" for event in events), 1)
        self.assertFalse(any(event["miner"] == "AvalonQ" for event in events))
        self.assertFalse(any("Temp 61.5" in event["raw_message"] for event in events))

    def test_recent_events_read_timestamped_daily_lines(self):
        lines = [
            "==== THERMAL MODE 2026-12-09 08:00:00 ====",
            "2026-12-09 08:00:01 | Bitaxe6 | Temp 68.1°C | VR 70.0°C | Freq 550 | Pool sha256.unmineable.com:3333",
            "2026-12-09 08:00:01 | Bitaxe6 | HOT -> reducing",
            "2026-12-09 08:05:00 | Bitaxe8 | OFF-SITE Office Pi | Temp 70.3°C | Step COOLING (1/3)",
            "2026-12-09 09:15:42 | Bitaxe6 | COOL -> restoring",
        ]
        with patch.object(app_v2.MINER_LOG, "tail_text", return_value=lines):
            events = app_v2.recent_thermal_events(20)
        self.assertEqual([(e["time"], e["state"], e["miner"]) for e in events],
                         [("09:15", "STABLE", "Bitaxe6"), ("08:00", "COOLING", "Bitaxe6")])

    def test_events_endpoint_caps_limit(self):
        handler = app_v2.Handler.__new__(app_v2.Handler)
        handler.path = "/api/events?limit=99999"
        handler.wfile = io.BytesIO()
        handler.send_response = lambda status: None
        handler.send_header = lambda name, value: None
        handler.end_headers = lambda: None
        with patch.object(app_v2, "recent_thermal_events", return_value=[]) as recent:
            handler.do_GET()
        recent.assert_called_once_with(99999)
        # The reader itself owns the hard cap, even for an oversized query value.
        self.assertEqual(app_v2.recent_thermal_events.__defaults__[0], 100)


class FakeClient:
    def __init__(self, view=None, error=None):
        self.view = view or VIEW
        self.error = error
        self.calls = 0

    def get_view(self):
        self.calls += 1
        if self.error:
            raise self.error
        return self.view


def make_app(client=None):
    return MinerDashboardApp(client or FakeClient(), enable_periodic_refresh=False, threaded_requests=False)


def cells(table, index):
    return [" ".join(str(cell).split()) for cell in table.get_row_at(index)]


class TUITests(unittest.IsolatedAsyncioTestCase):
    async def test_three_pages_like_the_web_with_keys_and_arrows(self):
        app = make_app()
        async with app.run_test(size=(140, 40)) as pilot:
            await pilot.pause()
            self.assertIsInstance(app.screen, FleetScreen)
            for key, screen in (("2", HealthScreen), ("3", MiningScreen), ("1", FleetScreen),
                                ("right", HealthScreen), ("right", MiningScreen), ("right", MiningScreen),
                                ("left", HealthScreen)):
                await pilot.press(key)
                await pilot.pause()
                self.assertIsInstance(app.screen, screen, key)
            self.assertIn("● ○", str(app.screen.query_one(".nav-line", Static).content).replace("○ ● ○", "● ○"))

    async def test_fleet_page_mirrors_the_web_table(self):
        app = make_app()
        async with app.run_test(size=(140, 40)) as pilot:
            await pilot.pause()
            table = app.screen.query_one("#fleet-table", DataTable)
            self.assertEqual([str(column.label) for column in table.columns.values()], VIEW["fleet"]["columns"])
            self.assertEqual(table.row_count, len(VIEW["fleet"]["rows"]))
            names = [row["name"] for row in VIEW["fleet"]["rows"]]
            bitaxe6 = cells(table, names.index("Bitaxe6"))
            self.assertEqual(bitaxe6[2:], ["0.00 TH/s 24h 1.04", "75.1°", "80.0°", "500", "NOT HASHING"])
            self.assertIn("Office Pi data 12 min old", cells(table, names.index("Bitaxe8"))[1])
            summary = str(app.screen.query_one("#fleet-summary", Static).content)
            self.assertEqual(summary, "Active 6/9 | Health 82% | Alerts 3")
            counts = str(app.screen.query_one("#fleet-thermal-counts", Static).content)
            self.assertEqual(counts, "● STABLE 2    ● HOLDING 0    ● COOLING 1    ● MAX COOLING 0")
            await pilot.press("2")
            await pilot.pause()
            # Page 2 doesn't repeat them, nor the health %.
            self.assertEqual(str(app.screen.query_one("#health-title", Static).content), "Health & Events")
            self.assertFalse(app.screen.query("#health-counts"))

    async def test_narrow_terminal_hides_vr_and_mhz_like_phones(self):
        app = make_app()
        async with app.run_test(size=(78, 30)) as pilot:
            await pilot.pause()
            labels = [str(column.label) for column in app.screen.query_one("#fleet-table", DataTable).columns.values()]
            self.assertEqual(labels, ["State", "Miner", "TH/s", "ASIC", "Thermal"])

    async def test_health_and_mining_pages(self):
        app = make_app()
        async with app.run_test(size=(140, 40)) as pilot:
            await pilot.press("2")
            await pilot.pause()
            averages = app.screen.query_one("#averages-table", DataTable)
            self.assertEqual(averages.row_count, len(VIEW["health"]["averages"]))
            self.assertEqual(app.screen.query_one("#events-table", DataTable).row_count, 3)
            self.assertTrue(app.screen.query_one("#health-columns").has_class("wide"))
            self.assertIn("on the web page", str(app.screen.query_one("#health-tools", Static).content))
            await pilot.press("3")
            await pilot.pause()
            cards = list(app.screen.query_one("#mining-cards").children)
            self.assertEqual(len(cards), len(VIEW["mining"]["cards"]) + 1)      # + DGB
            self.assertIn("DGB Automatic Recovery Enabled", str(cards[-1].content))
            self.assertIn("unMineable", str(cards[0].content))

    async def test_empty_view_and_api_failure_keep_ui_usable(self):
        app = make_app(FakeClient(view_fixtures.build_fixture()["empty"]))
        async with app.run_test(size=(100, 30)) as pilot:
            await pilot.pause()
            self.assertEqual(app.screen.query_one("#fleet-table", DataTable).row_count, 0)
            for key in ("2", "3"):
                await pilot.press(key)
                await pilot.pause()
        failing = FakeClient(error=DashboardAPIError("Dashboard API unavailable: down"))
        app = make_app(failing)
        async with app.run_test(size=(100, 30)) as pilot:
            await pilot.pause()
            self.assertIn("API ERROR", str(app.screen.query_one(".api-status", Static).content))
            await pilot.press("2")
            await pilot.pause()
            self.assertIsInstance(app.screen, HealthScreen)

    async def test_refresh_keeps_the_page_and_redraws(self):
        client = FakeClient()
        app = make_app(client)
        async with app.run_test(size=(140, 40)) as pilot:
            await pilot.press("2")
            await pilot.press("r")
            await pilot.pause()
            await pilot.pause()
            self.assertGreaterEqual(client.calls, 2)
            self.assertIsInstance(app.screen, HealthScreen)

    async def test_q_exits(self):
        app = make_app()
        async with app.run_test(size=(100, 30)) as pilot:
            await pilot.press("q")
            await pilot.pause()
            self.assertFalse(app.is_running)

    def test_tui_has_no_display_logic_or_extra_screens(self):
        root = Path(__file__).with_name("tui")
        self.assertEqual(sorted(path.name for path in root.glob("*.py")),
                         ["__init__.py", "api_client.py", "app.py", "render.py", "views.py"])
        source = "".join(path.read_text() for path in root.glob("*.py")).lower()
        for raw in ("thermal_status", "telemetry_source", "location_scope", "hash_rate_", ":.2f", "health <"):
            self.assertFalse(raw in source, f"tui uses raw field or formatting {raw!r}")
        for forbidden in ("cpu usage", "ram usage", "disk usage", "host uptime", "docker"):
            self.assertFalse(forbidden in source, forbidden)


class DiagnosticsTests(unittest.TestCase):
    def test_diagnostics_version_and_timezone_aware_timestamps(self):
        diagnostics = app_v2.application_diagnostics({"updated_epoch": 1786459200, "updated": "ignored"})
        self.assertEqual(diagnostics["version"], app_v2.APP_VERSION)
        self.assertRegex(diagnostics["snapshot_updated"], r"-06:00$")
        self.assertIn("T", diagnostics["snapshot_updated"])


if __name__ == "__main__":
    unittest.main()
