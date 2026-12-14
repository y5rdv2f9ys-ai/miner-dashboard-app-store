"""Web page and TUI show the same thing.

Both draw the same display view (view_fixture.json): the web page with its own
code (static/dashboard.js, run by web_view_text.cjs in Node), the TUI in a
headless terminal. Every table cell must match in text and color tone, and
every other value in the view must appear in both.
"""

import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from rich.text import Text
from textual.widgets import DataTable, Static

import view_fixtures
from tui.app import MinerDashboardApp
from tui.render import TONE_COLORS

HERE = Path(__file__).parent
COLOR_TONES = {color: tone for tone, color in TONE_COLORS.items()}
NODE = shutil.which("node")


def plain(value) -> str:
    text = value.plain if isinstance(value, Text) else str(value)
    return re.sub(r"\s+", " ", text).strip()


def tone_of(value) -> str:
    style = str(value.style) if isinstance(value, Text) else ""
    match = re.search(r"#[0-9a-f]{6}", style)
    return COLOR_TONES.get(match.group(0), "") if match else ""


def cell(value) -> dict:
    return {"text": plain(value), "tone": tone_of(value)}


def segment_tones(text: Text, separator: str) -> list[str]:
    """The tone at the start of each separated part, e.g. "Active 6/9 | Health 82%"."""
    tones, offset = [], 0
    for part in text.plain.split(separator):
        style = " ".join(str(span.style) for span in text.spans if span.start <= offset < span.end)
        match = re.search(r"#[0-9a-f]{6}", style)
        tones.append(COLOR_TONES.get(match.group(0), "") if match else "")
        offset += len(part) + len(separator)
    return tones


class FakeClient:
    def __init__(self, view):
        self.view = view

    def get_view(self):
        return self.view


def web_draw(view: dict) -> dict:
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as handle:
        json.dump(view, handle)
    try:
        result = subprocess.run([NODE, str(HERE / "web_view_text.cjs"), handle.name],
                                capture_output=True, text=True, check=True, timeout=30)
    finally:
        os.unlink(handle.name)
    return json.loads(result.stdout)


async def tui_draw(view: dict) -> dict:
    app = MinerDashboardApp(FakeClient(view), enable_periodic_refresh=False, threaded_requests=False)
    shown = {}
    async with app.run_test(size=(160, 60)) as pilot:
        await pilot.pause()
        screen = app.screen
        table = screen.query_one("#fleet-table", DataTable)
        shown["fleet_head"] = " ".join(str(column.label) for column in table.columns.values())
        shown["fleet_rows"] = [[cell(value) for value in table.get_row_at(index)] for index in range(table.row_count)]
        shown["fleet_summary"] = screen.query_one("#fleet-summary", Static).content
        shown["fleet_text"] = " ".join(plain(screen.query_one(f"#{name}", Static).content) for name in (
            "fleet-title", "fleet-updated", "fleet-breakdown", "fleet-legend", "fleet-note"))

        await pilot.press("2")
        await pilot.pause()
        screen = app.screen
        averages = screen.query_one("#averages-table", DataTable)
        events = screen.query_one("#events-table", DataTable)
        shown["averages"] = [[cell(value) for value in averages.get_row_at(index)] for index in range(averages.row_count)]
        shown["events"] = [[cell(value) for value in events.get_row_at(index)] for index in range(events.row_count)]
        shown["health_title"] = screen.query_one("#health-title", Static).content
        shown["health_text"] = " ".join(plain(screen.query_one(f"#{name}", Static).content) for name in (
            "health-title", "health-updated", "health-services", "health-counts", "events-empty", "averages-heading"))
        shown["health_counts"] = screen.query_one("#health-counts", Static).content

        await pilot.press("3")
        await pilot.pause()
        screen = app.screen
        shown["mining_cards"] = [plain(card.content) for card in screen.query_one("#mining-cards").children]
        shown["mining_text"] = " ".join(plain(screen.query_one(f"#{name}", Static).content) for name in (
            "mining-title", "mining-updated", "mining-allocation", "mining-braiins"))
        shown["braiins_shown"] = screen.query_one("#mining-braiins", Static).display
    return shown


