"""The dashboard's display view: every value the web page and the TUI show.

Both clients only draw this. They make no decisions of their own, so they
always show the same thing. Values are final display text; colors are a
"tone" each client maps to its own palette:

    good (green), warn (yellow), alert (orange), bad (red), stale (gray),
    muted (dim), info (light), "" (default text color)

Served at /api/view. Pure functions: no I/O, so it is easy to test.
"""

from __future__ import annotations

import math

VIEW_VERSION = 1
DASH = "—"

# Row order kept from the web page (named miners first, then by name).
MINER_DISPLAY_ORDER = [
    "BitaxeBTC", "BitaxeBCH", "Bitaxe001", "Bitaxe002", "Bitaxe003",
    "Bitaxe004", "NQaxe", "NOctaxe",
]

THERMAL_TONES = {
    "STABLE": "good",
    "HOLDING": "warn",
    "COOLING": "alert",
    "MAX COOLING": "bad",
    "UNMANAGED": "info",
    "STALE": "stale",
    "NOT HASHING": "alert",
    "OFFLINE": "",
}
EVENT_TONES = {
    "STABLE": "good", "RECOVERED": "good", "HOLDING": "warn",
    "COOLING": "alert", "MAX COOLING": "bad", "OFFLINE": "muted",
}
STATE_TONES = {"on": "good", "idle": "alert", "off": "bad"}
STATE_LABELS = {"on": "Active", "idle": "Not hashing", "off": "Offline"}

POOL_COLORS = {
    "Umbrel Solo": "#f59e0b", "LetsMine Solo": "#fb923c", "CKPool Solo": "#fbbf24",
    "Public Pool": "#facc15", "NerdMiners Solo": "#fde047", "BCH SoloPool": "#22c55e",
    "DGB SHA-256d": "#38bdf8", "DGB SoloPool": "#38bdf8", "Braiins": "#7c3aed",
    "unMineable": "#ec4899",
}
EXTRA_POOL_COLORS = ["#2dd4bf", "#f472b6", "#a3e635", "#94a3b8"]

FLEET_COLUMNS = ["State", "Miner", "TH/s", "ASIC", "VR", "MHz", "Thermal"]
FLEET_LEGEND = [
    {"label": "STABLE", "tone": "good"},
    {"label": "HOLDING", "tone": "warn"},
    {"label": "COOLING", "tone": "alert"},
    {"label": "MAX COOLING", "tone": "bad"},
]
FLEET_NOTE = "TH/s is live. The small line is the 24h average; the color compares live with the last hour."


# ---------------------------------------------------------------- formatting

def numeric(value):
    """A finite float, or None (None, '', text, NaN and inf are all None)."""
    if value is None or isinstance(value, bool) or value == "":
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def metric(value, decimals=1, suffix=""):
    result = numeric(value)
    return DASH if result is None else f"{result:.{decimals}f}{suffix}"


def format_difficulty(value):
    value = numeric(value) or 0.0
    for limit, unit in ((1e15, "P"), (1e12, "T"), (1e9, "G"), (1e6, "M"), (1e3, "K")):
        if value >= limit:
            return f"{value / limit:.2f}{unit}"
    return f"{value:.0f}" if value else "--"


def format_odds(value):
    value = numeric(value)
    if not value or value <= 0:
        return DASH
    return f"1 in {int(math.floor(value + 0.5)):,}"


def difficulty_pct(best, network):
    best, network = numeric(best), numeric(network)
    if not best or not network or best <= 0 or network <= 0:
        return DASH
    value = best / network * 100
    if value < 0.0001:
        mantissa, exponent = f"{value:.2e}".split("e")
        return f"{mantissa}e{int(exponent)}%"
    return f"{value:.4f}%"


def th_text(value):
    return f"{(numeric(value) or 0.0):.2f} TH"


# --------------------------------------------------------------------- tones

def count_tone(active, total):
    if active == total:
        return "good"
    if active == 0:
        return "bad"
    return "warn"


def health_tone(health):
    if health is None:
        return ""
    if health < 70:
        return "bad"
    if health < 85:
        return "alert"
    if health < 95:
        return "warn"
    return "good"


def alerts_tone(alerts):
    if alerts is None:
        return ""
    if alerts >= 5:
        return "bad"
    if alerts >= 3:
        return "alert"
    if alerts > 0:
        return "warn"
    return "good"


def trend_tone(now, avg60):
    """Live hashrate against the last hour: good >= 98%, warn >= 94%, else alert."""
    if now is None or avg60 is None or avg60 <= 0:
        return ""
    ratio = now / avg60
    if ratio >= 0.98:
        return "good"
    if ratio >= 0.94:
        return "warn"
    return "alert"


