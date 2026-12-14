"""GET-only client for the dashboard's display view (/api/view)."""

from __future__ import annotations

import json
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin
from urllib.request import Request, urlopen


class DashboardAPIError(RuntimeError):
    """The dashboard view could not be retrieved or decoded."""


class DashboardAPIClient:
    """Read cached dashboard state without exposing write-capable methods."""

    def __init__(self, base_url: str = "http://127.0.0.1:5057", timeout: float = 4.0):
        self.base_url = base_url.rstrip("/") + "/"
        self.timeout = timeout

    def _get_json(self, path: str) -> dict:
        url = urljoin(self.base_url, path.lstrip("/"))
        request = Request(url, method="GET", headers={"Accept": "application/json"})
        try:
            with urlopen(request, timeout=self.timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except (HTTPError, URLError, TimeoutError, OSError) as error:
            raise DashboardAPIError(f"Dashboard API unavailable: {error}") from error
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise DashboardAPIError("Dashboard API returned malformed JSON") from error

        if not isinstance(payload, dict):
            raise DashboardAPIError("Dashboard API response must be a JSON object")
        return payload

    def get_view(self) -> dict:
        """The display view: everything the web page shows, already decided."""
        view = self._get_json("api/view")
        if not all(isinstance(view.get(key), dict) for key in ("fleet", "health", "mining")):
            raise DashboardAPIError("Dashboard API returned an unexpected view (is the dashboard 1.2.44 or newer?)")
        return view
