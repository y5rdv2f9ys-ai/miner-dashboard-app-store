import re
import unittest
from pathlib import Path
from unittest.mock import patch

import app_v2


class WebFleetTests(unittest.TestCase):
    def setUp(self):
        self.static = Path(app_v2.APP_DIR) / "static"

    def test_thermal_counts_sit_in_the_page_1_summary_only(self):
        # 1.2.45: counts under the summary (visible without scrolling), not in a
        # legend under the table, and not repeated on page 2.
        html = (self.static / "dashboard.html").read_text()
        fleet, health = html.split('<section class="page health-page">', 1)
        self.assertLess(fleet.index('id="fleetBreakdown"'), fleet.index('id="fleetThermalCounts"'))
        self.assertLess(fleet.index('id="fleetThermalCounts"'), fleet.index('id="minerGrid"'))
        self.assertNotIn('class="legend', html)
        for gone in ('id="healthTotal"', 'id="thermalStrip"', "Stable 0"):
            self.assertNotIn(gone, health)

    def test_web_page_draws_only_the_view(self):
        # Display decisions live in display_view.py (/api/view); the TUI draws the
        # same view. The page's drawing code must not read raw snapshot fields or
        # format numbers itself, or the two could drift apart again.
        script = (self.static / "dashboard.js").read_text()
        drawing = script.split("async function resetAllRunsLogs", 1)[0]
        self.assertIn("fetch('/api/view'", script)
        for endpoint in ("/api/miners", "/api/performance", "/api/events"):
            self.assertNotIn(endpoint, script)
        for raw in ("telemetry_source", "thermal_status", "fleet_summary", "assigned_count",
                    "hash_rate_", "perf.", "miner.th", "miner.office", "location_scope",
                    "toFixed", "Number(", "health <"):
            self.assertFalse(raw in drawing, f"dashboard.js drawing code uses {raw!r}")
        self.assertIn("function renderView(view)", drawing)

    def test_dashboard_uses_compact_responsive_live_fleet_list(self):
        css = (self.static / "dashboard.css").read_text()
        html = (self.static / "dashboard.html").read_text()
        script = (self.static / "dashboard.js").read_text()
        self.assertNotIn("max-height: 430px", css)
        self.assertIn(".live-fleet-list", css)
        self.assertIn(".live-fleet-row", css)
        self.assertIn("@media (max-width: 430px)", css)
        self.assertIn("@media (max-width: 720px)", css)
        self.assertIn('class="live-fleet-list"', html)
        self.assertIn("live-fleet-head", script)
        self.assertIn("fleet-hash", script)
        self.assertNotIn("mobile-card", script)
        self.assertNotIn("Pool ${", script.split("function fleetRow", 1)[1].split("function renderFleet", 1)[0])
        self.assertIn("overflow-y: auto", css)
        self.assertRegex(css.split(".live-fleet-list", 1)[1].split("}", 1)[0], r"overflow: (hidden|clip)")

    def test_dashboard_content_is_fluid_through_tablet_and_capped_on_desktop(self):
        css = (self.static / "dashboard.css").read_text()
        content_rule = css.split(".dashboard-page > * {", 1)[1].split("}", 1)[0]
        self.assertIn("width: 100%", content_rule)
        self.assertIn("max-width: 1160px", content_rule)
        self.assertIn("margin-left: auto", content_rule)
        self.assertIn("margin-right: auto", content_rule)
        self.assertIn("@media (max-width: 720px)", css)
        self.assertIn("@media (max-width: 430px)", css)
        mobile_rule = css.split("@media (max-width: 430px)", 1)[1].split("@media (max-width: 360px)", 1)[0]
        self.assertIn(".fleet-vr", mobile_rule)
        self.assertIn(".fleet-mhz", mobile_rule)

    def test_desktop_pages_stay_full_width_and_content_scales(self):
        # 1.2.41 capped the Health page box itself at 1160 px, so on desktop it
        # sat at the left and the Mining page showed beside it. Only the page
        # content may be capped; the page box must stay one screen wide.
        css = (self.static / "dashboard.css").read_text()
        script = (self.static / "dashboard.js").read_text()
        for selector in (".health-page {", ".dashboard-page {", ".mining-page {"):
            for block in css.split(selector)[1:]:
                rule = block.split("}", 1)[0]
                self.assertNotIn("max-width", rule, selector)
                self.assertNotIn("margin: 0 auto", rule, selector)
        desktop = css.split("/* Desktop (1000 px and wider)", 1)[1]
        self.assertIn("zoom: var(--ui-zoom, 1)", desktop)
        self.assertIn("max-width: var(--content-px, 1160px)", desktop)
        self.assertIn("padding-left: var(--content-gutter, 10px)", desktop)
        self.assertIn("function fitDesktopLayout", script)
        self.assertIn("window.addEventListener('resize', scheduleLayoutFit)", script)
        self.assertIn("scheduleLayoutFit();\n}", script.split("async function loadData", 1)[1])

    def test_dashboard_has_offsite_styles_and_solo_working_summaries(self):
        css = (self.static / "dashboard.css").read_text()
        html = (self.static / "dashboard.html").read_text()
        script = (self.static / "dashboard.js").read_text()
        self.assertIn(".status.OFF-SITE", css)
        self.assertIn(".status.OFF-SITE-INACTIVE", css)
        # Pool cards are built from the detected pool list; DGB keeps a fixed card.
        self.assertIn('id="poolCards"', html)
        self.assertIn('id="allocationBar"', html)
        self.assertIn('id="dgbSoloMiners"', html)
        self.assertNotIn('id="btcSoloMiners"', html)
        self.assertNotIn('id="braiinsToday"', html)
        self.assertNotIn('id="braiinsBalance"', html)
        self.assertIn('id="braiinsWorkerList"', html)
        self.assertIn("function poolCard(", script)
        self.assertIn("mining.cards.map(poolCard)", script)
        self.assertIn("braiins.workers", script)

    def test_bottom_navigation_never_covers_page_content(self):
        css = (self.static / "dashboard.css").read_text()
        html = (self.static / "dashboard.html").read_text()
        script = (self.static / "dashboard.js").read_text()
        # One fixed bar holds the hint and dots; pages carry no hints of their own.
        self.assertNotIn("swipe-hint", html)
        self.assertEqual(len(re.findall(r'id="dot[123]"', html)), 3)
        self.assertIn('id="pageHint"', html)
        nav = css.split(".page-nav {", 1)[1].split("}", 1)[0]
        self.assertIn("position: fixed", nav)
        self.assertIn("background: #0f0f0f", nav)
        self.assertIn("height: var(--nav-height)", nav)
        reserve = css.split(".swipe-track > .page {", 1)[1].split("}", 1)[0]
        self.assertIn("var(--nav-height)", reserve)
        self.assertIn("!important", reserve)
        self.assertIn("PAGE_HINTS", script)
        self.assertIn("function goToPage(", script)

    def test_pages_are_fleet_health_and_mining(self):
        html = (self.static / "dashboard.html").read_text()
        pages = [chunk.split('"', 1)[0] for chunk in html.split('<section class="page ')[1:]]
        self.assertEqual(pages, ["dashboard-page", "health-page", "mining-page"])
        self.assertIn("<h1>Fleet</h1>", html)
        self.assertIn("Health &amp; Events", html)
        for element in ('id="eventsList"', 'id="perfRows"', 'id="discordStatus"',
                        'id="logDaySelect"', 'id="healthStatus"'):
            self.assertIn(element, html.split('class="page health-page"', 1)[1].split("</section>", 1)[0])

    def test_performance_strip_wraps_and_solo_columns_are_separated(self):
        css = (self.static / "dashboard.css").read_text()
        thermal_strip = css.split(".thermal-strip {", 1)[1].split("}", 1)[0]
        self.assertIn("display: flex", thermal_strip)
        self.assertIn("flex-wrap: wrap", thermal_strip)
        solo_row = css.split(".solo-miner-row {", 1)[1].split("}", 1)[0]
        self.assertIn("minmax(48px, auto)", solo_row)
        self.assertIn("column-gap: 10px", solo_row)

    def test_management_sources_remain_configured_local_only(self):
        configured = [
            {"name": "Managed", "enabled": True, "ip": "10.0.0.1", "type": "axeos"},
            {"name": "Bitaxe403", "enabled": False, "ip": "10.0.0.2", "type": "axeos"},
        ]
        with patch.object(app_v2, "load_miners", return_value=configured):
            payload = app_v2.miner_management_payload()
            self.assertEqual([item["name"] for item in payload["miners"]], ["Managed", "Bitaxe403"])

    def test_management_ui_exposes_capabilities_and_canonical_pool_selector(self):
        html = (self.static / "miners.html").read_text()
        script = (self.static / "miners.js").read_text()
        for field in ('name="location_scope"', 'name="telemetry_source"', 'name="worker_name"'):
            self.assertIn(field, html)
        self.assertNotIn('name="coin"', html)
        self.assertIn('value="Umbrel Solo"', html)
        self.assertIn('value="BCH SoloPool"', html)
        self.assertIn("available_braiins_workers", script)
        self.assertIn("UNADOPTED / POOL-ONLY", script)
        self.assertIn("location_scope: ''", script)
        self.assertIn("miner.location_scope ?? 'LOCAL'", script)
        self.assertIn('<option value="">Choose location…</option>', html)


if __name__ == "__main__":
    unittest.main()
