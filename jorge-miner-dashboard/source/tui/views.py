"""The terminal's three pages: Fleet, Health & Events and Mining.

Each mirrors the web page of the same name and draws only the view from
/api/view. Actions (Discord, log download, DGB switch, Clear History) stay on
the web page.
"""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Container, Vertical, VerticalScroll
from textual.screen import Screen
from rich.text import Text
from textual.widgets import DataTable, Static

from . import render

# Page padding (2 + 2) plus the scrollbar and a spare column.
TITLE_MARGIN = 8


class PageScreen(Screen):
    """A page: content plus the nav line (dots and hint) and the API status."""

    page = 0

    def compose(self) -> ComposeResult:
        yield from self.compose_page()
        with Vertical(classes="bottom-bar"):
            yield Static(render.nav_line(self.page), classes="nav-line")
            yield Static("Connecting…", classes="api-status")

    def compose_page(self) -> ComposeResult:
        raise NotImplementedError

    def on_mount(self) -> None:
        view = getattr(self.app, "view", None)
        if view:
            self.render_view(view)

    def on_resize(self) -> None:
        self.on_mount()

    def width(self) -> int:
        return self.size.width or self.app.size.width or 100

    def render_view(self, view: dict) -> None:
        raise NotImplementedError


def fill_table(table: DataTable, columns: list[str], rows: list[list], height: int = 1) -> None:
    signature = tuple(columns)
    if getattr(table, "_signature", None) != signature:
        table.clear(columns=True)
        for column in columns:
            table.add_column(column, key=column)
        table._signature = signature
    else:
        table.clear()
    for cells in rows:
        table.add_row(*cells, height=height)


class FleetScreen(PageScreen):
    page = 0

    def compose_page(self) -> ComposeResult:
        with VerticalScroll(classes="page-body"):
            yield Static("Fleet", id="fleet-title", classes="title")
            yield Static("Loading…", id="fleet-updated", classes="dim")
            yield Static("", id="fleet-summary")
            yield Static("", id="fleet-breakdown", classes="dim")
            yield DataTable(id="fleet-table", cursor_type="none", zebra_stripes=True, show_cursor=False)
            yield Static("", id="fleet-legend", classes="legend")
            yield Static("", id="fleet-note", classes="dim center")

    def render_view(self, view: dict) -> None:
        fleet = view["fleet"]
        width = self.width()
        self.query_one("#fleet-title", Static).update(render.title_line(fleet["title"], fleet["total"], width - TITLE_MARGIN))
        self.query_one("#fleet-updated", Static).update(fleet["updated"])
        self.query_one("#fleet-summary", Static).update(render.joined(fleet["summary"]))
        self.query_one("#fleet-breakdown", Static).update(fleet["breakdown"])
        columns = render.fleet_columns(fleet, width)
        rows = [[render.fleet_cells(row)[column] for column in columns] for row in fleet["rows"]]
        fill_table(self.query_one("#fleet-table", DataTable), columns, rows, height=2)
        self.query_one("#fleet-legend", Static).update(render.legend_line(fleet))
        self.query_one("#fleet-note", Static).update(fleet["note"])


class HealthScreen(PageScreen):
    page = 1

    def compose_page(self) -> ComposeResult:
        with VerticalScroll(classes="page-body"):
            yield Static("Health & Events", id="health-title", classes="title")
            yield Static("Loading…", id="health-updated", classes="dim")
            yield Static("", id="health-services", classes="box")
            yield Static("", id="health-counts", classes="box center")
            with Container(id="health-columns"):
                with Vertical(classes="column"):
                    yield Static("Recent thermal events", classes="heading")
                    yield DataTable(id="events-table", cursor_type="none", show_header=False, show_cursor=False)
                    yield Static("", id="events-empty", classes="dim")
                with Vertical(classes="column"):
                    yield Static("Hashrate averages", id="averages-heading", classes="heading")
                    yield DataTable(id="averages-table", cursor_type="none", zebra_stripes=True, show_cursor=False)
            yield Static("Miner log & alerts", classes="heading")
            yield Static("Log download, Discord alerts and Clear History are on the web page.",
                         id="health-tools", classes="dim box")

    def render_view(self, view: dict) -> None:
        health = view["health"]
        width = self.width()
        self.query_one("#health-title", Static).update(
            render.title_line(health["title"], render.toned(health["health"], bold=True), width - TITLE_MARGIN))
        self.query_one("#health-updated", Static).update(health["updated"])
        self.query_one("#health-services", Static).update(render.services_line(health["services"]))
        self.query_one("#health-counts", Static).update(render.joined(health["thermal_counts"], "   ", bold=True))
        self.query_one("#health-columns").set_class(width >= 120, "wide")
        events = health["events"]
        fill_table(self.query_one("#events-table", DataTable), ["Time", "Miner", "State", "Message"],
                   [render.event_cells(event) for event in events])
        self.query_one("#events-table").display = bool(events)
        empty = self.query_one("#events-empty", Static)
        empty.display = not events
        empty.update(health["events_empty"])
        heading = Text("Hashrate averages ", style="bold")
        heading.append(health["averages_updated"], style=render.DIM)
        self.query_one("#averages-heading", Static).update(heading)
        fill_table(self.query_one("#averages-table", DataTable), health["averages_columns"],
                   [render.average_cells(row) for row in health["averages"]])


class MiningScreen(PageScreen):
    page = 2

    def compose_page(self) -> ComposeResult:
        with VerticalScroll(classes="page-body"):
            yield Static("Mining", id="mining-title", classes="title")
            yield Static("Loading…", id="mining-updated", classes="dim")
            yield Static("", id="mining-allocation", classes="box")
            yield Vertical(id="mining-cards")
            yield Static("", id="mining-braiins", classes="card braiins")

    def render_view(self, view: dict) -> None:
        mining = view["mining"]
        width = self.width()
        self.query_one("#mining-title", Static).update(render.title_line(mining["title"], mining["total"], width - TITLE_MARGIN))
        self.query_one("#mining-updated", Static).update(mining["updated"])
        # Page padding (4), box border and padding (4), scrollbar (2), spare (2).
        allocation = render.allocation_bar(mining["allocation"], width - 12)
        allocation.append("\n")
        allocation.append_text(render.allocation_legend(mining["allocation"]))
        self.query_one("#mining-allocation", Static).update(allocation)

        cards = [(render.card_text(card), card.get("color", "")) for card in mining["cards"]]
        if mining.get("dgb"):
            cards.append((render.dgb_text(mining["dgb"]), "#38bdf8"))
        container = self.query_one("#mining-cards", Vertical)
        existing = list(container.children)
        if len(existing) != len(cards):
            container.remove_children()
            widgets = []
            for text, color in cards:
                widget = Static(text, classes="card")
                widget.styles.border = ("round", color or "#3f3f46")
                widgets.append(widget)
            if widgets:
                container.mount_all(widgets)
        else:
            for widget, (text, color) in zip(existing, cards):
                widget.update(text)
                widget.styles.border = ("round", color or "#3f3f46")

        braiins = self.query_one("#mining-braiins", Static)
        braiins.display = bool(mining["braiins"]["visible"])
        braiins.update(render.braiins_text(mining["braiins"], width))