def working_tone(active, assigned):
    return "bad" if active == 0 else count_tone(active, assigned)


def working_text(active, assigned):
    count = f"{active}" if assigned > 0 and active == assigned else f"{active} OF {assigned}"
    return f"● {count} {'MINER' if assigned == 1 else 'MINERS'} WORKING"


# --------------------------------------------------------------------- fleet

def sort_by_display_order(items):
    order = {name: index for index, name in enumerate(MINER_DISPLAY_ORDER)}
    return sorted(
        (item for item in items if isinstance(item, dict)),
        key=lambda item: (order.get(item.get("name"), len(order)), str(item.get("name", "")).lower()),
    )


def miner_state(miner):
    """One rule for the dot and the label.

    on: answering and hashing. idle: answering but 0 TH (for example right
    after a frequency change). off: not answering.
    """
    if miner.get("online") is not True:
        return "off"
    th = numeric(miner.get("th"))
    return "on" if th is not None and th > 0 else "idle"


def thermal_label(miner, state):
    offsite = miner.get("location_scope") == "OFF-SITE"
    management = miner.get("management") or ("UNMANAGED" if offsite else "MANAGED")
    office = miner.get("office") if isinstance(miner.get("office"), dict) else None
    if office:
        return office.get("thermal_status") or DASH
    if management == "UNMANAGED":
        return "UNMANAGED"
    label = miner.get("thermal_status") or miner.get("status") or DASH
    if state == "idle" and label == "OFFLINE":
        return "NOT HASHING"
    return label


def cell(text, tone=""):
    return {"text": text, "tone": tone}


def fleet_row(miner, perf):
    offsite = miner.get("location_scope") == "OFF-SITE"
    remote = miner.get("telemetry_source") == "BRAIINS"
    office = miner.get("office") if isinstance(miner.get("office"), dict) else None
    management = miner.get("management") or ("UNMANAGED" if offsite else "MANAGED")
    state = miner_state(miner)
    thermal = thermal_label(miner, state)
    th = numeric(miner.get("th"))

    if office:
        note = office.get("note") or ""
    elif offsite:
        note = "Remote · active" if state == "on" else "Remote · inactive"
    else:
        note = ""

    def sensor(office_key, miner_key, decimals, suffix=""):
        if office:
            return cell(metric(office.get(office_key), decimals, suffix), "stale" if office.get("stale") else "")
        if remote or state == "off":
            # No reading: a miner that doesn't answer reports zeros, not real values.
            return cell(DASH)
        value = miner.get(miner_key)
        if miner_key == "vr_temp" and numeric(value) == -1:
            return cell(DASH)
        return cell(metric(value, decimals, suffix))

    avg24 = numeric(perf.get("th_24h"))
    return {
        "name": str(miner.get("name", DASH)),
        "note": note,
        "state": state,
        "state_label": STATE_LABELS[state],
        "state_tone": STATE_TONES[state],
        "dim": state == "off",
        "offsite": offsite,
        "office": bool(office),
        "unmanaged": management == "UNMANAGED" and not office,
        "th": cell(metric(th, 2), "stale" if office and office.get("th_stale") else trend_tone(th, numeric(perf.get("th_60m")))),
        "avg24": f"24h {avg24:.2f}" if avg24 is not None else "",
        "asic": sensor("asic_temp", "temp", 1, "°"),
        "vr": sensor("vr_temp", "vr_temp", 1, "°"),
        "mhz": sensor("freq", "freq", 0),
        "thermal": cell(thermal, THERMAL_TONES.get(thermal, "")),
    }


def build_fleet(snapshot, perf_by_name):
    miners = sort_by_display_order(snapshot.get("miners") or [])
    summary = snapshot.get("fleet_summary") or {}
    health = numeric(snapshot.get("health"))
    alerts = numeric(snapshot.get("alert_count"))
    active = int(numeric(summary.get("active")) or 0)
    total = int(numeric(summary.get("total")) if numeric(summary.get("total")) is not None else len(miners))
    total_th = sum(numeric(miner.get("th")) or 0.0 for miner in miners)
    health_text = DASH if health is None else f"{health:.0f}%"
    return {
        "title": "Fleet",
        "updated": f"Updated: {snapshot.get('updated', DASH)}",
        "total": th_text(total_th),
        "summary": [
            cell(f"Active {active}/{total}", count_tone(active, total)),
            cell(f"Health {'--' if health is None else health_text}", health_tone(health)),
            cell(f"Alerts {'--' if alerts is None else int(alerts)}", alerts_tone(alerts)),
        ],
        "breakdown": (
            f"Local {int(numeric(summary.get('local_online')) or 0)}/{int(numeric(summary.get('local_total')) or 0)} online · "
            f"Off-site {int(numeric(summary.get('offsite_mining')) or 0)}/{int(numeric(summary.get('offsite_total')) or 0)} mining"
        ),
        "columns": FLEET_COLUMNS,
        "rows": [fleet_row(miner, perf_by_name.get(miner.get("name"), {})) for miner in miners],
        "legend": FLEET_LEGEND,
        "note": FLEET_NOTE,
    }


