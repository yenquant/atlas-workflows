import gzip
import socket

import httpcore
import pytest

from atlas_showcase import safe_fetch
from atlas_showcase.safe_fetch import GuardedBackend, UnsafeURL, is_public, safe_get, validate_url

PUBLIC = "93.184.216.34"
TABLE = {"site.example": PUBLIC, "inside.example": "10.0.0.5", "meta.example": "169.254.169.254",
         "loop.example": "127.0.0.1", "v6.example": "::ffff:127.0.0.1"}


def info(*ips, port=443):
    return [(socket.AF_INET6 if ":" in ip else socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port)) for ip in ips]


def resolver(host, port, proto=None):
    if host not in TABLE:
        raise socket.gaierror
    return info(TABLE[host], port=port)


class FakeNetwork(httpcore.NetworkBackend):
    """Stands in for sockets: records the address of every connection attempt and replays one scripted response each."""

    def __init__(self, *responses):
        self.responses, self.connected = list(responses), []

    def connect_tcp(self, host, port, **kw):
        self.connected.append((host, port))
        return httpcore.MockStream([self.responses.pop(0)])


def response(body=b"<p>ok</p>", status="200 OK", **headers):
    h = {"content-type": "text/html", "content-length": str(len(body)), **{k.replace("_", "-"): v for k, v in headers.items()}}
    return f"HTTP/1.1 {status}\r\n".encode() + "".join(f"{k}: {v}\r\n" for k, v in h.items()).encode() + b"\r\n" + body


def redirect(to):
    return response(b"", "302 Found", location=to, connection="close")


@pytest.mark.parametrize("url", ["ftp://site.example/", "https://user:pw@site.example/", "https://@site.example/", "https://site.example:8443/",
                                 "https://site.example:0/", "https://site.example:bad/", "https://inside.example/",
                                 "https://meta.example/latest", "http://loop.example/", "http://v6.example/", "https://missing.example/",
                                 "https:///nohost", "site.example"])
def test_unsafe_urls_are_refused_before_any_connection(url):
    net = FakeNetwork()
    with pytest.raises(UnsafeURL):
        safe_get(url, resolver, net)
    assert net.connected == []


@pytest.mark.parametrize("ip,public", [
    (PUBLIC, True), ("2606:2800:220:1::1", True), ("127.0.0.1", False), ("10.1.2.3", False), ("172.16.0.1", False), ("192.168.1.1", False),
    ("169.254.169.254", False), ("100.64.0.1", False), ("0.0.0.0", False), ("224.0.0.1", False), ("255.255.255.255", False), ("::1", False),
    ("::", False), ("fe80::1", False), ("fe80::1%eth0", False), ("fc00::1", False), ("::ffff:10.0.0.1", False),
    ("64:ff9b::7f00:1", False), ("2002:7f00:1::", False)])
def test_address_classification(ip, public):
    assert is_public(ip) is public


def test_connects_to_the_address_that_was_checked():
    net = FakeNetwork(response())
    assert safe_get("https://site.example/contact", resolver, net) == ("https://site.example/contact", 200, "<p>ok</p>")
    assert net.connected == [(PUBLIC, 443)]  # the checked IP, not the host name, so nothing resolves it again


def test_dns_rebinding_between_validation_and_connection_is_refused():
    answers, net = [PUBLIC, "127.0.0.1"], FakeNetwork(response(b"internal"))
    with pytest.raises(UnsafeURL, match="non-public"):
        safe_get("http://rebind.example/", lambda h, p, proto=None: info(answers.pop(0), port=p), net)
    assert answers == [] and net.connected == []  # both answers were used; no socket was opened


def test_a_mix_of_public_and_private_answers_is_refused():
    with pytest.raises(UnsafeURL):
        validate_url("https://mixed.example/", lambda h, p, proto=None: info(PUBLIC, "10.0.0.5"))


def test_the_backend_refuses_by_itself():
    guard = GuardedBackend(resolver, FakeNetwork())
    for host, port in (("loop.example", 80), ("site.example", 22)):
        with pytest.raises(UnsafeURL):
            guard.connect_tcp(host, port)
    with pytest.raises(UnsafeURL):
        guard.connect_unix_socket("/run/some.sock")


def test_environment_proxies_are_ignored(monkeypatch):
    for var in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        monkeypatch.setenv(var, "http://127.0.0.1:3128")
    net = FakeNetwork(response())
    safe_get("https://site.example/", resolver, net)
    assert net.connected == [(PUBLIC, 443)]


def test_refuses_to_run_if_the_guard_cannot_be_installed(monkeypatch):
    monkeypatch.setattr(safe_fetch.httpx, "HTTPTransport", lambda **kw: object())
    with pytest.raises(RuntimeError):
        safe_get("https://site.example/", resolver, FakeNetwork())


def test_each_redirect_hop_is_validated():
    net = FakeNetwork(redirect("http://meta.example/latest/meta-data"), response(b"secret"))
    with pytest.raises(UnsafeURL):
        safe_get("https://site.example/", resolver, net)
    assert net.connected == [(PUBLIC, 443)]
    final, status, text = safe_get("https://site.example/", resolver, FakeNetwork(redirect("/contact"), response()))
    assert final == "https://site.example/contact" and status == 200 and "ok" in text


def test_redirect_loops_are_bounded():
    net = FakeNetwork(*[redirect("/") for _ in range(10)])
    with pytest.raises(UnsafeURL, match="too many redirects"):
        safe_get("https://site.example/", resolver, net)
    assert len(net.connected) == safe_fetch.MAX_REDIRECTS + 1


def test_response_limits():
    big = safe_get("https://site.example/", resolver, FakeNetwork(response(b"x" * (safe_fetch.MAX_BYTES + 5000))))
    assert len(big[2]) == safe_fetch.MAX_BYTES
    with pytest.raises(UnsafeURL, match="compressed"):
        safe_get("https://site.example/", resolver, FakeNetwork(response(gzip.compress(b"x" * 10_000_000), content_encoding="gzip")))
    assert safe_get("https://site.example/a.pdf", resolver, FakeNetwork(response(b"%PDF", content_type="application/pdf")))[2] == ""
