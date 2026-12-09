import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app_v2
from pool_detection import coin_from_address, detect_office_pool, detect_pool, worker_from_user

BTC_ADDR = "bc1qexampleexampleexampleexampleexample0"
BCH_ADDR = "qq04xrcpzwvw2gjpxh653txnm9qaq9fesuq652e4wn"


def info(url, port, user="acct.worker1", fallback=0, fb_url="192.168.0.200", fb_port=2018, fb_user=None):
    return {"stratumURL": url, "stratumPort": port, "stratumUser": user,
            "stratumPassword": "secret-pass",
            "isUsingFallbackStratum": fallback, "fallbackStratumURL": fb_url,
            "fallbackStratumPort": fb_port, "fallbackStratumUser": fb_user or f"{BTC_ADDR}.fb"}


class DetectPoolTests(unittest.TestCase):
    def test_live_fleet_servers(self):
        cases = [
            (info("192.168.0.200", 2018, f"{BTC_ADDR}.Bitaxe1"), "Umbrel Solo", "solo", "BTC"),
            (info("sha256.unmineable.com", 3333, "someaccount.Bitaxe3"), "unMineable", "pool", ""),
            (info("us1.letsmine.it", 3432, f"{BTC_ADDR}.Bitaxe403"), "LetsMine Solo", "solo", "BTC"),
            (info("stratum.braiins.com", 3333, "jorge.Bitaxe8"), "Braiins", "pool", "BTC"),
            (info("bch.solopool.org", 8002, f"{BCH_ADDR}.BitaxeBCH"), "BCH SoloPool", "solo", "BCH"),
            (info("solo.ckpool.org", 3333, f"{BTC_ADDR}.x"), "CKPool Solo", "solo", "BTC"),
        ]
        for payload, name, kind, coin in cases:
            with self.subTest(name=name):
                found = detect_pool(payload)
                self.assertEqual((found["name"], found["kind"], found["coin"]), (name, kind, coin))
                self.assertTrue(found["known"])
                self.assertFalse(found["fallback"])

    def test_never_returns_user_address_or_password(self):
        found = detect_pool(info("192.168.0.200", 2018, f"{BTC_ADDR}.Bitaxe1"))
        text = json.dumps(found)
        self.assertNotIn(BTC_ADDR, text)
        self.assertNotIn("secret-pass", text)
        self.assertEqual(found["worker"], "Bitaxe1")

    def test_fallback_pool_is_used_when_active(self):
        found = detect_pool(info("sha256.unmineable.com", 3333, fallback=1))
        self.assertEqual(found["name"], "Umbrel Solo")
        self.assertTrue(found["fallback"])
        self.assertEqual(found["worker"], "fb")

    def test_unknown_server_is_named_by_host_and_coin_from_address(self):
        found = detect_pool(info("192.168.0.200", 3335, f"D{'x' * 33}.rig"))
        self.assertEqual((found["name"], found["kind"], found["coin"], found["known"]),
                         ("192.168.0.200:3335", "unknown", "DGB", False))

    def test_alias_names_a_local_server(self):
        aliases = {("192.168.0.200", 3335): "DGB SHA-256d"}
        found = detect_pool(info("192.168.0.200", 3335, "x.rig"), aliases)
        self.assertEqual((found["name"], found["kind"], found["coin"]), ("DGB SHA-256d", "solo", "DGB"))

    def test_url_with_scheme_and_embedded_port(self):
        found = detect_pool(info("stratum+tcp://us1.letsmine.it:3432", None, f"{BTC_ADDR}.a"))
        self.assertEqual((found["name"], found["host"], found["port"]), ("LetsMine Solo", "us1.letsmine.it", 3432))

    def test_no_stratum_reported(self):
        self.assertIsNone(detect_pool({}))
        self.assertIsNone(detect_pool(None))
        self.assertIsNone(detect_pool({"stratumURL": ""}))

    def test_coin_and_worker_parsing(self):
        self.assertEqual(coin_from_address(f"{BTC_ADDR}.w"), "BTC")
        self.assertEqual(coin_from_address("1BoatSLRHtKNngkdXEeobR76b53LETtpyT.w"), "BTC")
        self.assertEqual(coin_from_address(f"bitcoincash:{BCH_ADDR}.w"), "BCH")
        self.assertEqual(coin_from_address(f"{BCH_ADDR}.w"), "BCH")
        self.assertIsNone(coin_from_address("username.worker"))
        self.assertEqual(worker_from_user("acct.Bitaxe3#ref"), "Bitaxe3")
        self.assertEqual(worker_from_user("noworker"), "")


def row(name, pool, detected=None, online=True, th=1.0, **extra):
    data = {"name": name, "pool": pool, "coin": app_v2.POOL_COINS.get(pool, ""), "online": online,
            "th": th, "telemetry_source": "LOCAL_API", "location_scope": "LOCAL",
            "best_diff": 10.0, "best_session_diff": 5.0}
    if detected is not None:
        data["pool_detected"] = detected
    data.update(extra)
    return data


