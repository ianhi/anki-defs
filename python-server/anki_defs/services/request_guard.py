"""Shared request guard for both servers (python-server and the Anki add-on).

Pure functions over plain header values so the policy is unit-testable without
Bottle. Each server's ``before_request`` hook is a thin adapter around
:func:`check_request` / :func:`check_preflight`.

This module must stay dependency-free and use no relative imports: it is
copied/symlinked into the add-on as ``_services/request_guard.py``.

Checks, in order (for ``/api/*`` requests):
  1. Host allowlist (defeats DNS rebinding).
  2. Origin allowlist when an Origin header is present (defeats CSRF).
  3. ``Sec-Fetch-Site: cross-site`` is refused.
  4. Bearer token for peers that are neither loopback nor Tailscale CGNAT.

The peer is the TCP socket address (``REMOTE_ADDR``), never Bottle's
``request.remote_addr``, which blindly honours the left-most
``X-Forwarded-For`` entry and so lets any remote client claim to be loopback.
See :func:`effective_peer` for the one case where the header is believed.
"""

from __future__ import annotations

import hmac
import ipaddress
import os
import socket
import threading
import time
from dataclasses import dataclass
from urllib.parse import urlsplit

ALLOWED_HOSTS_ENV = "ANKI_DEFS_ALLOWED_HOSTS"
BIND_ENV = "ANKI_DEFS_BIND"

_TAILSCALE_NET = ipaddress.ip_network("100.64.0.0/10")
_LOOPBACK_NAMES = {"localhost", "127.0.0.1", "::1"}

PREFLIGHT_HEADERS = {
    "Access-Control-Allow-Methods": "GET, POST, PUT, DELETE, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type, Authorization",
    "Access-Control-Max-Age": "86400",
}


@dataclass(frozen=True)
class Rejection:
    status: int
    message: str


