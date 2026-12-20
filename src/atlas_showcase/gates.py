"""Eligibility gates for business-to-business first contact, returning structured reasons.

These gates are ATLAS's own conservative INTERNAL POLICY, not a statement of what the law requires. Several are stricter
than UK rules in general (for example: no named-person addresses, no dormant companies, one contact per organisation,
ever). Passing them does not establish that a message is lawful. Nothing here is legal advice.

They run before any commercial consideration, every failure is kept (not only the first), and they fail closed: a missing,
unknown or unreadable value is a reason to stop. The production system's commercial scoring is deliberately not included.
"""
from dataclasses import dataclass

from .identity import normalise_number
from .normalise import canonical_set, normalise_domain, normalise_email, url_host, within

GENERIC_LOCALPARTS = {"info", "hello", "enquiries", "enquiry", "contact", "office", "sales", "admin", "bookings", "quotes"}
KNOWN_INACTIVE = {"dissolved", "liquidation", "receivership", "administration", "voluntary-arrangement",
                  "converted-closed", "insolvency-proceedings", "closed", "removed"}

# code -> (rank: lower is more fundamental, label)
REASONS = {
    "suppressed": (0, "On the suppression list"),
    "previously_contacted": (1, "Previously contacted"),
    "invalid_domain": (2, "Website domain missing or invalid"),
    "not_corporate": (3, "Not a limited company, PLC or LLP"),
    "inactive": (4, "Company not active"),
    "status_unverified": (5, "Company status missing or unknown"),
    "dormant": (6, "Company files dormant accounts"),
    "identity_unverified": (7, "Website does not prove which company it is"),
    "no_generic_email": (8, "No generic business address"),
    "invalid_email": (9, "Email address is not valid"),
    "named_address": (10, "Only a named-person address"),
    "invalid_evidence_url": (11, "No valid web page recorded as the source of the address"),
    "address_not_on_own_site": (12, "Address not published on the organisation's own website"),
}


@dataclass
class Prospect:
    domain: str
    email: str | None
    email_source_url: str | None
    structure: str | None              # ltd | plc | llp | sole_trader | partnership | None
    company_number: str | None = None
    identity: str = "not_found"        # verified_number | verified_name | ambiguous | not_found
    company_status: str | None = None  # only an explicit "active" passes
    dormant: bool = False


def is_generic(email: str) -> bool:
    return email.split("@", 1)[0] in GENERIC_LOCALPARTS


def reasons(p: Prospect, suppressed=(), contacted_domains=(), contacted_companies=()) -> list[tuple[str, str]]:
    """Every failing gate as (code, label), most fundamental first. An empty list means the internal policy allows contact.

    suppressed: email addresses and/or domains (a domain also covers its subdomains). Contact history is checked at two
    levels: the website domain, and the organisation (company number), which may own several domains."""
    blocked_emails = canonical_set((v for v in suppressed if "@" in v), normalise_email)
    blocked_domains = canonical_set((v for v in suppressed if "@" not in v), normalise_domain)
    seen_domains = canonical_set(contacted_domains, normalise_domain)
    seen_companies = canonical_set(contacted_companies, normalise_number)

    domain, email = normalise_domain(p.domain), normalise_email(p.email)
    email_host = email.split("@")[1] if email else None
    number = normalise_number(p.company_number)
    out = []
    if email in blocked_emails or any(within(h, b) for h in (domain, email_host) for b in blocked_domains):
        out.append("suppressed")
    if any(within(h, d) for h in (domain, email_host) for d in seen_domains) or number in seen_companies:
        out.append("previously_contacted")
    if not domain:
        out.append("invalid_domain")
    if p.structure not in ("ltd", "plc", "llp"):
        out.append("not_corporate")
    status = (p.company_status or "").strip().lower()
    if status != "active":
        out.append("inactive" if status in KNOWN_INACTIVE else "status_unverified")
    if p.dormant:
        out.append("dormant")
    if p.identity not in ("verified_number", "verified_name") or not number:
        out.append("identity_unverified")
    if not (p.email or "").strip():
        out.append("no_generic_email")
    elif not email:
        out.append("invalid_email")
    else:
        if not is_generic(email):
            out.append("named_address")
        source = url_host(p.email_source_url)
        if not source:
            out.append("invalid_evidence_url")
        if not within(email_host, domain) or (source and not within(source, domain)):
            out.append("address_not_on_own_site")
    return [(c, REASONS[c][1]) for c in sorted(out, key=lambda c: REASONS[c][0])]