# -------------------------------------------------------------------- health

def build_health(snapshot, performance, events, perf_updated):
    miners = [miner for miner in snapshot.get("miners") or [] if isinstance(miner, dict)]
    health = numeric(snapshot.get("health"))
    system = snapshot.get("system_status") or {}
    office_rows = [miner["office"] for miner in miners if isinstance(miner.get("office"), dict)]
    office_fresh = any(not office.get("stale") for office in office_rows)
    if office_rows:
        office_service = {"label": "Office Pi", "ok": office_fresh,
                          "text": "Fresh" if office_fresh else "Stale · using Braiins"}
    else:
        office_service = {"label": "Office Pi", "ok": None, "text": "not used"}

    counts = {"STABLE": 0, "HOLDING": 0, "COOLING": 0, "MAX COOLING": 0}
    counts.update({key: value for key, value in (snapshot.get("thermal_counts") or {}).items() if key in counts})

    by_name = {miner.get("name"): miner for miner in miners}
    averages = []
    for perf in sort_by_display_order(performance):
        now_miner = by_name.get(perf.get("name"), {})
        office = now_miner.get("office") if isinstance(now_miner.get("office"), dict) else None
        now = numeric(perf.get("th_now"))
        if now is None:
            now = numeric(now_miner.get("th"))
        averages.append({
            "name": str(perf.get("name", DASH)),
            "now": cell(metric(now, 2), "stale" if office and office.get("th_stale") else trend_tone(now, numeric(perf.get("th_60m")))),
            "th_60m": metric(perf.get("th_60m"), 2),
            "th_12h": metric(perf.get("th_12h"), 2),
            "th_24h": metric(perf.get("th_24h"), 2),
        })

    return {
        "title": "Health & Events",
        "updated": f"Updated: {snapshot.get('updated', DASH)}",
        "health": cell(DASH if health is None else f"{health:.0f}%", health_tone(health)),
        "services": [
            {"label": "Thermal Management", "ok": bool(system.get("thermal_management")),
             "text": "Online" if system.get("thermal_management") else "Offline"},
            {"label": "Miner Logging", "ok": bool(system.get("miner_logging")),
             "text": "Online" if system.get("miner_logging") else "Offline"},
            office_service,
        ],
        "thermal_counts": [
            cell(f"Stable {counts['STABLE']}", "good"),
            cell(f"Holding {counts['HOLDING']}", "warn"),
            cell(f"Cooling {counts['COOLING']}", "alert"),
            cell(f"Max {counts['MAX COOLING']}", "bad"),
        ],
        "events": [
            {
                "time": str(event.get("time", "")),
                "miner": str(event.get("miner", "")),
                "state": cell(str(event.get("state", "")), EVENT_TONES.get(event.get("state"), "")),
                "message": str(event.get("message", "")),
            }
            for event in events if isinstance(event, dict)
        ],
        "events_empty": "No thermal events in the recent log.",
        "averages_updated": f"TH/s · {perf_updated}",
        "averages_columns": ["Miner", "Now", "60m", "12h", "24h"],
        "averages": averages,
    }


# -------------------------------------------------------------------- mining

def pool_kind_label(pool):
    coin = pool.get("coin") or ""
    if pool.get("kind") == "solo":
        return f"{coin} SOLO".strip()
    if pool.get("kind") == "pool":
        return f"{coin} POOL" if coin else "POOL · payout set in account"
    return f"{coin} · unrecognized pool" if coin else "Unrecognized pool"


def solo_stats(pool):
    odds = pool.get("odds") or {}
    network = numeric(odds.get("difficulty")) or 0.0
    session = numeric(pool.get("session_best")) or 0.0
    historic = numeric(pool.get("historic_best")) or 0.0
    return {
        "session_best": format_difficulty(session) if session > 0 else DASH,
        "historic_best": format_difficulty(historic) if historic > 0 else DASH,
        "network": format_difficulty(network) if network > 0 else DASH,
        "best_pct": difficulty_pct(historic, network) if network > 0 and historic > 0 else DASH,
        "day": format_odds(odds.get("day_den")),
        "month": format_odds(odds.get("month_den")),
    }