@unittest.skipUnless(NODE or os.environ.get("CI"), "node is not installed")
class ViewParityTests(unittest.IsolatedAsyncioTestCase):
    async def check_case(self, name):
        view = view_fixtures.build_fixture()[name]
        web = web_draw(view)
        tui = await tui_draw(view)

        # Fleet: same columns, and every cell identical in text and tone.
        self.assertEqual(web["fleet"]["head"], tui["fleet_head"])
        web_rows = [[row[key] for key in ("state", "miner", "hash", "asic", "vr", "mhz", "thermal")]
                    for row in web["fleet"]["rows"]]
        self.assertEqual(web_rows, tui["fleet_rows"])
        self.assertEqual(len(web_rows), len(view["fleet"]["rows"]))
        self.assertEqual(web["fleet"]["summary"], plain(tui["fleet_summary"]))
        self.assertEqual(web["fleet"]["summary_tones"], segment_tones(tui["fleet_summary"], " | "))
        for value in (web["fleet"]["title_total"], web["fleet"]["updated"], web["fleet"]["breakdown"],
                      web["fleet"]["note"]):
            self.assertIn(value, tui["fleet_text"])
        # Legend: the web draws CSS dots, the TUI "●"; the labels and order match.
        labels = [item["label"] for item in view["fleet"]["legend"]]
        self.assertEqual(web["fleet"]["legend"], " ".join(labels))
        self.assertIn(" ".join(f"● {label}" for label in labels), tui["fleet_text"])

        # Health: averages and events cell by cell, the rest by value.
        self.assertEqual(web["health"]["averages"], tui["averages"])
        self.assertEqual(web["health"]["events"], tui["events"])
        self.assertEqual(web["health"]["total"], {"text": view["health"]["health"]["text"],
                                                  "tone": view["health"]["health"]["tone"]})
        self.assertIn(web["health"]["total"]["text"], plain(tui["health_title"]))
        self.assertEqual([item["tone"] for item in web["health"]["counts"]], segment_tones(tui["health_counts"], "   "))
        for value in [web["health"]["updated"], web["health"]["services"], web["health"]["averages_updated"]] + \
                [item["text"] for item in web["health"]["counts"]]:
            self.assertIn(value, tui["health_text"])
        if not view["health"]["events"]:
            self.assertIn(web["health"]["events_text"], tui["health_text"])

        # Mining: every value of every card, the DGB card and Braiins in both.
        mining = view["mining"]
        self.assertEqual(len(web["mining"]["cards"]), len(mining["cards"]))
        self.assertEqual(len(tui["mining_cards"]), len(mining["cards"]) + (1 if mining["dgb"] else 0))
        for card, web_card, tui_card in zip(mining["cards"], web["mining"]["cards"], tui["mining_cards"]):
            values = [card["name"], card["subtitle"], card["hashrate"], card["working"]["text"]]
            values += [miner["name"] for miner in card["miners"]] + ([card["fallback"]] if card["fallback"] else [])
            values += list(card["solo"].values()) if card["solo"] else []
            for value in values:
                self.assertIn(value, web_card, value)
                self.assertIn(value, tui_card, value)
        self.assertEqual(web["mining"]["dgb_hidden"], mining["dgb"] is None)
        if mining["dgb"]:
            for key in ("hashrate", "session_best", "historic_best", "network", "best_pct", "day", "month"):
                self.assertIn(mining["dgb"][key], web["mining"]["dgb_text"])
                self.assertIn(mining["dgb"][key], tui["mining_cards"][-1])
            self.assertIn(mining["dgb"]["working"]["text"], tui["mining_cards"][-1])
        for value in (web["mining"]["total"], web["mining"]["updated"], web["mining"]["allocation_legend"]):
            self.assertIn(value, tui["mining_text"])
        self.assertEqual(web["mining"]["braiins_hidden"], not tui["braiins_shown"])
        if not web["mining"]["braiins_hidden"]:
            for worker in mining["braiins"]["workers"]:
                for value in (worker["name"], worker["hashrate"], worker["detail"]):
                    self.assertIn(value, web["mining"]["braiins"])
                    self.assertIn(value, tui["mining_text"])

    async def test_live_view_matches(self):
        await self.check_case("live")

    async def test_empty_view_matches(self):
        await self.check_case("empty")


if __name__ == "__main__":
    unittest.main()
