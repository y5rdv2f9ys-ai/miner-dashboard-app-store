"""Turn the dashboard's display view (/api/view) into terminal text.

No decisions here: every value and color comes from the view, exactly as the
web page draws it. This only maps each "tone" to the web page's color.
"""

from __future__ import annotations

from rich.text import Text

# Same colors as the .tone-* classes in static/dashboard.css.
TONE_COLORS = {
    "good": "#4ade80",
    "warn": "#facc15",
    "alert": "#fb923c",
    "bad": "#ef4444",
    "stale": "#6b7280",
    "muted": "#8b8b8b",
    "info": "#cbd5e1",
}
DIM = "#a1a1aa"  # secondary text; deliberately not a tone color

PAGES = ["Fleet", "Health & Events", "Mining"]
# The web page's swipe hints, with keys instead of swipes.
PAGE_HINTS = [
    "→ Health & Events",
    "← Fleet · → Mining",
    "← Health & Events",
]

# The web hides VR and MHz on phones; the terminal does the same when narrow.
NARROW_WIDTH = 80


def tone_style(tone: str, bold: bool = False) -> str:
    color = TONE_COLORS.get(tone or "", "")
    return f"bold {color}".strip() if bold else color


def toned(cell: dict, bold: bool = False) -> Text:
    return Text(str(cell.get("text", "")), style=tone_style(cell.get("tone", ""), bold))


def joined(cells: list[dict], separator: str = " | ", bold: bool = False) -> Text:
    out = Text()
    for index, cell in enumerate(cells):
        if index:
            out.append(separator)
        out.append_text(toned(cell, bold))
    return out


def title_line(title: str, right: Text | str, width: int) -> Text:
    """Page title on the left and its total on the right, like the web header."""
    right = right if isinstance(right, Text) else Text(right, style="bold")
    out = Text(title, style="bold")
    gap = max(2, width - len(title) - len(right.plain))
    out.append(" " * gap)
    out.append_text(right)
    return out


def nav_line(page: int) -> Text:
    out = Text()
    for index in range(len(PAGES)):
        out.append("● " if index == page else "○ ", style="bold" if index == page else DIM)
    out.append(f"  {PAGE_HINTS[page]}   ", style=DIM)
    out.append("1 2 3 pages · r refresh · q quit", style=DIM)
    return out


# ------------------------------------------------------------------ fleet

def fleet_columns(fleet: dict, width: int) -> list[str]:
    columns = list(fleet.get("columns") or [])
    if width < NARROW_WIDTH:
        columns = [column for column in columns if column not in ("VR", "MHz")]
    return columns


def fleet_cells(row: dict) -> dict[str, Text]:
    """One web row as terminal cells: two lines, like the web's small second line."""
    miner = Text(row["name"], style="bold dim" if row.get("dim") else "bold")
    if row.get("note"):
        miner.append("\n" + row["note"], style=DIM)
    th = toned(row["th"], bold=True)
    th.append(" TH/s", style=DIM)
    if row.get("avg24"):
        th.append("\n" + row["avg24"], style=DIM)
    return {
        "State": Text("●", style=tone_style(row.get("state_tone", ""))),
        "Miner": miner,
        "TH/s": th,
        "ASIC": toned(row["asic"]),
        "VR": toned(row["vr"]),
        "MHz": toned(row["mhz"]),
        "Thermal": toned(row["thermal"], bold=True),
    }


def thermal_counts_line(fleet: dict) -> Text:
    """Page 1's thermal line: a colored dot and the count per state."""
    out = Text()
    for index, item in enumerate(fleet.get("thermal_counts") or []):
        if index:
            out.append("    ")
        out.append("● ", style=tone_style(item.get("tone", "")))
        out.append_text(toned(item, bold=True))
    return out


# ----------------------------------------------------------------- health

def services_line(services: list[dict]) -> Text:
    out = Text()
    for index, service in enumerate(services):
        if index:
            out.append("    ")
        out.append(service.get("label", "") + " ")
        if service.get("ok") is None:
            out.append(service.get("text", ""), style=DIM)
        else:
            out.append("● ", style=tone_style("good" if service["ok"] else "bad"))
            out.append(service.get("text", ""))
    return out


