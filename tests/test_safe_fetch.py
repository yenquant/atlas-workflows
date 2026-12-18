import socket

import httpx
import pytest

from atlas_showcase.safe_fetch import UnsafeURL, safe_get, validate_url

TABLE = {"site.example": "93.184.216.34", "inside.example": "10.0.0.5", "meta.example": "169.254.169.254",
         "loop.example": "127.0.0.1", "v6.example": "::ffff:127.0.0.1"}


def resolver(host, port, proto=None):
    ip = TABLE.get(host)
    if ip is None:
        raise socket.gaierror
    return [(socket.AF_INET6 if ":" in ip else socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port))]


@pytest.mark.parametrize("url", ["ftp://site.example/", "https://user:pw@site.example/", "https://site.example:8443/",
                                 "https://inside.example/", "https://meta.example/latest", "http://loop.example/",
                                 "http://v6.example/", "https://missing.example/", "https:///nohost"])
def test_unsafe_urls_are_refused_before_any_request(url):
    with pytest.raises(UnsafeURL):
        validate_url(url, resolve=resolver)


def test_public_url_allowed():
    assert validate_url("https://site.example/contact", resolve=resolver)


def _client(location):
    def handler(req):
        if req.url.path == "/":
            return httpx.Response(302, headers={"location": location})
        return httpx.Response(200, text="<p>ok</p>", headers={"content-type": "text/html"})
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_each_redirect_hop_is_validated():
    with pytest.raises(UnsafeURL):
        safe_get(_client("http://meta.example/latest/meta-data"), "https://site.example/", resolve=resolver)
    final, status, text = safe_get(_client("/contact"), "https://site.example/", resolve=resolver)
    assert final == "https://site.example/contact" and status == 200 and "ok" in text


def test_redirect_loops_are_bounded():
    loop = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(302, headers={"location": "/"})))
    with pytest.raises(UnsafeURL, match="too many redirects"):
        safe_get(loop, "https://site.example/", resolve=resolver)