def _parse_ip(value: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        ip = ipaddress.ip_address(value)
    except ValueError:
        return None
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        return ip.ipv4_mapped
    return ip


def is_loopback_ip(ip: str) -> bool:
    parsed = _parse_ip(ip)
    return parsed is not None and parsed.is_loopback


def is_tailscale_ip(ip: str) -> bool:
    """Tailscale CGNAT range 100.64.0.0/10."""
    parsed = _parse_ip(ip)
    return isinstance(parsed, ipaddress.IPv4Address) and parsed in _TAILSCALE_NET


def bind_host() -> str:
    """Interface to listen on: ``ANKI_DEFS_BIND`` or all interfaces (Tailscale access)."""
    return os.environ.get(BIND_ENV, "").strip() or "0.0.0.0"


def effective_peer(remote_addr: str, forwarded_for: str = "") -> str:
    """The address of the real client, given the TCP peer and ``X-Forwarded-For``.

    The header is believed ONLY when the TCP peer is loopback, i.e. the request
    came through a proxy running on this machine (the Vite dev proxy with
    ``xfwd: true``). A remote peer's header is ignored entirely, so it cannot
    claim to be local.

    Which entry: the RIGHT-most. A single trusted local proxy appends the
    address of the socket it accepted to whatever the client already sent, so
    only the last entry was written by our proxy; everything before it is
    client-controlled (a remote client sending ``X-Forwarded-For: 127.0.0.1``
    produces ``127.0.0.1, <real ip>``, and trusting the left-most would grant
    it loopback trust).

    No header: a direct local connection, the peer stays loopback. A header
    whose last entry is not an IP address yields ``""``, which is neither
    loopback nor Tailscale, so the bearer token is required (safe default).
    """
    if not is_loopback_ip(remote_addr) or not forwarded_for.strip():
        return remote_addr
    last = forwarded_for.rsplit(",", 1)[-1].strip()
    return last if _parse_ip(last) is not None else ""


def host_from_header(host_header: str) -> str:
    """Hostname from a Host header value: strip port, unwrap ``[v6]``."""
    value = host_header.strip().lower()
    if value.startswith("["):
        end = value.find("]")
        return value[1:end] if end != -1 else ""
    if value.count(":") == 1:
        value = value.split(":", 1)[0]
    return value.rstrip(".")


def _own_hostnames() -> set[str]:
    try:
        name = socket.gethostname().lower()
    except OSError:
        return set()
    if not name:
        return set()
    return {name, name.split(".")[0]}


def _extra_hosts() -> set[str]:
    raw = os.environ.get(ALLOWED_HOSTS_ENV, "")
    return {h.strip().lower() for h in raw.split(",") if h.strip()}


# --- *.ts.net verification -------------------------------------------------
# Tailscale Funnel lets anyone publish a public site under *.ts.net, so the
# suffix alone proves nothing. A .ts.net name is trusted only if every address
# it resolves to is loopback or Tailscale CGNAT (i.e. it is a tailnet node).

_ALLOWED_TTL = 300.0
_REFUSED_TTL = 60.0
_CACHE_MAX = 256
_verdict_cache: dict[str, tuple[bool, float]] = {}
_cache_lock = threading.Lock()


def _resolve(hostname: str) -> list[str]:
    """Resolve to address strings; patchable in tests. Empty on failure."""
    try:
        infos = socket.getaddrinfo(hostname, None)
    except (socket.gaierror, OSError):
        return []
    return [str(info[4][0]) for info in infos]


def _ts_net_resolves_locally(hostname: str) -> bool:
    now = time.monotonic()
    with _cache_lock:
        cached = _verdict_cache.get(hostname)
        if cached and cached[1] > now:
            return cached[0]
    addrs = _resolve(hostname)
    ok = bool(addrs) and all(is_loopback_ip(a) or is_tailscale_ip(a) for a in addrs)
    ttl = _ALLOWED_TTL if ok else _REFUSED_TTL
    with _cache_lock:
        if len(_verdict_cache) >= _CACHE_MAX:
            for key in [k for k, (_, exp) in _verdict_cache.items() if exp <= now]:
                del _verdict_cache[key]
            while len(_verdict_cache) >= _CACHE_MAX:
                del _verdict_cache[next(iter(_verdict_cache))]
        _verdict_cache[hostname] = (ok, now + ttl)
    return ok


def is_host_allowed(hostname: str) -> bool:
    if not hostname:
        return False
    if hostname in _LOOPBACK_NAMES or is_tailscale_ip(hostname):
        return True
    if hostname in _own_hostnames() or hostname in _extra_hosts():
        return True
    return hostname.endswith(".ts.net") and _ts_net_resolves_locally(hostname)


def origin_hostname(origin: str) -> str:
    """Hostname of an Origin header; empty string if unparseable or ``null``."""
    if not origin or origin.strip().lower() == "null":
        return ""
    try:
        return (urlsplit(origin.strip()).hostname or "").lower().rstrip(".")
    except ValueError:
        return ""


def is_origin_allowed(origin: str) -> bool:
    return is_host_allowed(origin_hostname(origin))


def check_preflight(*, host: str, origin: str) -> Rejection | None:
    """Host + Origin checks only (preflights carry no credentials)."""
    if not is_host_allowed(host_from_header(host)):
        return Rejection(403, "Forbidden: host not allowed")
    if origin and not is_origin_allowed(origin):
        return Rejection(403, "Forbidden: origin not allowed")
    return None


def check_request(
    *,
    host: str,
    origin: str,
    sec_fetch_site: str,
    peer_ip: str,
    authorization: str,
    token: str | None,
    forwarded_for: str = "",
    enforce_token: bool = True,
) -> Rejection | None:
    """Return None to allow, or a Rejection (status + message).

    ``peer_ip`` is the TCP peer (``REMOTE_ADDR``); ``forwarded_for`` the raw
    ``X-Forwarded-For`` header (see :func:`effective_peer`).
    """
    rejected = check_preflight(host=host, origin=origin)
    if rejected:
        return rejected
    if sec_fetch_site.strip().lower() == "cross-site":
        return Rejection(403, "Forbidden: cross-site request")
    peer = effective_peer(peer_ip, forwarded_for)
    if not enforce_token or is_loopback_ip(peer) or is_tailscale_ip(peer):
        return None
    if not token:
        return Rejection(401, "API token not configured")
    parts = authorization.split(" ", 1)
    if (
        len(parts) != 2
        or parts[0].lower() != "bearer"
        or not hmac.compare_digest(parts[1].encode(), token.encode())
    ):
        return Rejection(401, "Invalid or missing API token")
    return None


def cors_headers(origin: str) -> dict[str, str]:
    """CORS response headers: echo the Origin only when it is allowlisted."""
    headers = {"Vary": "Origin"}
    if origin and is_origin_allowed(origin):
        headers["Access-Control-Allow-Origin"] = origin
    return headers
