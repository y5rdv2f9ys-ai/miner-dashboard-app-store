"""The display view (/api/view): the rules both the web page and the TUI draw."""

import json
import unittest
from pathlib import Path

import display_view as dv
import view_fixtures as fx


def view():
    return fx.build_fixture()["live"]


def row(name):
    return next(item for item in view()["fleet"]["rows"] if item["name"] == name)


class FixtureTests(unittest.TestCase):
    def test_committed_fixture_matches_the_builder(self):
        # The Node tests draw view_fixture.json; regenerate with `python3 view_fixtures.py`.
        self.assertEqual(fx.FIXTURE_PATH.read_text(encoding="utf-8"), fx.fixture_json())

    def test_view_is_plain_json(self):
        json.dumps(view())
        self.assertEqual(view()["version"], dv.VIEW_VERSION)


class FormattingTests(unittest.TestCase):
    def test_metric_handles_missing_and_bad_values(self):
        for value in (None, "", "x", float("nan"), float("inf"), True):
            self.assertEqual(dv.metric(value), "—")
        self.assertEqual(dv.metric(61.25, 1, "°"), "61.2°")
        self.assertEqual(dv.metric("1.5", 2), "1.50")

    def test_difficulty_odds_and_percent_match_the_old_web_formats(self):
        self.assertEqual(dv.format_difficulty(1.45e14), "145.00T")
        self.assertEqual(dv.format_difficulty(25.67e9), "25.67G")
        self.assertEqual(dv.format_difficulty(999), "999")
        self.assertEqual(dv.format_difficulty(0), "--")
        self.assertEqual(dv.format_odds(3.9e6), "1 in 3,900,000")
        self.assertEqual(dv.format_odds(0), "—")
        self.assertEqual(dv.difficulty_pct(2e10, 1.45e14), "0.0138%")
        self.assertEqual(dv.difficulty_pct(1e6, 1.45e14), "6.90e-7%")   # JS toExponential style
        self.assertEqual(dv.difficulty_pct(0, 1.45e14), "—")


