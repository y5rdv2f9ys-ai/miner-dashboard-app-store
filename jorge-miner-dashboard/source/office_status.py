"""Read-only Office Pi status feed for off-site miners.

The office Raspberry Pi (PiMiner-Bridge) controls its miners locally and
publishes their state to a private GitHub repository. This module only READS
that file and decorates dashboard rows; it never contacts or controls miners.

The GitHub token lives in the app's persistent data directory and is never
logged, cached, or returned by any API.
"""
from pathlib import Path
import json
import os
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

OFFICE_STATUS_URL = os.environ.get(
    "OFFICE_STATUS_URL",
    "https://api.github.com/repos/y5rdv2f9ys-ai/office-miner-data/contents/office_status.json",
)
POLL_INTERVAL = 300
STALE_AFTER_SECONDS = 15 * 60
OFFICE_MINERS = ("Bitaxe8", "NQaxe", "NOctaxe")
STEP_TO_THERMAL = {
    "BASE": "STABLE",
    "COOLING": "COOLING",
    "REDUCED": "COOLING",
    "MAX COOLING": "MAX COOLING",
}


class _NoRedirect(HTTPRedirectHandler):
    """Never forward the Authorization header to another host."""

    def redirect_request(self, *args, **kwargs):
        return None


def _opener():
    return build_opener(_NoRedirect)


