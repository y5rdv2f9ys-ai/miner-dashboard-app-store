"""Contract tests for the home thermal manager (miner_thermal_mode.py).

These pin down the thermal decisions as they behaved in 1.2.36: which settings
get applied, at which temperatures, and which miners are never touched. Logging
format may change; the decisions and the safety rules must not.
"""
import atexit
import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

temp = tempfile.TemporaryDirectory()
atexit.register(temp.cleanup)
os.environ["MINER_DASHBOARD_DATA_DIR"] = temp.name

import miner_thermal_mode as tm  # noqa: E402

AXEOS = {
    "name": "BitaxeTest", "type": "axeos", "ip": "192.0.2.10",
    "enabled": True, "telemetry_source": "LOCAL_API",
    "base_freq": 550, "base_volt": 1150,
    "hot_freq": 525, "hot_volt": 1150,
    "critical_freq": 500, "critical_volt": 1150,
    "warn_temp": 68, "critical_temp": 70, "recover_temp": 64,
}

NERDOS = {
    "name": "NerdTest", "type": "nerdos", "ip": "192.0.2.11",
    "enabled": True, "telemetry_source": "LOCAL_API",
    "base_freq": 700, "base_volt": 1200,
    "hot_freq": 650, "hot_volt": 1200,
    "critical_freq": 560, "critical_volt": 1200,
    "warn_temp": 66, "critical_temp": 68, "recover_temp": 64,
}


def stats(temp_c, freq, volt=1150, vr=50.0, th=1.1):
    return {
        "temp": float(temp_c), "vr_temp": float(vr), "freq": int(freq), "volt": volt,
        "th": th, "reject": 0.1, "sharesAccepted": 10, "sharesRejected": 0,
        "bestDiff": 1000, "bestSessionDiff": 100,
    }


class ThermalDecisionTests(unittest.TestCase):
    def run_miner(self, miner, reading, state=None, apply_error=None, read_error=None):
        states = {} if state is None else {miner["name"]: state}
        out = io.StringIO()
        get_stats = patch.object(
            tm, "get_stats",
            side_effect=read_error if read_error else None,
            return_value=reading,
        )
        apply = patch.object(tm, "apply_settings", side_effect=apply_error)
        with get_stats, apply as applied, contextlib.redirect_stdout(out):
            tm.manage_miner(miner, states)
        calls = [(c.kwargs["frequency"], c.kwargs["voltage"]) for c in applied.call_args_list]
        return calls, states.get(miner["name"]), out.getvalue()

    # --- critical ---
    def test_critical_temp_lowers_to_critical_profile(self):
        calls, state, out = self.run_miner(AXEOS, stats(71, 550))
        self.assertEqual(calls, [(500, 1150)])
        self.assertEqual(state, "critical")
        self.assertIn("CRITICAL -> lowering", out)

    def test_exactly_critical_temp_counts_as_critical(self):
        calls, state, _ = self.run_miner(AXEOS, stats(70.0, 550))
        self.assertEqual(calls, [(500, 1150)])
        self.assertEqual(state, "critical")

    def test_critical_already_applied_holds_without_writing(self):
        calls, state, out = self.run_miner(AXEOS, stats(71, 500))
        self.assertEqual(calls, [])
        self.assertEqual(state, "critical")
        self.assertIn("HOLD (critical)", out)

    def test_critical_voltage_mismatch_is_corrected(self):
        calls, _, _ = self.run_miner(AXEOS, stats(71, 500, volt=1250))
        self.assertEqual(calls, [(500, 1150)])

    def test_frequency_within_tolerance_counts_as_applied(self):
        calls, _, _ = self.run_miner(AXEOS, stats(71, 500 + tm.FREQUENCY_TOLERANCE_MHZ))
        self.assertEqual(calls, [])

    # --- hot ---
    def test_warn_temp_reduces_to_hot_profile(self):
        calls, state, out = self.run_miner(AXEOS, stats(69, 550))
        self.assertEqual(calls, [(525, 1150)])
        self.assertEqual(state, "hot")
        self.assertIn("HOT -> reducing", out)

    def test_exactly_warn_temp_counts_as_hot(self):
        calls, state, _ = self.run_miner(AXEOS, stats(68.0, 550))
        self.assertEqual(calls, [(525, 1150)])
        self.assertEqual(state, "hot")

    def test_hot_already_applied_holds_without_writing(self):
        calls, state, out = self.run_miner(AXEOS, stats(69, 525))
        self.assertEqual(calls, [])
        self.assertEqual(state, "hot")
        self.assertIn("HOLD (hot)", out)

    def test_critical_to_hot_raises_frequency_only_when_below_critical(self):
        calls, state, _ = self.run_miner(AXEOS, stats(69, 500), state="critical")
        self.assertEqual(calls, [(525, 1150)])
        self.assertEqual(state, "hot")

    # --- hysteresis band (between recover and warn) ---
    def test_between_recover_and_warn_keeps_reduced_profile(self):
        calls, state, out = self.run_miner(AXEOS, stats(66, 525), state="hot")
        self.assertEqual(calls, [])
        self.assertEqual(state, "hot")
        self.assertIn("HOLD (reduced)", out)

    def test_between_recover_and_warn_at_base_holds_base(self):
        calls, state, out = self.run_miner(AXEOS, stats(66, 550), state="base")
        self.assertEqual(calls, [])
        self.assertEqual(state, "base")
        self.assertIn("HOLD (base)", out)

    # --- recovery ---
    def test_recover_temp_restores_base_after_hot(self):
        calls, state, out = self.run_miner(AXEOS, stats(63, 525), state="hot")
        self.assertEqual(calls, [(550, 1150)])
        self.assertEqual(state, "base")
        self.assertIn("COOL -> restoring", out)

    def test_exactly_recover_temp_restores(self):
        calls, state, _ = self.run_miner(AXEOS, stats(64.0, 500), state="critical")
        self.assertEqual(calls, [(550, 1150)])
        self.assertEqual(state, "base")

    def test_cool_at_base_profile_does_not_write(self):
        calls, state, out = self.run_miner(AXEOS, stats(60, 550), state="base")
        self.assertEqual(calls, [])
        self.assertEqual(state, "base")
        self.assertIn("HOLD (base)", out)

    def test_after_restart_cool_miner_left_reduced_is_restored(self):
        # states is empty after a container restart; a cool miner still at a
        # reduced frequency must be returned to its base profile.
        calls, state, _ = self.run_miner(AXEOS, stats(60, 525))
        self.assertEqual(calls, [(550, 1150)])
        self.assertEqual(state, "base")

    # --- NerdOS thresholds ---
    def test_nerdos_uses_its_own_thresholds(self):
        calls, state, _ = self.run_miner(NERDOS, stats(67, 700, volt=1200))
        self.assertEqual(calls, [(650, 1200)])
        self.assertEqual(state, "hot")
        calls, state, _ = self.run_miner(NERDOS, stats(68, 700, volt=1200))
        self.assertEqual(calls, [(560, 1200)])
        self.assertEqual(state, "critical")

    # --- errors never crash the loop or write settings ---
    def test_read_error_logs_and_writes_nothing(self):
        calls, state, out = self.run_miner(AXEOS, None, read_error=OSError("timeout"))
        self.assertEqual(calls, [])
        self.assertIsNone(state)
        self.assertIn("ERROR reading stats", out)

    def test_apply_error_is_logged_not_raised(self):
        calls, _, out = self.run_miner(AXEOS, stats(71, 550), apply_error=OSError("refused"))
        self.assertEqual(calls, [(500, 1150)])
        self.assertIn("ERROR applying settings", out)


