from atlas_showcase.gates import Prospect, reasons


def ok(**kw):
    base = dict(domain="acme.example", email="info@acme.example", email_source_url="https://acme.example/contact",
                structure="ltd", identity="verified_number", company_status="active")
    return Prospect(**{**base, **kw})


def codes(p, suppressed=(), contacted=()):
    return [c for c, _ in reasons(p, set(suppressed), set(contacted))]


def test_a_compliant_prospect_passes():
    assert codes(ok()) == []


def test_each_rule():
    assert codes(ok(structure="sole_trader")) == ["not_corporate"]
    assert codes(ok(identity="not_found")) == ["identity_unverified"]
    assert codes(ok(company_status="dissolved")) == ["inactive"]
    assert codes(ok(dormant=True)) == ["dormant"]
    assert codes(ok(email=None)) == ["no_generic_email"]
    assert codes(ok(email="jane.doe@acme.example")) == ["named_address"]
    assert codes(ok(email="info@other.example")) == ["address_not_on_own_site"]
    assert codes(ok(email_source_url="https://directory.example/acme")) == ["address_not_on_own_site"]
    assert codes(ok(), suppressed={"info@acme.example"}) == ["suppressed"]
    assert codes(ok(), suppressed={"acme.example"}) == ["suppressed"]
    assert codes(ok(), contacted={"acme.example"}) == ["previously_contacted"]


def test_all_failures_are_kept_most_fundamental_first():
    got = codes(ok(structure=None, identity="not_found", email="bob@acme.example"), suppressed={"acme.example"})
    assert got == ["suppressed", "not_corporate", "identity_unverified", "named_address"]


def test_subdomain_addresses_count_as_own_site():
    assert codes(ok(email="info@mail.acme.example", email_source_url="https://www.acme.example/contact")) == []