def _finite(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number and abs(number) != float("inf") else None


def validate_payload(payload):
    if not isinstance(payload, dict) or not isinstance(payload.get("miners"), list):
        raise ValueError("office status payload has no miners list")
    if _finite(payload.get("updated_unix")) is None:
        raise ValueError("office status payload has no updated_unix")
    return payload


class OfficeStatusClient:
    def __init__(self, data_dir, url=OFFICE_STATUS_URL, opener=None, clock=time.time):
        data_dir = Path(data_dir)
        self.token_path = data_dir / ".office_github_token"
        self.cache_path = data_dir / "office_status_cache.json"
        self.url = url
        self.opener = opener or _opener()
        self.clock = clock
        self.lock = threading.Lock()
        self.data = None
        self.fetched_at = None
        self.last_ok = None
        self.last_error = None
        self._load_cache()

    def _load_cache(self):
        try:
            cached = json.loads(self.cache_path.read_text())
            self.data = validate_payload(cached["data"])
            self.fetched_at = _finite(cached.get("fetched_at"))
        except (OSError, ValueError, KeyError, TypeError):
            self.data = None

    def _save_cache(self):
        tmp = self.cache_path.with_name(self.cache_path.name + ".tmp")
        tmp.write_text(json.dumps({"fetched_at": self.fetched_at, "data": self.data}))
        os.replace(tmp, self.cache_path)

    def configured(self):
        return self.token_path.exists()

    def _token(self):
        token = self.token_path.read_text().strip()
        if not token:
            raise ValueError("office token file is empty")
        return token

    def fetch_once(self):
        """Fetch and validate the file; keep the last good copy on any failure."""
        try:
            request = Request(self.url, headers={
                "Authorization": f"Bearer {self._token()}",
                "Accept": "application/vnd.github.raw+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "miner-dashboard",
            })
            with self.opener.open(request, timeout=15) as response:
                payload = validate_payload(json.loads(response.read().decode("utf-8")))
        except HTTPError as error:
            return self._fail(f"HTTP {error.code}")
        except URLError as error:
            return self._fail(f"network error: {type(error.reason).__name__}")
        except FileNotFoundError:
            return self._fail("token not configured")
        except (OSError, ValueError) as error:
            # Messages here come from our own validation or JSON parsing, never the token.
            return self._fail(f"{type(error).__name__}")
        with self.lock:
            self.data = payload
            self.fetched_at = self.clock()
            self.last_ok = True
            self.last_error = None
        try:
            self._save_cache()
        except OSError:
            pass
        return True

    def _fail(self, reason):
        with self.lock:
            changed = self.last_error != reason
            self.last_ok = False
            self.last_error = reason
        if changed:
            print(f"Office Pi status fetch failed: {reason}", flush=True)
        return False

    def loop(self):
        while True:
            self.fetch_once()
            time.sleep(POLL_INTERVAL)

    def start(self):
        thread = threading.Thread(target=self.loop, name="office-status", daemon=True)
        thread.start()
        return thread

    def state(self, now=None):
        now = self.clock() if now is None else now
        with self.lock:
            data, last_ok, last_error = self.data, self.last_ok, self.last_error
        updated = _finite((data or {}).get("updated_unix"))
        age = max(0, now - updated) if updated is not None else None
        stale = data is None or last_ok is False or age is None or age > STALE_AFTER_SECONDS
        return {
            "configured": self.configured(),
            "data": data,
            "age_seconds": age,
            "stale": stale,
            "last_ok": last_ok,
            "last_error": last_error,
        }

    def diagnostics(self, now=None):
        state = self.state(now)
        data = state["data"] or {}
        return {
            "configured": state["configured"],
            "updated": data.get("updated"),
            "age_seconds": None if state["age_seconds"] is None else round(state["age_seconds"]),
            "stale": state["stale"],
            "last_fetch_ok": state["last_ok"],
            "last_error": state["last_error"],
        }


def _vr_temp(entry):
    """Display-only VR temp; null, missing or negative means not reported."""
    value = _finite((entry or {}).get("vr_temp"))
    return value if value is not None and value >= 0 else None


def office_thermal(entry):
    """Map one Office Pi miner entry to the dashboard's thermal label."""
    if str(entry.get("control") or "").lower() == "monitor":
        return "STABLE"
    return STEP_TO_THERMAL.get(str(entry.get("step") or "").strip().upper(), "—")


def _apply_hashrate(item, entry, stale):
    """Use the miner-reported Office Pi hashrate as the row's TH.

    Fresh data: th/online/status come from the Office Pi, the same kind of
    device-reported number home miners get from their local API.
    Stale or missing: fall back to the Braiins 60m pool average (the 5m pool
    value is too noisy for small miners).
    """
    hashrate = None if stale else _finite((entry or {}).get("hashrate_th"))
    if hashrate is not None and hashrate >= 0:
        online = (entry or {}).get("online") is not False and hashrate > 0
        item["th"] = hashrate
        item["th_source"] = "OFFICE_PI"
        item["online"] = online
        status = "OFF-SITE" if online else "OFF-SITE INACTIVE"
        item["status"] = status
        item["status_class"] = status.replace(" ", "-")
        return False
    pool_60m = _finite(item.get("hash_rate_60m_th"))
    if pool_60m is not None:
        item["th"] = pool_60m
    item["th_source"] = "BRAIINS_60M"
    return True


def apply_office_status(fleet, state):
    """Decorate the three off-site rows with Office Pi data.

    Sets th/online/status from the Office Pi hashrate (see _apply_hashrate)
    and adds an "office" sub-dict for display. temp/vr_temp used by alerts and
    the home thermal loop are left untouched.
    """
    data = state.get("data") or {}
    by_name = {
        str(entry.get("name", "")).casefold(): entry
        for entry in data.get("miners", []) or []
        if isinstance(entry, dict)
    }
    age = state.get("age_seconds")
    age_min = None if age is None else int(age // 60)
    for item in fleet:
        if item.get("location_scope") != "OFF-SITE" or item.get("name") not in OFFICE_MINERS:
            continue
        entry = by_name.get(str(item["name"]).casefold())
        stale = state.get("stale", True) or entry is None
        if stale:
            thermal = "STALE"
            note = (f"Office Pi data {age_min} min old" if age_min is not None and entry is not None
                    else "Office Pi data unavailable")
        else:
            thermal = office_thermal(entry)
            note = "Remote · Office Pi"
        th_stale = _apply_hashrate(item, entry, stale)
        item["office"] = {
            "th_stale": th_stale,
            "asic_temp": _finite((entry or {}).get("asic_temp")),
            "freq": _finite((entry or {}).get("frequency")),
            "vr_temp": _vr_temp(entry),  # display only; thermal uses step/asic_temp
            "thermal_status": thermal,
            "stale": stale,
            "age_minutes": age_min,
            "note": note,
            "step": (entry or {}).get("step"),
            "control": (entry or {}).get("control"),
            # Pool report from the Pi (1.2.42+ feed); ignored while stale.
            "pool_report": None if stale or not (entry or {}).get("pool_host") else {
                key: entry.get(key) for key in ("pool_host", "pool_port", "pool_fallback", "pool_worker")
            },
        }
        item["management"] = "OFFICE_PI"
        item["thermal_status"] = thermal
    return fleet