def pool_card(pool, color):
    active = int(numeric(pool.get("active_count")) or 0)
    assigned = int(numeric(pool.get("assigned_count")) or 0)
    servers = ", ".join(str(server) for server in pool.get("servers") or [])
    fallback = int(numeric(pool.get("fallback_count")) or 0)
    return {
        "name": str(pool.get("name", DASH)),
        "color": color,
        "kind": pool.get("kind") if pool.get("kind") in ("solo", "pool") else "other",
        "subtitle": pool_kind_label(pool) + (f" · {servers}" if servers else ""),
        "fallback": f"FALLBACK {fallback}" if fallback else "",
        "hashrate": th_text(pool.get("hashrate_th")),
        "working": cell(working_text(active, assigned), working_tone(active, assigned)),
        "miners": [
            {"name": str(miner.get("name", "")), "active": bool(miner.get("active"))}
            for miner in pool.get("assigned_miners") or [] if isinstance(miner, dict)
        ],
        "solo": solo_stats(pool) if pool.get("kind") == "solo" else None,
    }


def worker_th(worker):
    for key in ("th_device", "hash_rate_5m_th"):
        value = numeric(worker.get(key))
        if value is not None:
            return value
    return 0.0


def build_mining(snapshot, dgb_recovery=None):
    pools = [pool for pool in snapshot.get("pools") or []
             if isinstance(pool, dict) and (numeric(pool.get("assigned_count")) or 0) > 0]
    total = sum(numeric(pool.get("hashrate_th")) or 0.0 for pool in pools)
    colors = {}
    for index, pool in enumerate(pools):
        colors[pool.get("name")] = POOL_COLORS.get(pool.get("name"), EXTRA_POOL_COLORS[index % len(EXTRA_POOL_COLORS)])

    def pct(pool):
        return (numeric(pool.get("hashrate_th")) or 0.0) / total * 100 if total else 0.0

    allocation = [
        {"name": str(pool.get("name")), "pct": pct(pool), "label": f"{pool.get('name')} {pct(pool):.1f}%",
         "color": colors[pool.get("name")]}
        for pool in pools
    ]
    cards = [pool_card(pool, colors[pool.get("name")]) for pool in pools
             if pool.get("name") not in ("Braiins", "DGB SHA-256d")]
    dgb_pool = next((pool for pool in pools if pool.get("name") == "DGB SHA-256d"), None)
    dgb = None
    if dgb_pool:
        card = pool_card(dgb_pool, colors["DGB SHA-256d"])
        dgb = {
            "hashrate": card["hashrate"], "working": card["working"],
            "recovery": "Unknown" if dgb_recovery is None else ("Enabled" if dgb_recovery else "Disabled"),
            **solo_stats(dgb_pool),
        }

    braiins_pool = next((pool for pool in pools if pool.get("name") == "Braiins"), None)
    braiins = snapshot.get("braiins") or {}
    workers = [
        worker for worker in snapshot.get("braiins_workers") or []
        if isinstance(worker, dict) and (
            worker_th(worker) > 0
            or (numeric(worker.get("hash_rate_5m_th")) or 0) > 0
            or (numeric(worker.get("hash_rate_60m_th")) or 0) > 0
        )
    ]
    workers.sort(key=worker_th, reverse=True)
    top = max([worker_th(worker) for worker in workers] + [1.0])

    return {
        "title": "Mining",
        "updated": f"Updated: {snapshot.get('updated', DASH)}",
        "total": th_text(total),
        "allocation": allocation,
        "cards": cards,
        "dgb": dgb,
        "show_solo_grid": bool(cards or dgb),
        "braiins": {
            "visible": bool(braiins_pool or workers),
            "hashrate": th_text(braiins_pool.get("hashrate_th") if braiins_pool else 0),
            "pool_60m": th_text(braiins.get("hash_rate_60m_th")),
            "workers": [
                {
                    "name": str(worker.get("name", "")),
                    "hashrate": th_text(worker_th(worker)),
                    "bar_pct": max(3.0, worker_th(worker) / top * 100),
                    "detail": f"{worker.get('scope', '')} · {str(worker.get('state') or 'unknown').upper()}",
                }
                for worker in workers
            ],
            "empty": "Braiins API unavailable or no workers",
        },
    }


# ---------------------------------------------------------------------- view

def build_view(snapshot, performance=None, events=None, perf_updated="", dgb_recovery=None):
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    performance = [perf for perf in performance or [] if isinstance(perf, dict)]
    perf_by_name = {perf.get("name"): perf for perf in performance}
    return {
        "version": VIEW_VERSION,
        "updated": snapshot.get("updated", DASH),
        "fleet": build_fleet(snapshot, perf_by_name),
        "health": build_health(snapshot, performance, events or [], perf_updated),
        "mining": build_mining(snapshot, dgb_recovery),
    }
