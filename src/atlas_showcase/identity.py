"""Matching a website to a Companies House record, without guessing.

A website counts as a company's own site only if the site itself proves it: it prints the company number, or it prints
the exact registered name with its company suffix. Close names never count: "Smith Roofing Ltd" is not
"Smith & Sons Roofing Ltd".
"""
import re
from dataclasses import dataclass

# UK company numbers: 8 digits, or a 2-letter prefix (SC Scotland, NI Northern Ireland, OC LLPs...) plus 6 digits.
# The demo data uses the prefix ZZ, which Companies House does not issue, so no example can match a real company.
_NUMBER = r"(?:[A-Z]{2}|[0-9]{2})[0-9]{6}"
COMPANY_NO_RE = re.compile(
    rf"(?:company|registration|registered|reg\.)\s*(?:no\.?|number|num\.?|#)?\s*[:.\-]?\s*({_NUMBER}|[0-9]{{6,7}})\b", re.I)
SUFFIX_RE = re.compile(r"[\s.,]*\b(limited|ltd)\.?\s*$", re.I)


def normalise_number(raw: str) -> str:
    """'1234567' -> '01234567'; prefixes upper-cased. Companies House pads numeric numbers to 8 characters."""
    raw = raw.strip().upper()
    return raw.zfill(8) if raw.isdigit() else raw


def company_numbers(text: str) -> list[str]:
    """Company numbers printed next to a 'company/registration number' label (not any 8-digit number on the page)."""
    return sorted({normalise_number(m) for m in COMPANY_NO_RE.findall(text or "")})


def registered_name_pattern(registered: str) -> re.Pattern | None:
    """A registered name as a tolerant but exact pattern.

    Tolerant: any case, '&' == 'and', punctuation and brackets optional, 'Ltd' == 'Limited'.
    Exact: every word of the registered name must appear, in order, followed by the company suffix.
    """
    core = SUFFIX_RE.sub("", (registered or "").strip())
    tokens = re.findall(r"[A-Za-z0-9'’]+|&", core)
    if not tokens:
        return None
    parts = [r"(?:&|and)" if t.lower() in ("&", "and") else re.escape(t) for t in tokens]
    gap = r"[\s().,'’\-]*"
    return re.compile(r"(?<![A-Za-z0-9])" + gap.join(parts) + r"[\s().,\-]*(?:ltd|limited)\b", re.I)


def prints_registered_name(text: str, registered: str) -> bool:
    pattern = registered_name_pattern(registered)
    return bool(pattern and pattern.search(text or ""))


@dataclass(frozen=True)
class Match:
    status: str   # verified_number | verified_name | not_found
    company_number: str | None
    reason: str


def match_site_to_company(page_text: str, number: str, registered_name: str) -> Match:
    """Does this website prove it belongs to company `number`? The number is the stronger proof and is checked first."""
    printed = company_numbers(page_text)
    if normalise_number(number) in printed:
        return Match("verified_number", normalise_number(number), "the site prints the company number")
    if printed:
        return Match("not_found", None, f"the site prints a different company number ({', '.join(printed)})")
    if prints_registered_name(page_text, registered_name):
        return Match("verified_name", normalise_number(number), "the site prints the exact registered name")
    return Match("not_found", None, "neither the company number nor the exact registered name is printed")
