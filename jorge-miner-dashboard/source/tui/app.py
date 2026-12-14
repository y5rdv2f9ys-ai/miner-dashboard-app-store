"""Read-only terminal mirror of the web dashboard.

Three pages, like the web: 1 Fleet, 2 Health & Events, 3 Mining. Everything
shown comes from /api/view (display_view.py), the same view the web page
draws, so the two always match.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import time

from textual.app import App
from textual.binding import Binding
from textual.css.query import NoMatches
from textual.widgets import Static

from .api_client import DashboardAPIClient, DashboardAPIError
from .views import FleetScreen, HealthScreen, MiningScreen

PAGE_NAMES = ["fleet", "health", "mining"]


class MinerDashboardApp(App):
    TITLE = "Jorge Miner Dashboard"
    ENABLE_COMMAND_PALETTE = False
    REFRESH_SECONDS = 10
    STALE_SECONDS = 30

    CSS = """
    Screen { background: #0f0f0f; color: #e4e4e7; }
    .page-body { height: 1fr; padding: 0 2; }
    .title { text-style: bold; margin-top: 1; }
    .dim { color: #8b8b8b; }
    .center { text-align: center; width: 1fr; }
    .heading { text-style: bold; color: #d4d4d8; margin-top: 1; }
    .box { border: round #27272a; padding: 0 1; margin-top: 1; }
    .legend { background: #18181b; padding: 0 1; margin-top: 1; }
    #fleet-summary { margin-top: 1; }
    DataTable { height: auto; max-height: 100%; margin-top: 1; border: round #27272a; }
    DataTable > .datatable--header { background: #18181b; color: #a1a1aa; text-style: bold; }
    #health-columns { height: auto; layout: vertical; }
    #health-columns.wide { layout: horizontal; }
    #health-columns .column { height: auto; width: 1fr; }
    #health-columns.wide .column { margin-right: 2; }
    .card { border: round #3f3f46; padding: 0 1; margin-top: 1; height: auto; }
    .braiins { border: round #7c3aed; }
    #mining-cards { height: auto; }
    .bottom-bar { dock: bottom; height: 2; }
    .nav-line { height: 1; padding: 0 2; background: #0f0f0f; color: #a1a1aa; }
    .api-status { height: 1; padding: 0 2; background: #18181b; color: #8b8b8b; }
    """

    BINDINGS = [
        Binding("1", "show_page(0)", "Fleet", show=False),
        Binding("2", "show_page(1)", "Health & Events", show=False),
        Binding("3", "show_page(2)", "Mining", show=False),
        Binding("right", "next_page", "Next", show=False),
        Binding("left", "previous_page", "Previous", show=False),
        Binding("r", "refresh", "Refresh", show=False),
        Binding("q", "quit", "Quit", show=False),
    ]

    SCREENS = {"fleet": FleetScreen, "health": HealthScreen, "mining": MiningScreen}

    def __init__(
        self,
        api_client: DashboardAPIClient | None = None,
        enable_periodic_refresh: bool = True,
        threaded_requests: bool = True,
    ):
        super().__init__()
        self.api_client = api_client or DashboardAPIClient(
            os.environ.get("MINER_DASHBOARD_URL", "http://127.0.0.1:5057")
        )
        self.view: dict | None = None
        self.page = 0
        self.last_success_at: float | None = None
        self.last_error: str | None = None
        self.enable_periodic_refresh = enable_periodic_refresh
        self.threaded_requests = threaded_requests

    async def on_mount(self) -> None:
        await self.push_screen(PAGE_NAMES[0])
        await self.refresh_data()
        if self.enable_periodic_refresh:
            self.set_interval(self.REFRESH_SECONDS, self.action_refresh)

    async def refresh_data(self) -> None:
        try:
            view = (
                await asyncio.to_thread(self.api_client.get_view)
                if self.threaded_requests
                else self.api_client.get_view()
            )
        except DashboardAPIError as error:
            self.last_error = str(error)
        except Exception as error:
            self.last_error = f"Dashboard API unavailable: {error}"
        else:
            self.view = view
            self.last_success_at = time.monotonic()
            self.last_error = None
            self.render_current()
        self.update_api_status()

    def render_current(self) -> None:
        render = getattr(self.screen, "render_view", None)
        if render and self.view:
            render(self.view)

    def update_api_status(self) -> None:
        try:
            status = self.screen.query_one(".api-status", Static)
        except NoMatches:
            return
        updated = (self.view or {}).get("updated") or "unknown"
        stale = self.last_success_at is None or time.monotonic() - self.last_success_at > self.STALE_SECONDS
        if self.last_error:
            status.update(f"[#ef4444]API ERROR[/] · showing last data · {self.last_error}")
        elif stale:
            status.update(f"[#facc15]STALE[/] · dashboard time {updated}")
        else:
            status.update(f"[#4ade80]CONNECTED[/] · dashboard time {updated} · refresh {self.REFRESH_SECONDS}s")

    def action_refresh(self) -> None:
        self.run_worker(self.refresh_data(), group="api-refresh", exclusive=True)

    def action_show_page(self, page: int) -> None:
        self.page = max(0, min(len(PAGE_NAMES) - 1, int(page)))
        self.switch_screen(PAGE_NAMES[self.page])
        self.screen.call_after_refresh(self.render_current)
        self.screen.call_after_refresh(self.update_api_status)

    def action_next_page(self) -> None:
        if self.page < len(PAGE_NAMES) - 1:
            self.action_show_page(self.page + 1)

    def action_previous_page(self) -> None:
        if self.page > 0:
            self.action_show_page(self.page - 1)


def main() -> None:
    parser = argparse.ArgumentParser(description="Read-only Jorge Miner Dashboard terminal view")
    parser.add_argument(
        "--url",
        default=os.environ.get("MINER_DASHBOARD_URL", "http://127.0.0.1:5057"),
        help="Dashboard base URL (default: http://127.0.0.1:5057)",
    )
    args = parser.parse_args()
    MinerDashboardApp(DashboardAPIClient(args.url)).run()


if __name__ == "__main__":
    main()