class FleetTests(unittest.TestCase):
    def test_one_rule_for_dot_and_label(self):
        # Answers its API but reports 0 TH: was a green dot with "OFFLINE".
        self.assertEqual(row("Bitaxe6")["state"], "idle")
        self.assertEqual(row("Bitaxe6")["state_tone"], "alert")
        self.assertEqual(row("Bitaxe6")["thermal"], {"text": "NOT HASHING", "tone": "alert"})
        self.assertEqual(row("Bitaxe6")["asic"]["text"], "75.1°")     # real readings still shown
        down = row("BitaxeDown")
        self.assertEqual((down["state"], down["state_tone"], down["thermal"]["text"]), ("off", "bad", "OFFLINE"))
        self.assertEqual([down[key]["text"] for key in ("asic", "vr", "mhz")], ["—", "—", "—"])
        hashing = row("Bitaxe1")
        self.assertEqual((hashing["state"], hashing["state_tone"]), ("on", "good"))

    def test_office_pi_values_and_staleness(self):
        fresh = row("NQaxe")
        self.assertEqual(fresh["note"], "Remote · Office Pi")
        self.assertEqual([fresh[key]["text"] for key in ("asic", "vr", "mhz")], ["72.9°", "67.4°", "700"])
        self.assertEqual(fresh["thermal"], {"text": "COOLING", "tone": "alert"})
        stale = row("Bitaxe8")
        self.assertEqual(stale["th"]["tone"], "stale")
        self.assertEqual({stale[key]["tone"] for key in ("asic", "vr", "mhz")}, {"stale"})
        self.assertEqual(stale["thermal"]["text"], "STALE")
        self.assertTrue(stale["office"])

    def test_remote_unmanaged_and_missing_vr(self):
        remote = row("Remote-S21")
        self.assertEqual([remote[key]["text"] for key in ("asic", "vr", "mhz")], ["—", "—", "—"])
        self.assertEqual(remote["note"], "Remote · active")
        self.assertEqual(remote["thermal"], {"text": "UNMANAGED", "tone": "info"})
        self.assertTrue(remote["unmanaged"])
        self.assertEqual(row("BitaxeFree")["thermal"]["text"], "UNMANAGED")
        self.assertEqual(row("Bitaxe2")["vr"]["text"], "—")              # vr_temp -1

    def test_hashrate_trend_and_24h_line(self):
        self.assertEqual(row("Bitaxe1")["th"], {"text": "1.23", "tone": "good"})   # >= 98% of 60m
        self.assertEqual(row("Bitaxe2")["th"]["tone"], "alert")                    # 1.10 / 1.20 < 94%
        self.assertEqual(dv.trend_tone(0.95, 1.0), "warn")
        self.assertEqual(dv.trend_tone(1.0, None), "")
        self.assertEqual(row("Bitaxe1")["avg24"], "24h 1.22")
        self.assertEqual(row("Bitaxe<b>")["avg24"], "")

    def test_summary_breakdown_total_and_order(self):
        fleet = view()["fleet"]
        self.assertEqual(fleet["summary"], [
            {"text": "Active 6/9", "tone": "warn"},
            {"text": "Health 82%", "tone": "alert"},
            {"text": "Alerts 3", "tone": "alert"},
        ])
        self.assertEqual(fleet["breakdown"], "Local 4/6 online · Off-site 2/3 mining")
        self.assertEqual(fleet["total"], "16.19 TH")
        names = [item["name"] for item in fleet["rows"]]
        self.assertEqual(names[0], "NQaxe")                    # MINER_DISPLAY_ORDER first
        self.assertEqual(names[1:], sorted(names[1:], key=str.lower))
        self.assertEqual(fleet["columns"], ["State", "Miner", "TH/s", "ASIC", "VR", "MHz", "Thermal"])

    def test_tones(self):
        self.assertEqual([dv.health_tone(value) for value in (60, 80, 90, 99, None)],
                         ["bad", "alert", "warn", "good", ""])
        self.assertEqual([dv.alerts_tone(value) for value in (6, 3, 1, 0)], ["bad", "alert", "warn", "good"])
        self.assertEqual([dv.count_tone(*pair) for pair in ((3, 3), (0, 3), (1, 3))], ["good", "bad", "warn"])

    def test_empty_snapshot_is_safe(self):
        empty = fx.build_fixture()["empty"]
        self.assertEqual(empty["fleet"]["rows"], [])
        self.assertEqual(empty["fleet"]["summary"][1]["text"], "Health --")
        self.assertEqual(empty["health"]["services"][2], {"label": "Office Pi", "ok": None, "text": "not used"})
        self.assertFalse(empty["mining"]["show_solo_grid"])
        self.assertFalse(empty["mining"]["braiins"]["visible"])
        self.assertIsNone(dv.build_view(None)["mining"]["dgb"])


class ThermalCountsTests(unittest.TestCase):
    def test_counts_are_on_the_fleet_page_with_state_tones(self):
        fleet = view()["fleet"]
        self.assertNotIn("legend", fleet)
        self.assertEqual(fleet["thermal_counts"], [
            {"text": "STABLE 2", "tone": "good"}, {"text": "HOLDING 0", "tone": "warn"},
            {"text": "COOLING 1", "tone": "alert"}, {"text": "MAX COOLING 0", "tone": "bad"}])

    def test_missing_or_odd_counts_read_as_zero(self):
        counts = dv.thermal_counts({"thermal_counts": {"STABLE": "3", "COOLING": None, "OTHER": 9}})
        self.assertEqual([cell["text"] for cell in counts], ["STABLE 3", "HOLDING 0", "COOLING 0", "MAX COOLING 0"])
        self.assertEqual([cell["text"] for cell in dv.thermal_counts({})][0], "STABLE 0")


