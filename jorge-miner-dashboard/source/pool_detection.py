"""Identify the pool a miner is mining on from what the miner itself reports.

AxeOS / NerdOS report stratumURL, stratumPort, stratumUser and whether they
are on the fallback pool. This module turns that into a pool profile. It
keeps only the pool name, host, port, coin and worker name; the stratum user
(which can hold a payout address) and the password are never stored or
returned.
"""
from ipaddress import ip_address
import re

# name, kind ("solo" or "pool"), coin (None: read from the payout address)
PROFILES = {
    "Umbrel Solo": ("solo", "BTC"),
    "Braiins": ("pool", "BTC"),
    "unMineable": ("pool", None),
    "LetsMine Solo": ("solo", "BTC"),
    "BCH SoloPool": ("solo", "BCH"),
    "DGB SoloPool": ("solo", "DGB"),
    "CKPool Solo": ("solo", "BTC"),
    "Public Pool": ("solo", "BTC"),
    "NerdMiners Solo": ("solo", "BTC"),
    "DGB SHA-256d": ("solo", "DGB"),
}

# (host pattern, port or None, profile name). First match wins.
HOST_RULES = [
    (re.compile(r"(^|\.)braiins\.com$"), None, "Braiins"),
    (re.compile(r"(^|\.)unmineable\.com$"), None, "unMineable"),
    (re.compile(r"(^|\.)letsmine\.it$"), None, "LetsMine Solo"),
    (re.compile(r"^bch\.solopool\.org$"), None, "BCH SoloPool"),
    (re.compile(r"^dgb(-sha)?\.solopool\.org$"), None, "DGB SoloPool"),
    (re.compile(r"(^|\.)ckpool\.org$"), None, "CKPool Solo"),
    (re.compile(r"(^|\.)public-pool\.io$"), None, "Public Pool"),
    (re.compile(r"(^|\.)nerdminers\.org$"), None, "NerdMiners Solo"),
]

UMBREL_PUBLIC_POOL_PORT = 2018


def _truthy(value):
    return str(value).strip().lower() in ("1", "true", "yes")


def _is_local_host(host):
    if host in ("umbrel.local", "localhost"):
        return True
    try:
        address = ip_address(host)
    except ValueError:
        return host.endswith(".local")
    return address.is_private or address.is_loopback


def coin_from_address(user):
    """Guess the payout coin from a solo-style 'address.worker' login."""
    address = str(user or "").split(".", 1)[0].strip()
    lowered = address.lower()
    if lowered.startswith("bitcoincash:"):
        return "BCH"
    if lowered.startswith(("bc1", "tb1")) or (address[:1] in ("1", "3") and 26 <= len(address) <= 35):
        return "BTC"
    if lowered.startswith("dgb1") or (address[:1] in ("D", "S") and 26 <= len(address) <= 35):
        return "DGB"
    if address[:1] in ("q", "p") and len(address) == 42:
        return "BCH"
    return None


def worker_from_user(user):
    user = str(user or "")
    if "." not in user:
        return ""
    return user.rsplit(".", 1)[1].split("#", 1)[0].strip()[:48]


def profile_for(host, port, local_overrides=None):
    """Profile name for host:port, or None when the pool is not recognized."""
    host = str(host or "").strip().lower()
    if not host:
        return None
    for (rule_host, rule_port), name in (local_overrides or {}).items():
        if host == rule_host and (rule_port is None or rule_port == port):
            return name
    for pattern, rule_port, name in HOST_RULES:
        if pattern.search(host) and (rule_port is None or rule_port == port):
            return name
    if _is_local_host(host) and port == UMBREL_PUBLIC_POOL_PORT:
        return "Umbrel Solo"
    return None


def detect_office_pool(entry, local_overrides=None):
    """Detected pool from an Office Pi feed entry (pool_host/port/fallback/worker), or None.

    The Pi sends only the active server, its port, the fallback flag and the
    worker name (never the stratum user or password).
    """
    if not isinstance(entry, dict):
        return None
    host = str(entry.get("pool_host") or "").strip()
    if not host:
        return None
    worker = str(entry.get("pool_worker") or "").strip()[:48]
    fallback = _truthy(entry.get("pool_fallback"))
    prefix = "fallbackStratum" if fallback else "stratum"
    detected = detect_pool({
        "isUsingFallbackStratum": fallback,
        f"{prefix}URL": host,
        f"{prefix}Port": entry.get("pool_port"),
    }, local_overrides)
    if detected:
        detected["worker"] = worker
    return detected


def detect_pool(info, local_overrides=None):
    """Return the detected pool for one miner's /api/system/info, or None."""
    if not isinstance(info, dict):
        return None
    fallback = _truthy(info.get("isUsingFallbackStratum"))
    prefix = "fallbackStratum" if fallback else "stratum"
    host = str(info.get(f"{prefix}URL") or "").strip()
    if not host:
        return None
    # Some firmware stores "stratum+tcp://host:port" in the URL field.
    host = re.sub(r"^[a-z0-9+]+://", "", host, flags=re.I).split("/", 1)[0]
    port = info.get(f"{prefix}Port")
    if ":" in host:
        host, _, embedded = host.partition(":")
        port = port or embedded
    try:
        port = int(port) if port not in (None, "") else None
    except (TypeError, ValueError):
        port = None
    user = info.get(f"{prefix}User")

    name = profile_for(host, port, local_overrides)
    if name:
        kind, coin = PROFILES[name]
    else:
        kind, coin = "unknown", None
        name = f"{host}:{port}" if port else host
    if coin is None:
        coin = coin_from_address(user) if kind != "pool" else None
    return {
        "name": name,
        "kind": kind,
        "coin": coin or "",
        "host": host.lower(),
        "port": port,
        "worker": worker_from_user(user),
        "fallback": fallback,
        "known": kind != "unknown",
    }
