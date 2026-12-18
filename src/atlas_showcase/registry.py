"""A small client for a Companies House-style company profile API.

Shows the integration pattern used in production: HTTP basic auth with an API key read from the environment (never
hard-coded), bounded retries with exponential backoff on 429 and 5xx, a 404 treated as "no such company" rather than an
error, and parsing into a typed record. The transport is injectable, so tests and the demo run against fictional data.
"""
import os
import time
from dataclasses import dataclass

import httpx

BASE_URL = "https://api.company-information.service.gov.uk"
CORPORATE_TYPES = {"ltd": "private limited company", "plc": "public limited company", "llp": "limited liability partnership"}


class RegistryError(RuntimeError):
    pass


@dataclass(frozen=True)
class Company:
    number: str
    name: str
    status: str
    type: str
    incorporated: str | None
    last_accounts_type: str | None

    @property
    def corporate(self) -> bool:
        return self.type in CORPORATE_TYPES

    @property
    def dormant(self) -> bool:
        """Known dormant: the latest accounts filed are dormant accounts. No accounts yet is NOT dormant."""
        return (self.last_accounts_type or "").lower() == "dormant"


class RegistryClient:
    def __init__(self, api_key: str | None = None, transport: httpx.BaseTransport | None = None, retries: int = 3,
                 sleep=time.sleep):
        key = api_key if api_key is not None else os.getenv("COMPANIES_HOUSE_API_KEY", "")
        self._http = httpx.Client(base_url=BASE_URL, auth=(key, ""), transport=transport, timeout=20,
                                  headers={"User-Agent": "atlas-showcase/0.1"})
        self._retries, self._sleep = retries, sleep

    def close(self):
        self._http.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _get(self, path: str) -> dict | None:
        for attempt in range(self._retries + 1):
            try:
                r = self._http.get(path)
            except httpx.TransportError as e:
                if attempt == self._retries:
                    raise RegistryError(f"registry unreachable: {type(e).__name__}") from e
            else:
                if r.status_code == 404:
                    return None
                if r.status_code < 400:
                    return r.json()
                if r.status_code not in (429, 500, 502, 503, 504) or attempt == self._retries:
                    raise RegistryError(f"registry error {r.status_code}")
            self._sleep(min(2 ** attempt, 30))
        return None

    def company(self, number: str) -> Company | None:
        p = self._get(f"/company/{number}")
        if p is None:
            return None
        return Company(number=p["company_number"], name=p["company_name"], status=p.get("company_status", "unknown"),
                       type=p.get("type", "unknown"), incorporated=p.get("date_of_creation"),
                       last_accounts_type=((p.get("accounts") or {}).get("last_accounts") or {}).get("type"))
