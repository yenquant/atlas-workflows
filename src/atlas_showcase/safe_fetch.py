"""Fetching third-party websites without becoming an SSRF vector.

Checking a URL and then letting the HTTP client resolve the name again leaves a gap: with DNS rebinding, the second answer
can be an internal address. Here the check happens where the connection is made. `GuardedBackend` resolves the name,
refuses it unless every address is public, and connects to the address it checked. TLS still verifies the certificate
against the host name. `validate_url` is only an early, friendly refusal.

`safe_get` always builds its own guarded client, so callers cannot pass an unguarded one by accident.

Not covered, by design of this sample: robots.txt (the production crawler honours it), a hard limit on slow response
headers, and fallback to a second address. Run crawlers with network-level egress rules as well; this is one layer.
"""
import functools
import ipaddress
import socket
import time
from urllib.parse import urljoin, urlsplit

import httpcore
import httpx

MAX_REDIRECTS = 3
MAX_BYTES = 1_000_000
MAX_SECONDS = 30
ALLOWED_PORTS = (80, 443)
_NAT64 = ipaddress.ip_network("64:ff9b::/96")


class UnsafeURL(ValueError):
    pass


def is_public(ip: str) -> bool:
    if "%" in ip:  # a scoped (interface-local) IPv6 address
        return False
    addr = ipaddress.ip_address(ip)
    if isinstance(addr, ipaddress.IPv6Address):  # IPv6 forms that carry an IPv4 address are judged by that address
        inner = addr.ipv4_mapped or addr.sixtofour or (addr.teredo[1] if addr.teredo else None)
        if inner is None and addr in _NAT64:
            inner = ipaddress.IPv4Address(int(addr) & 0xFFFFFFFF)
        addr = inner or addr
    return addr.is_global and not (addr.is_multicast or addr.is_reserved or addr.is_unspecified)


def resolve_public(host: str, port: int, resolve=socket.getaddrinfo) -> str:
    """The address to connect to. Refused unless every address the name resolves to is public."""
    try:
        ips = [info[4][0] for info in resolve(host, port, proto=socket.IPPROTO_TCP)]
    except (socket.gaierror, UnicodeError) as e:
        raise UnsafeURL("host does not resolve") from e
    if not ips or not all(is_public(ip) for ip in ips):
        raise UnsafeURL("host resolves to a non-public address")
    return ips[0]


class GuardedBackend(httpcore.NetworkBackend):
    """Resolve, check and connect as one step, for every connection the client opens."""

    def __init__(self, resolve=socket.getaddrinfo, inner: httpcore.NetworkBackend | None = None):
        self._resolve, self._inner = resolve, inner or httpcore.SyncBackend()

    def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        if port not in ALLOWED_PORTS:
            raise UnsafeURL(f"port not allowed: {port}")
        ip = resolve_public(host, port, self._resolve)
        return self._inner.connect_tcp(ip, port, timeout=timeout, local_address=local_address, socket_options=socket_options)

    def connect_unix_socket(self, path, timeout=None, socket_options=None):
        raise UnsafeURL("unix sockets are not allowed")


# One verifying TLS context for the process: loading the CA list takes most of a second.
_tls = functools.cache(httpx.create_ssl_context)


def _guarded_client(resolve, inner) -> httpx.Client:
    transport = httpx.HTTPTransport(verify=_tls())
    if not hasattr(transport, "_pool"):  # private httpx attribute (version pinned): never run unguarded if it moves
        raise RuntimeError("unsupported httpx version: cannot install the connection guard")
    transport._pool = httpcore.ConnectionPool(ssl_context=_tls(), network_backend=GuardedBackend(resolve, inner))
    # trust_env=False: otherwise a proxy from the environment would make the connection, outside this guard
    return httpx.Client(transport=transport, timeout=10, trust_env=False, follow_redirects=False,
                        headers={"User-Agent": "atlas-showcase/0.2", "Accept-Encoding": "identity"})


def validate_url(url: str, resolve=socket.getaddrinfo) -> str:
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as e:
        raise UnsafeURL("malformed URL") from e
    if parts.scheme not in ("http", "https"):
        raise UnsafeURL(f"scheme not allowed: {parts.scheme or 'none'}")
    if parts.username is not None or parts.password is not None:
        raise UnsafeURL("credentials in URL")
    if not parts.hostname:
        raise UnsafeURL("no host")
    port = port if port is not None else (443 if parts.scheme == "https" else 80)
    if port not in ALLOWED_PORTS:
        raise UnsafeURL(f"port not allowed: {port}")
    resolve_public(parts.hostname, port, resolve)
    return url


def safe_get(url: str, resolve=socket.getaddrinfo, inner: httpcore.NetworkBackend | None = None) -> tuple[str, int, str]:
    """GET with every redirect hop validated. Returns (final_url, status, text). `inner` replaces the sockets in tests."""
    deadline = time.monotonic() + MAX_SECONDS
    with _guarded_client(resolve, inner) as client:
        for _ in range(MAX_REDIRECTS + 1):
            validate_url(url, resolve)
            with client.stream("GET", url) as r:
                if r.status_code in (301, 302, 303, 307, 308) and "location" in r.headers:
                    url = urljoin(url, r.headers["location"])
                    continue
                if r.headers.get("content-encoding", "identity").strip().lower() != "identity":
                    raise UnsafeURL("compressed response refused")  # a small one could expand far beyond MAX_BYTES
                body = bytearray()
                for chunk in r.iter_bytes(65536):
                    body += chunk
                    if len(body) >= MAX_BYTES:
                        break
                    if time.monotonic() > deadline:
                        raise httpx.ReadTimeout("response took too long", request=r.request)
                ctype = r.headers.get("content-type", "").split(";")[0].strip().lower()
                readable = ctype in ("text/html", "text/plain", "application/xhtml+xml")
                return url, r.status_code, bytes(body[:MAX_BYTES]).decode(r.encoding or "utf-8", errors="replace") if readable else ""
    raise UnsafeURL("too many redirects")