def event_cells(event: dict) -> list[Text]:
    return [
        Text(event.get("time", ""), style=DIM),
        Text(event.get("miner", ""), style="bold"),
        toned(event.get("state", {}), bold=True),
        Text(event.get("message", "")),
    ]


def average_cells(row: dict) -> list[Text]:
    return [
        Text(row["name"]),
        toned(row["now"], bold=True),
        Text(row["th_60m"]),
        Text(row["th_12h"]),
        Text(row["th_24h"]),
    ]


# ----------------------------------------------------------------- mining

def allocation_bar(allocation: list[dict], width: int) -> Text:
    """The web's stacked bar: one block per share of the total hashrate."""
    width = max(10, width)
    shares = [item for item in allocation if item.get("pct", 0) > 0]
    out = Text()
    used = 0
    for index, item in enumerate(shares):
        size = width - used if index == len(shares) - 1 else max(1, round(item["pct"] / 100 * width))
        size = max(0, min(size, width - used))
        out.append("█" * size, style=item.get("color", ""))
        used += size
    if used < width:
        out.append("░" * (width - used), style=DIM)
    return out


def allocation_legend(allocation: list[dict]) -> Text:
    out = Text()
    for index, item in enumerate(allocation):
        if index:
            out.append("   ")
        out.append(item.get("label", ""), style=f"bold {item.get('color', '')}")
    return out


def solo_lines(solo: dict) -> Text:
    out = Text()
    out.append("SESSION BEST ", style=DIM)
    out.append(solo["session_best"], style="bold")
    out.append("    HISTORIC BEST ", style=DIM)
    out.append(solo["historic_best"], style="bold")
    out.append("\nNetwork ", style=DIM)
    out.append(solo["network"])
    out.append("   Best / network ", style=DIM)
    out.append(solo["best_pct"])
    out.append("   Day ", style=DIM)
    out.append(solo["day"])
    out.append("   Month ", style=DIM)
    out.append(solo["month"])
    return out


def card_text(card: dict) -> Text:
    out = Text()
    out.append("● ", style=card.get("color", ""))
    out.append(card["name"], style="bold")
    if card.get("fallback"):
        out.append(f"  {card['fallback']}", style=tone_style("alert", bold=True))
    out.append(f"   {card['hashrate']}", style="bold")
    out.append("\n" + card.get("subtitle", ""), style=DIM)
    out.append("\n")
    out.append_text(toned(card["working"], bold=True))
    if card.get("miners"):
        out.append("\n")
        for index, miner in enumerate(card["miners"]):
            if index:
                out.append(" · ", style=DIM)
            out.append(miner["name"], style="" if miner.get("active") else DIM)
    if card.get("solo"):
        out.append("\n")
        out.append_text(solo_lines(card["solo"]))
    return out


def dgb_text(dgb: dict) -> Text:
    out = Text()
    out.append("● ", style="#38bdf8")
    out.append("DGB SHA-256d", style="bold")
    out.append(f"   {dgb['hashrate']}", style="bold")
    out.append("\n")
    out.append_text(toned(dgb["working"], bold=True))
    out.append("\nDGB Automatic Recovery ", style=DIM)
    out.append(dgb.get("recovery", ""))
    out.append("\n")
    out.append_text(solo_lines(dgb))
    return out


def braiins_text(braiins: dict, width: int) -> Text:
    out = Text()
    out.append("BRAIINS FPPS ", style=DIM)
    out.append(braiins["hashrate"], style="bold")
    out.append("    POOL 60M ", style=DIM)
    out.append(braiins["pool_60m"], style="bold")
    workers = braiins.get("workers") or []
    if not workers:
        out.append("\n" + braiins.get("empty", ""))
        return out
    name_width = max(len(worker["name"]) for worker in workers) + 2
    bar_width = max(8, min(30, width - name_width - 40))
    for worker in workers:
        filled = max(1, round(worker["bar_pct"] / 100 * bar_width))
        out.append("\n" + worker["name"].ljust(name_width))
        out.append("█" * filled, style="#7c3aed")
        out.append("░" * (bar_width - filled), style="#27272a")
        out.append(f"  {worker['hashrate']}", style="bold")
        out.append(f"  {worker['detail']}", style=DIM)
    return out
