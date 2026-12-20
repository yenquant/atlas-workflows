import pytest

from atlas_showcase.normalise import canonical_set, normalise_domain, normalise_email, url_host, within


@pytest.mark.parametrize("raw", ["acme.example", "ACME.Example", "www.acme.example", "acme.example.", " WWW.acme.example. ",
                                 "https://www.Acme.example/contact?x=1", "http://acme.example:80"])
def test_every_spelling_of_a_domain_has_one_form(raw):
    assert normalise_domain(raw) == "acme.example"


def test_internationalised_domains_match_their_punycode_form():
    assert normalise_domain("Bücher.example") == normalise_domain("xn--bcher-kva.example") == "xn--bcher-kva.example"


@pytest.mark.parametrize("raw", [None, "", "acme", "acme..example", ".acme.example", "-acme.example", "ac me.example", "10.0.0.1",
                                 "www.example", "ftp://acme.example", "https://user:pw@acme.example", "a" * 64 + ".example"])
def test_invalid_domains(raw):
    assert normalise_domain(raw) is None


def test_email_normalisation():
    assert normalise_email(" INFO@Acme.Example. ") == "info@acme.example"
    assert normalise_email("info@www.acme.example") == "info@www.acme.example"  # a mail host is not a website: 'www.' is kept


@pytest.mark.parametrize("raw", [None, "", "info", "info@", "@acme.example", "info@@acme.example", "info@acme", "info@.acme.example",
                                 "info@acme..example", "in fo@acme.example", ".info@acme.example", "in..fo@acme.example",
                                 "info@acme.example, x@acme.example", "info@acme.example\nbcc:x@y.example", "info@10.0.0.1",
                                 "a" * 65 + "@acme.example"])
def test_invalid_emails(raw):
    assert normalise_email(raw) is None


@pytest.mark.parametrize("raw", [None, "", "acme.example/contact", "ftp://acme.example/", "javascript:alert(1)", "https://", "//acme.example",
                                 "https://user@acme.example/", "https://acme.example:bad/", "https://acme.example /", "https://[::1",
                                 "https://other.example\\@acme.example/", "https://localhost/"])
def test_invalid_evidence_urls(raw):
    assert url_host(raw) is None


def test_within_respects_label_boundaries():
    assert within("mail.acme.example", "acme.example") and within("acme.example", "acme.example")
    assert not within("notacme.example", "acme.example") and not within(None, "acme.example") and not within("a.example", None)


def test_an_unreadable_block_is_an_error_not_a_silent_gap():
    with pytest.raises(ValueError):
        canonical_set(["info@acme.example", "info@@broken"], normalise_email)