class HealthTests(unittest.TestCase):
    def test_services_counts_and_events(self):
        health = view()["health"]
        # Page 2 doesn't repeat page 1: no health % and no thermal counts (1.2.45).
        self.assertNotIn("health", health)
        self.assertNotIn("thermal_counts", health)
        self.assertEqual(health["services"][2], {"label": "Office Pi", "ok": True, "text": "Fresh"})
        self.assertEqual(health["events"][1]["state"], {"text": "MAX COOLING", "tone": "bad"})
        self.assertEqual(health["averages_updated"], "TH/s · 2026-12-14 10:00:05")

    def test_office_feed_stale_when_every_office_row_is_stale(self):
        snapshot = json.loads(json.dumps(fx.LIVE_SNAPSHOT))
        for miner in snapshot["miners"]:
            if "office" in miner:
                miner["office"]["stale"] = True
        services = dv.build_view(snapshot)["health"]["services"]
        self.assertEqual(services[2], {"label": "Office Pi", "ok": False, "text": "Stale · using Braiins"})

    def test_averages_use_th_now_then_live_th(self):
        averages = {item["name"]: item for item in view()["health"]["averages"]}
        self.assertEqual(averages["NQaxe"]["now"], {"text": "5.76", "tone": "good"})
        self.assertEqual(averages["Bitaxe1"]["now"]["text"], "1.23")       # no th_now: live th
        self.assertEqual(averages["Bitaxe8"]["now"]["tone"], "stale")
        self.assertEqual(averages["BitaxeDown"]["th_24h"], "—")


class MiningTests(unittest.TestCase):
    def test_allocation_covers_assigned_pools_and_sums_to_100(self):
        mining = view()["mining"]
        self.assertEqual([item["name"] for item in mining["allocation"]],
                         ["Braiins", "unMineable", "Umbrel Solo", "DGB SHA-256d", "BCH SoloPool", "<img src=x>:3333"])
        self.assertAlmostEqual(sum(item["pct"] for item in mining["allocation"]), 100)
        self.assertEqual(mining["total"], "17.79 TH")
        self.assertIn("BCH SoloPool 0.0%", [item["label"] for item in mining["allocation"]])

    def test_cards_dgb_and_braiins(self):
        mining = view()["mining"]
        cards = {card["name"]: card for card in mining["cards"]}
        self.assertNotIn("Braiins", cards)
        self.assertNotIn("DGB SHA-256d", cards)
        self.assertEqual(cards["unMineable"]["subtitle"], "POOL · payout set in account")
        self.assertIsNone(cards["unMineable"]["solo"])
        self.assertEqual(cards["Umbrel Solo"]["subtitle"], "BTC SOLO · solo.example:2018")
        self.assertEqual(cards["Umbrel Solo"]["solo"]["best_pct"], "0.0138%")
        self.assertEqual(cards["BCH SoloPool"]["working"], {"text": "● 0 OF 2 MINERS WORKING", "tone": "bad"})
        self.assertEqual(cards["unMineable"]["working"], {"text": "● 2 OF 3 MINERS WORKING", "tone": "warn"})
        self.assertEqual(cards["<img src=x>:3333"]["fallback"], "FALLBACK 1")
        self.assertEqual(cards["<img src=x>:3333"]["kind"], "other")
        self.assertEqual(mining["dgb"]["working"]["text"], "● 1 OF 2 MINERS WORKING")
        self.assertEqual(mining["dgb"]["recovery"], "Enabled")
        braiins = mining["braiins"]
        self.assertEqual([worker["name"] for worker in braiins["workers"]], ["Remote-S21", "NQaxe"])
        self.assertEqual(braiins["workers"][0]["bar_pct"], 100)
        self.assertEqual(braiins["pool_60m"], "11.50 TH")


class ApiTests(unittest.TestCase):
    def test_view_endpoint_is_served(self):
        import app_v2
        source = Path(app_v2.__file__).read_text(encoding="utf-8")
        handler = source.split('if self.path == "/api/view":', 1)[1].split("return", 1)[0]
        self.assertIn("build_view(", handler)
        self.assertIn("get_performance(snapshot)", handler)
        self.assertIn("recent_thermal_events(10)", handler)
        self.assertIn("dgb_recovery_enabled()", handler)


if __name__ == "__main__":
    unittest.main()
