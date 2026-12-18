"""Compliance gates for business-to-business first contact, returning structured reasons.

Compliance comes before any commercial consideration, and every failure is kept, not only the first, so rejections can
be analysed. The rules shown are the general shape used in production (corporate subscribers only, proven identity, a
generic role address published on the organisation's own website, permanent suppressions, one contact ever). The
production system's commercial scoring is deliberately not included.
"""
from dataclasses import dataclass, field
from urllib.parse import urlsplit

GENERIC_LOCALPARTS = {"info", "hello", "enquiries", "enquiry", "contact", "office", "sales", "admin", "bookings", "quotes"}

# code -> (rank: lower is more fundamental, label)
REASONS = {
    "suppressed": (0, "On the suppression list"),
    "previously_contacted": (1, "Previously contacted"),
    "not_corporate": (2, "Not a limited company, PLC or LLP"),
    "inactive": (3, "Company not active"),
    "dormant": (4, "Company files dormant accounts"),
    "identity_unverified": (5, "Website does not prove which company it is"),
    "no_generic_email": (6, "No generic business address"),
    "named_address": (7, "Only a named-person address"),
    "address_not_on_own_site": (8, "Address not published on the organisation's own website"),
}


@dataclass
class Prospect:
    domain: str
    email: str | None
    email_source_url: str | None
    structure: str | None          # ltd | plc | llp | sole_trader | partnership | None
    identity: str = "not_found"    # verified_number | verified_name | not_found
    company_status: str | None = None
    dormant: bool = False
    notes: list = field(default_factory=list)


def is_generic(email: str) -> bool:
    return email.split("@", 1)[0].lower() in GENERIC_LOCALPARTS


def _on_domain(host: str, domain: str) -> bool:
    host = (host or "").lower()
    return host == domain or host.endswith("." + domain)


def reasons(p: Prospect, suppressed: set[str], contacted: set[str]) -> list[tuple[str, str]]:
    """Every failing rule as (code, label), most fundamental first. An empty list means the prospect may be contacted."""
    out = []
    email = (p.email or "").lower()
    if email in suppressed or p.domain in suppressed or (email and email.split("@")[-1] in suppressed):
        out.append("suppressed")
    if p.domain in contacted:
        out.append("previously_contacted")
    if p.structure not in ("ltd", "plc", "llp"):
        out.append("not_corporate")
    if p.company_status not in (None, "active"):
        out.append("inactive")
    if p.dormant:
        out.append("dormant")
    if p.identity not in ("verified_number", "verified_name"):
        out.append("identity_unverified")
    if not email:
        out.append("no_generic_email")
    elif not is_generic(email):
        out.append("named_address")
    elif not (_on_domain(email.rsplit("@", 1)[-1], p.domain) and _on_domain(urlsplit(p.email_source_url or "").hostname, p.domain)):
        out.append("address_not_on_own_site")
    return [(c, REASONS[c][1]) for c in sorted(out, key=lambda c: REASONS[c][0])]