class ThermalSafetyTests(unittest.TestCase):
    def setUp(self):
        # Another test module may have imported miner_thermal_mode first with a
        # different data directory, so point the loop's paths at ours.
        data = Path(temp.name)
        for name, path in (("CONFIG_PATH", data / "miners_v2.json"),
                           ("LOCKS_PATH", data / "thermal_locks.json"),
                           ("HEARTBEAT_PATH", data / "thermal_heartbeat")):
            patcher = patch.object(tm, name, path)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_office_miners_are_never_eligible(self):
        for name in ("Bitaxe8", "NQaxe", "NOctaxe", "nqaxe", " NOctaxe "):
            miner = {**AXEOS, "name": name}
            self.assertFalse(tm.thermal_eligible(miner), name)

    def test_disabled_and_braiins_miners_are_never_eligible(self):
        self.assertFalse(tm.thermal_eligible({**AXEOS, "enabled": False}))
        self.assertFalse(tm.thermal_eligible({**AXEOS, "telemetry_source": "BRAIINS"}))
        self.assertTrue(tm.thermal_eligible(AXEOS))

    def run_one_loop(self, miners, locks=None):
        data = Path(temp.name)
        (data / "miners_v2.json").write_text(json.dumps(miners))
        (data / "thermal_locks.json").write_text(json.dumps(locks or {}))
        heartbeat = data / "thermal_heartbeat"
        if heartbeat.exists():
            heartbeat.unlink()
        managed = []

        class StopLoop(Exception):
            pass

        with patch.object(tm, "manage_miner", side_effect=lambda m, s: managed.append(m["name"])), \
                patch.object(tm.time, "sleep", side_effect=StopLoop), \
                contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(StopLoop):
                tm.main()
        return managed, heartbeat.exists()

    def test_main_loop_manages_only_eligible_unlocked_miners_and_beats(self):
        miners = [
            AXEOS,
            {**AXEOS, "name": "Disabled", "enabled": False},
            {**AXEOS, "name": "NQaxe"},
            {**AXEOS, "name": "Bitaxe8", "telemetry_source": "BRAIINS", "enabled": False},
            {**AXEOS, "name": "Locked"},
            NERDOS,
        ]
        locks = {"Locked": {"locked_by": "benchmark", "session_id": "s1"}}
        managed, beat = self.run_one_loop(miners, locks)
        self.assertEqual(managed, ["BitaxeTest", "NerdTest"])
        self.assertTrue(beat)

    def test_bad_config_does_not_crash_loop(self):
        data = Path(temp.name)
        (data / "miners_v2.json").write_text("{not json")

        class StopLoop(Exception):
            pass

        out = io.StringIO()
        with patch.object(tm.time, "sleep", side_effect=StopLoop), contextlib.redirect_stdout(out):
            with self.assertRaises(StopLoop):
                tm.main()
        self.assertIn("CONFIG ERROR", out.getvalue())


if __name__ == "__main__":
    unittest.main()