class ApplyPoolDetectionTests(unittest.TestCase):
    def setUp(self):
        app_v2.LAST_DETECTED_POOL.clear()
        self.addCleanup(app_v2.LAST_DETECTED_POOL.clear)

    def test_detected_pool_wins_and_mismatch_is_flagged(self):
        fleet = [row("Bitaxe3", "Braiins", detect_pool(info("sha256.unmineable.com", 3333)))]
        app_v2.apply_pool_detection(fleet)
        r = fleet[0]
        self.assertEqual((r["pool"], r["pool_configured"], r["pool_source"], r["pool_mismatch"]),
                         ("unMineable", "Braiins", "MINER", True))
        self.assertEqual(r["coin"], "")

    def test_matching_pool_is_not_a_mismatch(self):
        fleet = [row("Bitaxe1", "Umbrel Solo", detect_pool(info("192.168.0.200", 2018, f"{BTC_ADDR}.b")))]
        app_v2.apply_pool_detection(fleet)
        self.assertFalse(fleet[0]["pool_mismatch"])
        self.assertEqual(fleet[0]["coin"], "BTC")

    def test_offline_miner_keeps_last_seen_pool_for_a_day(self):
        detected = detect_pool(info("us1.letsmine.it", 3432, f"{BTC_ADDR}.a"))
        app_v2.apply_pool_detection([row("Bitaxe403", "Umbrel Solo", detected)], now=1000)
        offline = [row("Bitaxe403", "Umbrel Solo", online=False, th=0)]
        app_v2.apply_pool_detection(offline, now=1000 + 3600)
        self.assertEqual((offline[0]["pool"], offline[0]["pool_source"]), ("LetsMine Solo", "MINER_LAST_SEEN"))
        later = [row("Bitaxe403", "Umbrel Solo", online=False, th=0)]
        app_v2.apply_pool_detection(later, now=1000 + 2 * 86400)
        self.assertEqual((later[0]["pool"], later[0]["pool_source"]), ("Umbrel Solo", "CONFIG"))

    def test_office_miner_uses_active_braiins_worker(self):
        fleet = [row("NQaxe", "Braiins", telemetry_source="BRAIINS", location_scope="OFF-SITE",
                     braiins_worker={"hash_rate_5m_th": 4.0, "hash_rate_60m_th": 5.6})]
        app_v2.apply_pool_detection(fleet)
        self.assertEqual((fleet[0]["pool"], fleet[0]["pool_source"]), ("Braiins", "BRAIINS"))

    def office_row(self, report, **extra):
        return row("NQaxe", "Braiins", telemetry_source="BRAIINS", location_scope="OFF-SITE",
                   office={"stale": report is None, "pool_report": report}, **extra)

    def test_office_pi_report_is_used_for_offsite_miners(self):
        fleet = [self.office_row({"pool_host": "sha256.unmineable.com", "pool_port": 3333,
                                  "pool_fallback": False, "pool_worker": "NQaxe"},
                                 braiins_worker={"hash_rate_5m_th": 0, "hash_rate_60m_th": 3.0})]
        app_v2.apply_pool_detection(fleet)
        r = fleet[0]
        self.assertEqual((r["pool"], r["pool_source"], r["pool_mismatch"]), ("unMineable", "OFFICE_PI", True))
        self.assertEqual(r["pool_detected"]["worker"], "NQaxe")
        self.assertEqual(r["pool_detected"]["host"], "sha256.unmineable.com")

    def test_office_pi_fallback_flag(self):
        fleet = [self.office_row({"pool_host": "stratum.braiins.com", "pool_port": 3333,
                                  "pool_fallback": True, "pool_worker": "NQaxe"})]
        app_v2.apply_pool_detection(fleet)
        self.assertEqual((fleet[0]["pool"], fleet[0]["pool_fallback"]), ("Braiins", True))

    def test_without_office_report_braiins_activity_is_still_used(self):
        fleet = [self.office_row(None, braiins_worker={"hash_rate_5m_th": 4.0, "hash_rate_60m_th": 5.6})]
        app_v2.apply_pool_detection(fleet)
        self.assertEqual((fleet[0]["pool"], fleet[0]["pool_source"]), ("Braiins", "BRAIINS"))

    def test_detect_office_pool_handles_bad_input(self):
        self.assertIsNone(detect_office_pool(None))
        self.assertIsNone(detect_office_pool({"pool_host": None}))
        self.assertIsNone(detect_office_pool({"pool_host": "  "}))
        detected = detect_office_pool({"pool_host": "stratum+tcp://us1.letsmine.it:3432", "pool_worker": "x" * 99})
        self.assertEqual((detected["name"], detected["port"], len(detected["worker"])), ("LetsMine Solo", 3432, 48))

    def test_nothing_detected_falls_back_to_config(self):
        fleet = [row("New", "", online=False, th=0)]
        app_v2.apply_pool_detection(fleet)
        self.assertEqual((fleet[0]["pool"], fleet[0]["pool_source"]), ("Unknown", "UNKNOWN"))


