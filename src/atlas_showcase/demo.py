"""Reproducible end-to-end demo on FICTIONAL data: registry lookup -> website identity proof -> internal policy gates ->
daily capacity ledger. No network access, no email is sent.

    python -m atlas_showcase.demo
"""
import json
from collections import Counter
from pathlib import Path

import httpx

from . import gates, identity, ledger
from .registry import RegistryClient

DATA = Path(__file__).resolve().parents[2] / "data"
DEMO_CAP = 2  # a smaller cap than production's, so the demo shows the ledger refusing once the day is full


def _load(name: str) -> dict:
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def fictional_registry_transport(companies: list[dict]) -> httpx.MockTransport:
    """Serves the fictional registry with the same response shapes as the real API: JSON profiles, 404 if unknown."""
    by_number = {c["company_number"]: c for c in companies}

    def handler(request: httpx.Request) -> httpx.Response:
        number = request.url.path.rsplit("/", 1)[-1]
        return httpx.Response(200, json=by_number[number]) if number in by_number else httpx.Response(404)
    return httpx.MockTransport(handler)


def run(day: str = "2027-01-04") -> dict:
    registry = _load("fictional_registry.json")["companies"]
    data = _load("fictional_businesses.json")
    suppressed, contacted = set(data["suppressed"]), set(data["previously_contacted"])
    db = ledger.connect()
    rows, summary = [], Counter()
    with RegistryClient(api_key="fictional", transport=fictional_registry_transport(registry), sleep=lambda s: None) as reg:
        for b in data["businesses"]:
            company = reg.company(b["registry_number"]) if b["registry_number"] else None
            match = identity.match_site_to_company(b["page_text"], company.number, company.name) if company else None
            email, source = next(iter(b["emails"].items()), (None, None))
            p = gates.Prospect(domain=b["domain"], email=email, email_source_url=source,
                               structure=company.type if company else b["structure"], company_number=company.number if company else None,
                               identity=match.status if match else "not_found",
                               company_status=company.status if company else None, dormant=bool(company and company.dormant))
            failed = gates.reasons(p, suppressed, contacted)
            if failed:
                outcome = f"rejected: {failed[0][1]}" + (f" (+{len(failed) - 1} more)" if len(failed) > 1 else "")
                summary[failed[0][1]] += 1
            else:
                r = ledger.reserve(db, day, b["domain"], company.number, cap=DEMO_CAP)
                outcome = f"eligible: reserved slot {r.slot}" if r.slot else {
                    "day_full": "eligible: daily capacity reached, kept for tomorrow"}.get(r.refused, f"not reserved: {r.refused}")
                summary["eligible"] += 1
            rows.append((b["domain"], match.status if match else "-", outcome))
    return {"rows": rows, "summary": dict(summary), "reserved": ledger.used(db, day)}


def main():
    result = run()
    print("ATLAS showcase demo: FICTIONAL data only, nothing is sent\n")
    width = max(len(r[0]) for r in result["rows"])
    print(f"{'website'.ljust(width)}  {'identity'.ljust(15)}  outcome")
    for domain, ident, outcome in result["rows"]:
        print(f"{domain.ljust(width)}  {ident.ljust(15)}  {outcome}")
    print("\nPrimary outcomes:", ", ".join(f"{k}: {v}" for k, v in sorted(result["summary"].items())))
    print(f"Slots reserved today: {result['reserved']} of {DEMO_CAP} (demo cap)")


if __name__ == "__main__":
    main()
