from pathlib import Path
import csv
import json
import sqlite3
import tempfile
import unittest

from discord_alerts import DiscordAlertManager


class FakeClock:
    def __init__(self, value=1000000):
        self.value = value

    def __call__(self):
        return self.value

    def advance(self, seconds):
        self.value += seconds


class DiscordAlertTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.history = self.base / "history.csv"
        self.blocks = self.base / "blocks.sqlite"
        self.clock = FakeClock()
        self.sent = []
        self.manager = DiscordAlertManager(
            self.base,
            self.history,
            self.blocks,
            webhook_sender=lambda *message: self.sent.append(message),
            clock=self.clock,
        )
        (self.base / "discord_alert_config.json").write_text(
            json.dumps(
                {
                    "startup_grace_seconds": 300,
                    "offline_delay_seconds": 120,
                    "online_delay_seconds": 30,
                    "low_hash_delay_seconds": 600,
                    "low_hash_percent": 70,
                    "low_hash_recovery_percent": 85,
                    "minimum_24h_samples": 2,
                }
            )
        )
        with self.history.open("w", newline="") as output:
            writer = csv.DictWriter(
                output, fieldnames=["epoch", "timestamp", "miner", "th", "temp"]
            )
            writer.writeheader()
            writer.writerow(
                {"epoch": self.clock() - 60, "timestamp": "", "miner": "Test", "th": 10, "temp": 50}
            )
            writer.writerow(
                {"epoch": self.clock() - 120, "timestamp": "", "miner": "Test", "th": 10, "temp": 50}
            )
        db = sqlite3.connect(self.blocks)
        db.execute(
            "CREATE TABLE blocks_entity (id INTEGER PRIMARY KEY, height INTEGER, worker TEXT)"
        )
        db.commit()
        db.close()

    def tearDown(self):
        self.temp.cleanup()

    @staticmethod
    def miner(online=True, th=10):
        return {"name": "Test", "online": online, "th": th}

    @staticmethod
    def solo_miner(online=True, th=10):
        return {"name": "BitaxeBTC", "online": online, "th": th}

    def test_solo_offline_and_online_are_delayed_and_not_repeated(self):
        self.manager.process([self.solo_miner(False, 0)], [])
        self.clock.advance(299)
        self.manager.process([self.solo_miner(False, 0)], [])
        self.assertEqual(self.sent, [])
        self.clock.advance(1)
        self.manager.process([self.solo_miner(False, 0)], [])
        self.assertEqual(
            [item[0] for item in self.sent], ["Miner offline: BitaxeBTC"]
        )
        self.manager.process([self.solo_miner(False, 0)], [])
        self.assertEqual(len(self.sent), 1)

        self.manager.process([self.solo_miner()], [])
        self.clock.advance(29)
        self.manager.process([self.solo_miner()], [])
        self.assertEqual(len(self.sent), 1)
        self.clock.advance(1)
        self.manager.process([self.solo_miner()], [])
        self.assertEqual(
            [item[0] for item in self.sent],
            ["Miner offline: BitaxeBTC", "Miner online: BitaxeBTC"],
        )

    def set_config(self, **values):
        path = self.base / "discord_alert_config.json"
        config = json.loads(path.read_text())
        config.update(values)
        path.write_text(json.dumps(config))

    def test_every_miner_gets_offline_alerts_by_default(self):
        self.manager.process([self.miner(False, 0)], [])
        self.clock.advance(300)
        self.manager.process([self.miner(False, 0)], [])
        self.assertEqual([item[0] for item in self.sent], ["Miner offline: Test"])

    def test_offsite_offline_alert_names_location(self):
        row = {"name": "NQaxe", "online": False, "th": 0, "location_scope": "OFF-SITE"}
        self.manager.process([row], [])
        self.clock.advance(300)
        self.manager.process([row], [])
        self.assertIn("NQaxe (off-site) has been unreachable", self.sent[0][1])

    def test_unknown_offsite_state_never_alerts_or_clears(self):
        row = {"name": "NQaxe", "online": False, "th": 0, "alert_unknown": True}
        self.manager.process([row], [])
        self.clock.advance(900)
        self.manager.process([row], [])
        self.assertEqual(self.sent, [])

    def test_pool_estimate_rows_skip_low_hash(self):
        self.manager.process([{**self.miner(th=1), "alert_low_hash": False}], [])
        self.clock.advance(900)
        self.manager.process([{**self.miner(th=1), "alert_low_hash": False}], [])
        self.assertEqual(self.sent, [])

    def test_miners_outside_offline_list_do_not_send_offline_or_online_alerts(self):
        self.set_config(offline_alerts_for=["BitaxeBTC"])
        self.manager.process([self.miner(False, 0)], [])
        self.clock.advance(900)
        self.manager.process([self.miner(False, 0)], [])
        self.manager.process([self.miner()], [])
        self.clock.advance(60)
        self.manager.process([self.miner()], [])
        self.assertEqual(self.sent, [])

    def test_low_hash_and_recovery_are_delayed_and_not_repeated(self):
        self.manager.process([self.miner(th=6)], [])
        self.clock.advance(599)
        self.manager.process([self.miner(th=6)], [])
        self.assertEqual(self.sent, [])
        self.clock.advance(1)
        self.manager.process([self.miner(th=6)], [])
        self.assertEqual([item[0] for item in self.sent], ["Low hashrate: Test"])
        self.manager.process([self.miner(th=6)], [])
        self.assertEqual(len(self.sent), 1)
        self.manager.process([self.miner(th=9)], [])
        self.assertEqual(
            [item[0] for item in self.sent],
            ["Low hashrate: Test", "Hashrate recovered: Test"],
        )

    def test_transient_unhealthy_poll_does_not_erase_low_hash_incident(self):
        self.manager.process([self.miner(th=6)], [])
        self.clock.advance(600)
        self.manager.process([self.miner(th=6)], [])
        self.assertEqual([item[0] for item in self.sent], ["Low hashrate: Test"])

        self.manager.process([self.miner(False, 0)], [])
        self.clock.advance(30)
        self.manager.process([self.miner(th=9)], [])
        self.assertEqual(
            [item[0] for item in self.sent],
            ["Low hashrate: Test", "Hashrate recovered: Test"],
        )

    def test_non_listed_legacy_offline_state_is_cleared_silently(self):
        self.set_config(offline_alerts_for=["BitaxeBTC"])
        state = {
            "miners": {
                "NOctaxe": {
                    "offline_since": self.clock() - 300,
                    "online_since": None,
                    "offline_alerted": True,
                    "low_since": None,
                    "low_alerted": False,
                }
            },
            "blocks": {"btc_seen": [], "bch_seen": [], "initialized": True},
        }
        self.manager.save_state(state)
        self.clock.advance(300)
        self.manager.process(
            [{"name": "NOctaxe", "online": False, "th": 0}], []
        )
        self.assertEqual(self.sent, [])
        item = self.manager.load_state()["miners"]["NOctaxe"]
        self.assertIsNone(item["offline_since"])
        self.assertIsNone(item["online_since"])
        self.assertFalse(item["offline_alerted"])

    def test_existing_blocks_are_seeded_and_new_blocks_alert_once(self):
        db = sqlite3.connect(self.blocks)
        db.execute("INSERT INTO blocks_entity VALUES (1, 900000, 'Test')")
        db.commit()
        db.close()
        old_bch = [{"height": 900001, "hash": "old"}]
        self.manager.process([self.miner()], old_bch)
        self.clock.advance(300)
        self.manager.process([self.miner()], old_bch)
        self.assertEqual(self.sent, [])

        db = sqlite3.connect(self.blocks)
        db.execute("INSERT INTO blocks_entity VALUES (2, 900002, 'Test')")
        db.commit()
        db.close()
        new_bch = old_bch + [{"height": 900003, "hash": "new"}]
        self.manager.process([self.miner()], new_bch)
        self.manager.process([self.miner()], new_bch)
        self.assertEqual(
            [item[0] for item in self.sent],
            ["BTC solo block found", "BCH solo block found"],
        )

    def test_solo_hashrate_recovery_waits_for_offline_recovery(self):
        state = {
            "miners": {
                "BitaxeBTC": {
                    "offline_since": self.clock() - 120,
                    "online_since": None,
                    "offline_alerted": True,
                    "low_since": None,
                    "low_alerted": True,
                }
            },
            "blocks": {"btc_seen": [], "bch_seen": [], "initialized": True},
        }
        self.manager.save_state(state)
        self.clock.advance(300)
        self.manager.process([self.solo_miner(th=10)], [])
        self.assertEqual(self.sent, [])
        self.clock.advance(30)
        self.manager.process([self.solo_miner(th=10)], [])
        self.assertEqual(
            [item[0] for item in self.sent],
            ["Miner online: BitaxeBTC"],
        )

    def test_send_test_uses_configured_sender(self):
        self.assertTrue(self.manager.send_test())
        self.assertEqual(
            self.sent,
            [
                (
                    "Miner Manager test",
                    "Discord alerts are configured and the miner dashboard is running.",
                    0x3498DB,
                )
            ],
        )


    # ---------- pool changes ----------
    @staticmethod
    def pooled(pool, fallback=False, source="MINER"):
        return {"name": "Bitaxe9", "online": True, "th": 1, "pool": pool,
                "pool_fallback": fallback, "pool_source": source, "alert_low_hash": False}

    def run_pool(self, *rows, step=60):
        for row in rows:
            self.manager.process([row], [])
            self.clock.advance(step)

    def test_pool_change_alerts_once_after_it_persists(self):
        self.clock.advance(400)  # past startup grace
        self.run_pool(self.pooled("Umbrel Solo"), self.pooled("unMineable"),
                      self.pooled("unMineable"), self.pooled("unMineable"), self.pooled("unMineable"))
        self.assertEqual([item[0] for item in self.sent], ["Pool changed: Bitaxe9"])
        self.assertIn("from Umbrel Solo to unMineable", self.sent[0][1])

    def test_brief_pool_blip_does_not_alert(self):
        self.clock.advance(400)
        self.run_pool(self.pooled("Umbrel Solo"), self.pooled("unMineable"),
                      self.pooled("Umbrel Solo"), self.pooled("Umbrel Solo"), self.pooled("Umbrel Solo"))
        self.assertEqual(self.sent, [])

    def test_fallback_and_restore_alerts(self):
        self.clock.advance(400)
        self.run_pool(self.pooled("Umbrel Solo"), *[self.pooled("Braiins", True)] * 4,
                      *[self.pooled("Umbrel Solo")] * 4)
        self.assertEqual([item[0] for item in self.sent],
                         ["Fallback pool: Bitaxe9", "Main pool restored: Bitaxe9"])

    def test_office_pi_pool_source_alerts(self):
        self.clock.advance(400)
        self.run_pool(self.pooled("Braiins", source="OFFICE_PI"), *[self.pooled("unMineable", source="OFFICE_PI")] * 4)
        self.assertEqual([item[0] for item in self.sent], ["Pool changed: Bitaxe9"])

    def test_guessed_pool_sources_are_ignored(self):
        self.clock.advance(400)
        self.run_pool(self.pooled("Umbrel Solo"), *[self.pooled("Braiins", source="CONFIG")] * 5,
                      *[self.pooled("Braiins", source="MINER_LAST_SEEN")] * 5)
        self.assertEqual(self.sent, [])

    def test_pool_alerts_can_be_turned_off(self):
        self.set_config(pool_alerts=False)
        self.clock.advance(400)
        self.run_pool(self.pooled("Umbrel Solo"), *[self.pooled("unMineable")] * 5)
        self.assertEqual(self.sent, [])

    # ---------- Office Pi feed ----------
    def test_office_stale_and_restored_alert_once_each(self):
        self.clock.advance(400)
        stale = {"configured": True, "stale": True, "age_seconds": 1200}
        fresh = {"configured": True, "stale": False, "age_seconds": 30}
        for office in (stale, stale, fresh, fresh):
            self.manager.process([], [], office)
        self.assertEqual([item[0] for item in self.sent],
                         ["Office Pi data stale", "Office Pi data restored"])
        self.assertIn("for 20 minutes", self.sent[0][1])

    def test_office_not_configured_never_alerts(self):
        self.clock.advance(400)
        self.manager.process([], [], {"configured": False, "stale": True})
        self.assertEqual(self.sent, [])

    def test_office_stale_waits_for_startup_grace(self):
        self.manager.process([], [], {"configured": True, "stale": True})
        self.assertEqual(self.sent, [])

    # ---------- webhook ----------
    def test_webhook_is_validated_saved_private_and_removable(self):
        manager = DiscordAlertManager(self.base, self.history, self.blocks, clock=self.clock)
        self.assertFalse(manager.status()["configured"])
        with self.assertRaises(ValueError):
            manager.set_webhook("https://evil.example/api/webhooks/123456/abcdefghijklmnopqrstuvwxyz")
        url = "https://discord.com/api/webhooks/123456789012345678/" + "A" * 68
        self.assertTrue(manager.set_webhook(url))
        self.assertTrue(manager.status()["configured"])
        self.assertEqual((self.base / ".discord_webhook_url").stat().st_mode & 0o777, 0o600)
        self.assertNotIn(url, json.dumps(manager.status()))
        self.assertFalse(manager.set_webhook(""))
        self.assertFalse(manager.status()["configured"])

    def test_failed_send_is_reported_without_url(self):
        def boom(*_):
            raise RuntimeError("HTTP Error 404: Not Found")
        manager = DiscordAlertManager(self.base, self.history, self.blocks, webhook_sender=boom, clock=self.clock)
        self.assertFalse(manager.send_test())
        last = manager.status()["last"]
        self.assertFalse(last["ok"])
        self.assertEqual(last["error"], "HTTP Error 404: Not Found")

    def test_missing_webhook_reports_not_configured(self):
        manager = DiscordAlertManager(self.base, self.history, self.blocks, clock=self.clock)
        self.assertFalse(manager.send_test())
        self.assertIn("not configured", manager.status()["last"]["error"])


if __name__ == "__main__":
    unittest.main()
