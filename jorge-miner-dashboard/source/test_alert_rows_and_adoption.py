import unittest

import app_v2


def worker(name, th5=0.0, th60=0.0, th24=0.0, state="ok"):
    return {"name": name, "state": state, "hash_rate_5m_th": th5,
            "hash_rate_60m_th": th60, "hash_rate_24h_th": th24}


class AlertRowsTests(unittest.TestCase):
    def test_local_rows_are_untouched(self):
        rows = app_v2.alert_rows([{"name": "Bitaxe1", "telemetry_source": "LOCAL_API", "online": False}])
        self.assertNotIn("alert_unknown", rows[0])
        self.assertNotIn("alert_low_hash", rows[0])

    def test_fresh_office_data_is_trusted_for_everything(self):
        rows = app_v2.alert_rows([{"name": "NQaxe", "telemetry_source": "BRAIINS", "office": {"stale": False}}])
        self.assertFalse(rows[0]["alert_unknown"])
        self.assertTrue(rows[0]["alert_low_hash"])

    def test_braiins_only_is_trusted_for_offline_not_low_hash(self):
        rows = app_v2.alert_rows([{"name": "NQaxe", "telemetry_source": "BRAIINS",
                                   "office": {"stale": True}, "braiins_worker": {"state": "ok"}}])
        self.assertFalse(rows[0]["alert_unknown"])
        self.assertFalse(rows[0]["alert_low_hash"])

    def test_no_office_and_no_braiins_answer_is_unknown(self):
        rows = app_v2.alert_rows([{"name": "NQaxe", "telemetry_source": "BRAIINS", "online": False}])
        self.assertTrue(rows[0]["alert_unknown"])

    def test_input_rows_are_not_modified(self):
        fleet = [{"name": "NQaxe", "telemetry_source": "BRAIINS"}]
        app_v2.alert_rows(fleet)
        self.assertEqual(fleet, [{"name": "NQaxe", "telemetry_source": "BRAIINS"}])


class AdoptionTests(unittest.TestCase):
    miners = [
        {"name": "Bitaxe3", "worker_name": "BitaxeBCH2"},   # stale configured worker name
        {"name": "Bitaxe9", "worker_name": "OldName"},
        {"name": "NQaxe", "worker_name": "NQaxe"},
    ]

    def available(self, workers, live=None):
        return [w["name"] for w in app_v2.available_braiins_workers(self.miners, workers, live or {})]

    def test_worker_named_like_a_configured_miner_is_not_offered(self):
        self.assertEqual(self.available([worker("Bitaxe3", 1), worker("bitaxe9", 1)]), [])

    def test_worker_reported_by_a_miner_is_not_offered(self):
        live = {"Bitaxe9": {"pool_detected": {"worker": "Garage1"}}}
        self.assertEqual(self.available([worker("Garage1", 1)], live), [])

    def test_inactive_workers_are_hidden(self):
        self.assertEqual(self.available([worker("NewRig"), worker("Spare", state="off")]), [])

    def test_new_active_worker_is_offered(self):
        self.assertEqual(self.available([worker("NewRig", th24=0.5), worker("NQaxe", 9)]), ["NewRig"])


if __name__ == "__main__":
    unittest.main()
