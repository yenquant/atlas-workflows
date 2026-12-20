"""Matching a website to a Companies House record, without guessing.

A website counts as a company's own site only if the site itself proves it: it prints that company's number, or it prints
the exact registered name with its company suffix. Anything less, or anything that points to more than one company, is not
proof. The rules prefer a missed match to a wrong one.
"""
import re
import unicodedata
from dataclasses import dataclass

# UK company numbers: 8 digits, or a 2-letter prefix (SC Scotland, NI Northern Ireland, OC LLPs...) plus 6 digits.
# The demo data uses the prefix ZZ, which Companies House does not issue, so no example can match a real company.
_NUMBER = r"[A-Z]{2}[0-9]{6}|[0-9]{6,8}"
_PLACE = r"(?:\s+in\s+(?:england(?:\s*(?:and|&)\s*wales)?|wales|scotland|northern\s+ireland|the\s+uk|(?:the\s+)?united\s+kingdom))?"
COMPANY_NO_RE = re.compile(
    rf"\b(?:company|registration|registered|reg\.?){_PLACE}[\s,:(\-]*(?:under\s+)?(?:company\s+|registration\s+|registered\s+)?"
    rf"(?:no\b\.?|number\b|num\b\.?|#)?[\s:.\-]*({_NUMBER})\b", re.I)
# Other registers also have "registration numbers"; those are not company numbers.
_OTHER_REGISTER = re.compile(r"(?:vat|charity|gas\s*safe|niceic|napit|ico|data\s+protection|fca|waste\s+carrier)\W+(?:\w+\W+){0,2}$", re.I)

SUFFIXES = [  # longest first, so "limited liability partnership" is never read as "limited"
    (("limited", "liability", "partnership"), "llp"), (("public", "limited", "company"), "plc"),
    (("limited",), "ltd"), (("ltd",), "ltd"), (("plc",), "plc"), (("llp",), "llp")]
_TOKEN = re.compile(r"[^\W_]+(?:['’][^\W_]+)*|&")
_GAP = re.compile(r"[\s().,\-–/]{1,4}")
_CONNECTORS = {"and", "of", "the", "for", "in"}
_LEAD_WORDS = {"copyright", "by", "to", "at", "from", "is", "are", "with", "welcome", "about", "contact", "company", "name", "as"}
_LEAD_PHRASES = {("name", "of"), ("part", "of"), ("style", "of"), ("division", "of"), ("behalf", "of")}


def normalise_number(raw: str | None) -> str | None:
    """'1234567' -> '01234567'; prefixes upper-cased; None if it cannot be a company number. Companies House pads numeric
    numbers to 8 characters."""
    raw = re.sub(r"\s+", "", raw or "").upper()
    raw = raw.zfill(8) if re.fullmatch(r"[0-9]+", raw) else raw
    return raw if re.fullmatch(r"(?=.*[0-9])[A-Z0-9]{8}", raw) and raw != "00000000" else None


def company_numbers(text: str) -> list[str]:
    """Company numbers printed next to a company/registration label (not any 8-digit number, nor a VAT or trade-body one)."""
    text = text or ""
    found = {normalise_number(m[1]) for m in COMPANY_NO_RE.finditer(text)
             if not _OTHER_REGISTER.search(text[max(0, m.start() - 40):m.start()])}
    return sorted(n for n in found if n)


@dataclass(frozen=True)
class _Word:
    key: str    # comparison form: case-folded, apostrophes removed, '&' as 'and'
    raw: str
    gap: str    # the text between the previous word and this one


def _words(text: str) -> list[_Word]:
    text, out, end = unicodedata.normalize("NFKC", text or ""), [], 0
    for m in _TOKEN.finditer(text):
        key = "and" if m[0] == "&" else re.sub(r"['’]", "", m[0]).casefold()
        out.append(_Word(key, m[0], text[end:m.start()]))
        end = m.end()
    return out


def _suffix_at(words: list[_Word], i: int) -> tuple[str, int] | None:
    for parts, kind in SUFFIXES:
        if tuple(w.key for w in words[i:i + len(parts)]) == parts:
            return kind, len(parts)
    return None


