import httpx
import pytest

from atlas_showcase.registry import RegistryClient, RegistryError

PROFILE = {"company_number": "ZZ000101", "company_name": "NORTHWIND ROOFING LTD", "company_status": "active", "type": "ltd",
           "date_of_creation": "2009-03-12", "accounts": {"last_accounts": {"type": "dormant"}}}


def test_retries_transient_errors_with_backoff_then_parses():
    calls, sleeps = [], []

    def handler(req):
        calls.append(req)
        return httpx.Response(503) if len(calls) < 3 else httpx.Response(200, json=PROFILE)
    with RegistryClient(api_key="k", transport=httpx.MockTransport(handler), sleep=sleeps.append) as reg:
        c = reg.company("ZZ000101")
    assert c.name == "NORTHWIND ROOFING LTD" and c.corporate and c.dormant
    assert sleeps == [1, 2] and calls[0].headers["authorization"].startswith("Basic ")


def test_unknown_company_is_none_and_client_errors_are_not_retried():
    with RegistryClient(api_key="k", transport=httpx.MockTransport(lambda r: httpx.Response(404))) as reg:
        assert reg.company("ZZ999999") is None
    calls = []
    with RegistryClient(api_key="k", transport=httpx.MockTransport(lambda r: calls.append(r) or httpx.Response(401))) as reg:
        with pytest.raises(RegistryError):
            reg.company("ZZ000101")
    assert len(calls) == 1


def test_no_accounts_yet_is_not_dormant():
    p = {**PROFILE, "accounts": {}}
    with RegistryClient(api_key="k", transport=httpx.MockTransport(lambda r: httpx.Response(200, json=p))) as reg:
        assert not reg.company("ZZ000101").dormant


def test_gives_up_after_bounded_retries():
    with RegistryClient(api_key="k", transport=httpx.MockTransport(lambda r: httpx.Response(429)), retries=2,
                        sleep=lambda s: None) as reg:
        with pytest.raises(RegistryError):
            reg.company("ZZ000101")


def lookup(profile, number="ZZ000101"):
    with RegistryClient(api_key="k", transport=httpx.MockTransport(lambda r: httpx.Response(200, json=profile))) as reg:
        return reg.company(number)


def test_only_an_explicit_active_status_is_active():
    assert lookup(PROFILE).active
    for status in (None, "", "dissolved", "something-new"):
        assert not lookup({**PROFILE, "company_status": status}).active
    missing = lookup({k: v for k, v in PROFILE.items() if k not in ("company_status", "type")})
    assert missing.status == "unknown" and not missing.active and not missing.corporate


def test_a_different_or_incomplete_record_is_an_error():
    for bad in ({**PROFILE, "company_number": "ZZ000999"}, {**PROFILE, "company_name": None}, {}):
        with pytest.raises(RegistryError):
            lookup(bad)


@pytest.mark.parametrize("number", ["", "abc", "../search", "ZZ000101/filing-history", "123456789"])
def test_only_company_numbers_reach_the_request_path(number):
    with pytest.raises(ValueError):
        lookup(PROFILE, number)
