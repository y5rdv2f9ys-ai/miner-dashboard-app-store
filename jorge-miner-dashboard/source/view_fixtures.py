"""Sample snapshots and the views built from them, shared by the tests.

view_fixture.json holds build_fixture()'s output so the Node tests (web page)
draw the same views as the Python tests (TUI). After changing display_view.py
or this file, regenerate it with:  python3 view_fixtures.py
test_display_view checks that it is up to date.
"""

from __future__ import annotations

import json
from pathlib import Path

from display_view import build_view

FIXTURE_PATH = Path(__file__).with_name("view_fixture.json")


def local(name, th, status, **extra):
    row = {
        "name": name, "location_scope": "LOCAL", "telemetry_source": "LOCAL_API", "online": True,
        "temp": 61.25, "vr_temp": 66.0, "freq": 600, "th": th, "status": status,
        "thermal_status": status, "management": "MANAGED",
    }
    row.update(extra)
    return row


def pool(name, kind, th, assigned=1, active=None, **extra):
    active = (assigned if th > 0 else 0) if active is None else active
    row = {
        "name": name, "kind": kind, "coin": "BTC" if kind == "solo" else "", "hashrate_th": th,
        "assigned_count": assigned, "active_count": active,
        "assigned_miners": [{"name": f"{name}-m1", "active": th > 0}],
        "session_best": 5e7, "historic_best": 2e10,
        "odds": {"difficulty": 1.45e14, "day_den": 3.9e6, "month_den": 1.3e5},
        "servers": [], "fallback_count": 0,
    }
    row.update(extra)
    return row


LIVE_SNAPSHOT = {
    "updated": "2026-12-14 10:00:00",
    "health": 82,
    "alert_count": 3,
    "fleet_summary": {"active": 6, "total": 9, "local_online": 4, "local_total": 6,
                      "offsite_mining": 2, "offsite_total": 3},
    "thermal_counts": {"STABLE": 2, "HOLDING": 0, "COOLING": 1, "MAX COOLING": 0, "OFFLINE": 1},
    "system_status": {"thermal_management": True, "miner_logging": True},
    "miners": [
        local("Bitaxe1", 1.23, "STABLE"),
        local("Bitaxe2", 1.1, "COOLING", temp=69.5, vr_temp=-1),
        # Answers its API but reports 0 TH: the server calls it OFFLINE.
        local("Bitaxe6", 0, "OFFLINE", temp=75.1, vr_temp=80.0, freq=500),
        local("BitaxeDown", 0, "OFFLINE", online=False, temp=0, vr_temp=-1, freq=0),
        local("BitaxeFree", 1.0, "UNMANAGED", management="UNMANAGED", thermal_status="UNMANAGED"),
        local("Bitaxe<b>", 0.9, "STABLE"),
        {
            "name": "NQaxe", "location_scope": "OFF-SITE", "telemetry_source": "BRAIINS",
            "online": True, "th": 5.76, "status": "OFF-SITE", "thermal_status": "COOLING",
            "management": "OFFICE_PI",
            "office": {"th_stale": False, "asic_temp": 72.875, "freq": 700.0, "vr_temp": 67.4375,
                       "thermal_status": "COOLING", "stale": False, "note": "Remote · Office Pi"},
        },
        {
            "name": "Bitaxe8", "location_scope": "OFF-SITE", "telemetry_source": "BRAIINS",
            "online": False, "th": 0, "status": "OFF-SITE", "management": "OFFICE_PI",
            "office": {"th_stale": True, "asic_temp": 71.0, "freq": 500.0, "vr_temp": 74.0,
                       "thermal_status": "STALE", "stale": True, "note": "Office Pi data 12 min old"},
        },
        {
            "name": "Remote-S21", "location_scope": "OFF-SITE", "telemetry_source": "BRAIINS",
            "online": True, "th": 6.2, "status": "OFF-SITE", "management": "UNMANAGED",
        },
    ],
    "pools": [
        pool("Braiins", "pool", 11.96, 3, 2),
        pool("unMineable", "pool", 3.2, 3, 2),
        pool("Umbrel Solo", "solo", 1.23, servers=["solo.example:2018"]),
        pool("DGB SHA-256d", "solo", 0.9, 2, 1, coin="DGB"),
        pool("BCH SoloPool", "solo", 0, 2, 0),
        pool("<img src=x>:3333", "unknown", 0.5, fallback_count=1),
    ],
    "braiins": {"hash_rate_60m_th": 11.5},
    "braiins_workers": [
        {"name": "NQaxe", "th_device": 5.76, "scope": "OFF-SITE", "state": "ok"},
        {"name": "Remote-S21", "hash_rate_5m_th": 6.2, "scope": "OFF-SITE", "state": "ok"},
        {"name": "Idle", "hash_rate_5m_th": 0, "hash_rate_60m_th": 0, "scope": "OFF-SITE", "state": "off"},
    ],
}

PERFORMANCE = [
    {"name": "Bitaxe1", "th_60m": 1.2, "th_12h": 1.21, "th_24h": 1.22},
    {"name": "Bitaxe2", "th_60m": 1.2, "th_12h": 1.19, "th_24h": 1.2},
    {"name": "Bitaxe6", "th_60m": 0.82, "th_12h": 0.95, "th_24h": 1.04},
    {"name": "BitaxeDown", "th_60m": None, "th_12h": None, "th_24h": None},
    {"name": "NQaxe", "th_now": 5.76, "th_60m": 5.71, "th_12h": 5.9, "th_24h": 5.97},
    {"name": "Bitaxe8", "th_now": 0, "th_60m": 0.95, "th_12h": 0.97, "th_24h": 0.92},
]

EVENTS = [
    {"time": "09:59", "miner": "Bitaxe2", "state": "COOLING", "message": "Frequency reduced for cooling"},
    {"time": "09:58", "miner": "Bitaxe6", "state": "MAX COOLING", "message": "Maximum thermal reduction applied"},
    {"time": "09:50", "miner": "Bitaxe1", "state": "STABLE", "message": "Returned to normal operating state"},
]

EMPTY_SNAPSHOT = {"updated": "2026-12-14 10:00:00", "miners": [], "pools": [], "braiins_workers": []}


def build_fixture() -> dict:
    return {
        "live": build_view(LIVE_SNAPSHOT, PERFORMANCE, EVENTS, "2026-12-14 10:00:05", dgb_recovery=True),
        "empty": build_view(EMPTY_SNAPSHOT, [], [], "2026-12-14 10:00:05"),
    }


def fixture_json() -> str:
    return json.dumps(build_fixture(), indent=1, ensure_ascii=False, sort_keys=True) + "\n"


if __name__ == "__main__":
    FIXTURE_PATH.write_text(fixture_json(), encoding="utf-8")
    print(f"wrote {FIXTURE_PATH.name}")
