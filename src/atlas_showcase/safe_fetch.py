"""Fetching third-party websites without becoming an SSRF vector.

Every URL, and every redirect hop, is checked before any request is made: only http(s), no embedded credentials,
standard ports, and every address the host name resolves to must be a public (globally routable) address. The resolver
is injectable so the rules are testable without network access.
"""
import ipaddress
import socket
from urllib.parse import urljoin, urlsplit

import httpx

MAX_REDIRECTS = 3
MAX_BYTES = 1_000_000
ALLOWED_PORTS = {None, 80, 443}


class UnsafeURL(ValueError):
    pass


def _public(ip: str) -> bool:
    addr = ipaddress.ip_address(ip)
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    return addr.is_global and not addr.is_multicast


def validate_url(url: str, resolve=socket.getaddrinfo) -> str:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise UnsafeURL(f"scheme not allowed: {parts.scheme or 'none'}")
    if parts.username or parts.password:
        raise UnsafeURL("credentials in URL")
    if not parts.hostname:
        raise UnsafeURL("no host")
    try:
        port = parts.port
    except ValueError as e:
        raise UnsafeURL("invalid port") from e
    if port not in ALLOWED_PORTS:
        raise UnsafeURL(f"port not allowed: {port}")
    try:
        infos = resolve(parts.hostname, port or (443 if parts.scheme == "https" else 80), proto=socket.IPPROTO_TCP)
    except socket.gaierror as e:
        raise UnsafeURL("host does not resolve") from e
    ips = {info[4][0] for info in infos}
    if not ips or not all(_public(ip) for ip in ips):
        raise UnsafeURL("host resolves to a non-public address")
    return url


def safe_get(client: httpx.Client, url: str, resolve=socket.getaddrinfo) -> tuple[str, int, str]:
    """GET with manual redirect handling, so each hop is validated. Returns (final_url, status, text)."""
    for _ in range(MAX_REDIRECTS + 1):
        validate_url(url, resolve)
        with client.stream("GET", url, follow_redirects=False, timeout=15) as r:
            if r.is_redirect and "location" in r.headers:
                url = urljoin(url, r.headers["location"])
                continue
            body = b""
            for chunk in r.iter_bytes():
                body += chunk
                if len(body) > MAX_BYTES:
                    break
            ctype = r.headers.get("content-type", "")
            text = body[:MAX_BYTES].decode(r.encoding or "utf-8", errors="replace") if "html" in ctype or "text" in ctype else ""
            return url, r.status_code, text
    raise UnsafeURL("too many redirects")