def _joined(words: list[_Word], i: int) -> bool:
    """Is word i part of the same phrase as word i-1? Words must really be separate ('SmithRoofing' is one word), and a full
    stop after a long word ends a sentence ('J. Smith' and 'Co. Ltd' are fine)."""
    prev, w = words[i - 1], words[i]
    if not w.gap:
        return True  # only '&' can touch its neighbours: 'Smith&Sons'
    return bool(_GAP.fullmatch(w.gap)) and not ("." in w.gap and len(prev.raw) > 4)


def split_registered(registered: str) -> tuple[list[str], str] | None:
    """'SMITH & SONS LTD' -> (['smith', 'and', 'sons'], 'ltd'). None without a recognised suffix."""
    words = _words(registered)
    for i in range(1, len(words)):
        s = _suffix_at(words, i)
        if s and i + s[1] == len(words):
            return [w.key for w in words[:i]], s[0]
    return None


def _part_of_longer_name(words: list[_Word], i: int) -> bool:
    """Does the name starting at word i continue an earlier one? 'John Smith Roofing Ltd' does not print 'Smith Roofing Ltd'."""
    if i == 0 or not _joined(words, i):
        return False
    prev, before = words[i - 1], words[i - 2].key if i > 1 else ""
    if re.fullmatch(r"(?:19|20)\d\d", prev.key) or prev.key in _LEAD_WORDS or (before, prev.key) in _LEAD_PHRASES:
        return False
    if prev.key in _CONNECTORS:
        return True
    return not (prev.raw.islower() and not words[i].raw.islower())  # 'contact Smith Ltd' is fine; 'john smith ltd' is not


def _printed_names(words: list[_Word]) -> list[tuple[int, str, int]]:
    """Every company-style name on the page: (index of its suffix, suffix kind, suffix length)."""
    out, i = [], 1
    while i < len(words):
        s = _suffix_at(words, i)
        ordinary = words[i].raw.islower() and words[i - 1].raw.islower()  # 'for a limited time'
        if s and _joined(words, i) and words[i - 1].key not in _CONNECTORS | {"a", "our", "is", "very"} and not ordinary:
            out.append((i, *s))
            i += s[1]
        else:
            i += 1
    return out


def _name_evidence(text: str, registered: str) -> tuple[bool, bool]:
    """(the exact registered name is printed, some other company-style name is printed)."""
    parsed = split_registered(registered)
    if not parsed:
        return False, False
    core, kind = parsed
    words, exact, other = _words(text), False, False
    n = len(core)
    # the suffix may be lower case on an all-lower-case page, so exact matches are looked for at every suffix
    named = {i for i, _, _ in _printed_names(words)}
    for i in range(1, len(words)):
        s = _suffix_at(words, i)
        if not s:
            continue
        start = i - n
        hit = (start >= 0 and s[0] == kind and [w.key for w in words[start:i]] == core
               and all(_joined(words, j) for j in range(start + 1, i + 1)) and not _part_of_longer_name(words, start))
        exact |= hit
        other |= not hit and i in named
    return exact, other


def prints_registered_name(text: str, registered: str) -> bool:
    """Tolerant of case, '&'/'and', apostrophes, brackets and 'Ltd'/'Limited'. Exact on everything else: the same words, in
    order, as separate words, with the same kind of suffix (Ltd, PLC or LLP), and not as the tail of a longer name."""
    return _name_evidence(text, registered)[0]


@dataclass(frozen=True)
class Match:
    status: str   # verified_number | verified_name | ambiguous | not_found
    company_number: str | None
    reason: str


def match_site_to_company(page_text: str, number: str, registered_name: str) -> Match:
    """Does this website prove it belongs to company `number`? The number is the stronger proof and is checked first."""
    number, printed = normalise_number(number), company_numbers(page_text)
    if not number:
        return Match("not_found", None, "no valid company number to check against")
    if number in printed:
        if len(printed) > 1:
            return Match("ambiguous", None, f"the site prints several company numbers ({', '.join(printed)})")
        return Match("verified_number", number, "the site prints the company number")
    if printed:
        return Match("not_found", None, f"the site prints a different company number ({', '.join(printed)})")
    exact, other = _name_evidence(page_text, registered_name)
    if exact and other:
        return Match("ambiguous", None, "the site prints the registered name and also another company's name")
    if exact:
        return Match("verified_name", number, "the site prints the exact registered name")
    return Match("not_found", None, "neither the company number nor the exact registered name is printed")
