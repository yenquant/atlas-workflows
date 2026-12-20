import pytest

from atlas_showcase.gates import Prospect, reasons


def ok(**kw):
    base = dict(domain="acme.example", email="info@acme.example", email_source_url="https://acme.example/contact", structure="ltd",
                company_number="ZZ000101", identity="verified_number", company_status="active")
    return Prospect(**{**base, **kw})


def codes(p, suppressed=(), contacted=(), companies=()):
    return [c for c, _ in reasons(p, suppressed, contacted, companies)]


def test_a_prospect_meeting_the_internal_policy_passes():
    assert codes(ok()) == []
    for structure in ("ltd", "plc", "llp"):
        assert codes(ok(structure=structure)) == []


def test_each_rule():
    assert codes(ok(structure="sole_trader")) == ["not_corporate"]
    assert codes(ok(identity="not_found")) == ["identity_unverified"]
    assert codes(ok(identity="ambiguous")) == ["identity_unverified"]
    assert codes(ok(company_number=None)) == ["identity_unverified"]
    assert codes(ok(company_status="dissolved")) == ["inactive"]
    assert codes(ok(dormant=True)) == ["dormant"]
    assert codes(ok(email=None)) == ["no_generic_email"]
    assert codes(ok(email="jane.doe@acme.example")) == ["named_address"]
    assert codes(ok(email="info@other.example")) == ["address_not_on_own_site"]
    assert codes(ok(email_source_url="https://directory.example/acme")) == ["address_not_on_own_site"]


@pytest.mark.parametrize("status", [None, "", " ", "unknown", "actve", "active - proposal to strike off", "open", "registered"])
def test_missing_or_unknown_company_status_fails_closed(status):
    assert codes(ok(company_status=status)) == ["status_unverified"]


@pytest.mark.parametrize("entry", ["info@acme.example", "INFO@Acme.Example", " info@acme.example. ", "acme.example", "ACME.example",
                                   "www.acme.example", "acme.example.", "https://www.acme.example/"])
@pytest.mark.parametrize("prospect", [
    {}, {"domain": "WWW.Acme.Example."}, {"email": "Info@ACME.example"}, {"email_source_url": "https://WWW.ACME.example/contact"}])
def test_suppression_matches_every_spelling(entry, prospect):
    assert codes(ok(**prospect), suppressed={entry}) == ["suppressed"]


def test_a_suppressed_domain_covers_subdomain_addresses_but_not_lookalikes():
    assert "suppressed" in codes(ok(email="info@mail.acme.example"), suppressed={"acme.example"})
    assert codes(ok(), suppressed={"notacme.example", "acme.example.org"}) == []


@pytest.mark.parametrize("entry", ["acme.example", "WWW.acme.example", "acme.example."])
def test_contact_history_matches_every_spelling(entry):
    assert codes(ok(), contacted={entry}) == ["previously_contacted"]


def test_contact_history_is_also_checked_for_the_organisation():
    second = ok(domain="second-site.example", email="info@second-site.example", email_source_url="https://second-site.example/")
    assert codes(second, contacted={"acme.example"}) == []  # the domain alone cannot show it is the same company
    assert codes(second, contacted={"acme.example"}, companies={"zz000101"}) == ["previously_contacted"]


def test_unreadable_blocks_stop_everything():
    for kw in ({"suppressed": {"info@@acme.example"}}, {"suppressed": {"acme"}}, {"contacted": {"??"}}, {"companies": {"not a number"}}):
        with pytest.raises(ValueError):
            codes(ok(), **kw)


@pytest.mark.parametrize("email", ["info@@acme.example", "info@.acme.example", "info@", "in fo@acme.example", "info@acme.example\n.x"])
def test_invalid_email_is_rejected(email):
    assert codes(ok(email=email)) == ["invalid_email"]


@pytest.mark.parametrize("url", [None, "", "acme.example/contact", "ftp://acme.example/contact", "javascript:acme.example",
                                 "https://user:pw@acme.example/", "https://other.example\\@acme.example/"])
def test_evidence_must_be_a_valid_http_url(url):
    assert codes(ok(email_source_url=url)) == ["invalid_evidence_url"]


def test_invalid_domain_is_rejected():
    assert "invalid_domain" in codes(ok(domain=""))


def test_all_failures_are_kept_most_fundamental_first():
    got = codes(ok(structure=None, identity="not_found", email="bob@acme.example"), suppressed={"acme.example"})
    assert got == ["suppressed", "not_corporate", "identity_unverified", "named_address"]


def test_subdomain_addresses_count_as_own_site():
    assert codes(ok(email="info@mail.acme.example", email_source_url="https://www.acme.example/contact")) == []