class PoolSummaryTests(unittest.TestCase):
    def setUp(self):
        app_v2.LAST_DETECTED_POOL.clear()

    def fleet(self):
        fleet = [
            row("Bitaxe1", "Umbrel Solo", detect_pool(info("192.168.0.200", 2018, f"{BTC_ADDR}.a")), th=1.2),
            row("Bitaxe3", "Braiins", detect_pool(info("sha256.unmineable.com", 3333)), th=1.1),
            row("Bitaxe4", "Braiins", detect_pool(info("sha256.unmineable.com", 3333)), th=1.0),
            row("Bitaxe5", "Braiins", detect_pool(info("sha256.unmineable.com", 3333)), online=False, th=0),
            row("Bitaxe403", "Umbrel Solo", detect_pool(info("us1.letsmine.it", 3432, f"{BTC_ADDR}.b")), th=0.7),
        ]
        return app_v2.apply_pool_detection(fleet)

    def test_pools_list_reflects_reality(self):
        pools = {p["name"]: p for p in app_v2.pool_summaries(self.fleet(), {"Umbrel Solo": {"difficulty": 100.0}})}
        self.assertEqual(set(pools), {"unMineable", "Umbrel Solo", "LetsMine Solo"})
        self.assertAlmostEqual(pools["unMineable"]["hashrate_th"], 2.1)
        self.assertEqual((pools["unMineable"]["active_count"], pools["unMineable"]["assigned_count"]), (2, 3))
        self.assertNotIn("odds", pools["unMineable"])
        self.assertEqual(pools["Umbrel Solo"]["odds"]["difficulty"], 100.0)
        self.assertAlmostEqual(pools["Umbrel Solo"]["best_network_pct"], 10.0)
        self.assertAlmostEqual(sum(p["allocation_pct"] for p in pools.values()), 100.0)
        self.assertEqual(pools["Umbrel Solo"]["servers"], ["192.168.0.200:2018"])

    def test_page3_total_includes_every_pool_and_hides_servers(self):
        fleet = self.fleet()
        pools = app_v2.pool_summaries(fleet, {})
        payload = app_v2.build_page3_payload({"miners": fleet, "odds": {}, "pools": pools})
        self.assertAlmostEqual(payload["total_th"], 4.0)
        self.assertAlmostEqual(payload["allocation"]["other_pct"], (2.1 + 0.7) / 4.0 * 100)
        self.assertAlmostEqual(payload["btc_solo"]["hashrate_th"], 1.2)
        self.assertEqual(payload["braiins"]["hashrate_th"], 0)
        self.assertTrue(all("servers" not in p for p in payload["pools"]))

    def test_odds_skip_coins_without_difficulty(self):
        fleet = self.fleet()
        with patch.object(app_v2, "get_network_difficulty", return_value=1e12) as difficulty:
            odds = app_v2.build_odds(fleet, {})
        self.assertEqual({call.args[0] for call in difficulty.call_args_list}, {"BTC"})
        self.assertIsNone(odds["unMineable"]["difficulty"])


class PoolAliasTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        patcher = patch.object(app_v2, "POOL_ALIASES_PATH", Path(self.temp.name) / "aliases.json")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_save_load_and_remove(self):
        app_v2.save_pool_alias({"host": "192.168.0.200", "port": 3335, "pool": "DGB SHA-256d"})
        self.assertEqual(app_v2.load_pool_aliases(), {("192.168.0.200", 3335): "DGB SHA-256d"})
        app_v2.save_pool_alias({"host": "192.168.0.200", "port": 3335, "pool": ""})
        self.assertEqual(app_v2.load_pool_aliases(), {})

    def test_rejects_bad_input(self):
        for bad in ({"host": "x y", "port": 1, "pool": "Braiins"},
                    {"host": "h", "port": 0, "pool": "Braiins"},
                    {"host": "h", "port": 1, "pool": "Not A Pool"},
                    {"host": "h", "pool": "Braiins"}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                app_v2.save_pool_alias(bad)

    def test_corrupt_file_is_ignored(self):
        app_v2.POOL_ALIASES_PATH.write_text("not json")
        self.assertEqual(app_v2.load_pool_aliases(), {})


class ThermalUnaffectedTests(unittest.TestCase):
    def test_thermal_service_does_not_use_pools(self):
        source = (Path(__file__).parent / "miner_thermal_mode.py").read_text()
        self.assertNotIn("pool_detection", source)
        self.assertNotIn("apply_pool_detection", source)


if __name__ == "__main__":
    unittest.main()
