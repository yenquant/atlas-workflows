"""One canonical form for domains, email addresses and evidence URLs, shared by every check that compares them.

Suppression, contact history and capacity reservations must agree on what "the same" means: if each compared raw strings,
`INFO@Acme.example` could slip past a suppression of `info@acme.example`. Anything that cannot be normalised returns None,
and callers treat None as a failure, never as "no match".
"""
import re
from urllib.parse import urlsplit

import idna

_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_LOCAL = re.compile(r"[a-z0-9!#$%&'*+/=?^_`{|}~-]+(?:\.[a-z0-9!#$%&'*+/=?^_`{|}~-]+)*")


def normalise_host(value: str | None) -> str | None:
    """Lower case, no trailing dot, internationalised names as punycode. None unless it is a valid multi-label DNS name."""
    host = (value or "").strip().lower().removesuffix(".")
    if not host.isascii():
        try:
            host = idna.encode(host, uts46=True).decode("ascii")
        except idna.IDNAError:
            return None
    labels = host.split(".")
    if len(host) > 253 or len(labels) < 2 or not all(_LABEL.fullmatch(x) for x in labels) or labels[-1].isdigit():
        return None
    return host


def normalise_domain(value: str | None) -> str | None:
    """An organisation's website domain from a bare host or an http(s) URL; a leading 'www.' is dropped."""
    value = (value or "").strip()
    if "://" in value:
        value = url_host(value) or ""
    host = normalise_host(value)
    return normalise_host(host.removeprefix("www.")) if host else None


def normalise_email(value: str | None) -> str | None:
    """A plain address in lower case, or None if it is not valid. Quoted local parts and IP literals are not accepted."""
    local, at, host = (value or "").strip().lower().rpartition("@")
    host = normalise_host(host)
    if not at or not host or len(local) > 64 or not _LOCAL.fullmatch(local):
        return None
    return f"{local}@{host}"


def url_host(url: str | None) -> str | None:
    """Host of a valid absolute http(s) URL without credentials, else None."""
    url = url or ""
    if re.search(r"[\s\\\x00-\x1f\x7f]", url):
        return None
    try:
        parts = urlsplit(url)
        parts.port  # noqa: B018 - raises ValueError for an invalid port
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or parts.username is not None or parts.password is not None:
        return None
    return normalise_host(parts.hostname)


def within(host: str | None, domain: str | None) -> bool:
    """host is the domain itself or one of its subdomains. Both must already be normalised."""
    return bool(host and domain) and (host == domain or host.endswith("." + domain))


def canonical_set(values, normalise) -> set[str]:
    """Normalise a list of blocks. An entry that cannot be read raises: silently dropping an opt-out would be unsafe."""
    out = set()
    for v in values:
        if (n := normalise(v)) is None:
            raise ValueError("unreadable entry in a suppression or contact list; fix it before any outreach decision")
        out.add(n)
    return out
