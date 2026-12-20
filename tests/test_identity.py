import pytest

from atlas_showcase import identity
from atlas_showcase.identity import match_site_to_company as match


def test_company_numbers_only_next_to_a_label():
    text = "Call 01132 496000. Registered in England, company no. ZZ000101. VAT 123456789."
    assert identity.company_numbers(text) == ["ZZ000101"]
    assert identity.company_numbers("Registration number: 1234567") == ["01234567"]  # numeric numbers padded to 8


@pytest.mark.parametrize("text,found", [
    ("Registered in England and Wales No. 09999999", ["09999999"]),
    ("Registered in England & Wales (company number: 09999999)", ["09999999"]),
    ("Company Registration No: zz000101", ["ZZ000101"]),
    ("VAT registration number 123456789", []), ("VAT registration no. 12345678", []), ("Gas Safe registered 123456", []),
    ("Charity registration number 1234567", []), ("Order 12345678", [])])
def test_company_number_labels(text, found):
    assert identity.company_numbers(text) == found


@pytest.mark.parametrize("raw,out", [("1234567", "01234567"), ("zz 000101", "ZZ000101"), ("", None), (None, None), ("ABCDEFGH", None),
                                     ("123456789", None), ("0", None), ("²²²²²²²²", None)])
def test_normalise_number(raw, out):
    assert identity.normalise_number(raw) == out


@pytest.mark.parametrize("printed,registered,ok", [
    ("Smith and Sons Roofing Limited", "SMITH & SONS ROOFING LTD", True),
    ("smith & sons roofing ltd", "SMITH AND SONS ROOFING LIMITED", True),
    ("Smith&Sons Roofing Ltd.", "SMITH & SONS ROOFING LTD", True),
    ("Acme Roofing Yorkshire Ltd", "ACME ROOFING (YORKSHIRE) LIMITED", True),
    ("North-East Scaffolding Limited", "NORTH-EAST SCAFFOLDING LIMITED", True),
    ("Bob’s Plumbing Ltd", "BOBS PLUMBING LIMITED", True),
    ("© 2026 Smith Roofing Ltd. All rights reserved", "SMITH ROOFING LIMITED", True),
    ("Welcome. Smith Roofing Ltd is based in Leeds", "SMITH ROOFING LIMITED", True),
    # suffixes: each kind matches all its spellings, and only its own kind
    ("Acme PLC", "ACME PUBLIC LIMITED COMPANY", True), ("Acme Public Limited Company", "ACME PLC", True),
    ("Acme Works LLP", "ACME WORKS LIMITED LIABILITY PARTNERSHIP", True),
    ("Acme Works Limited Liability Partnership", "ACME WORKS LLP", True),
    ("Acme Ltd", "ACME PLC", False), ("Acme PLC", "ACME LTD", False), ("Acme LLP", "ACME LTD", False),
    ("Acme Limited Liability Partnership", "ACME LIMITED", False),
    # merged or partial words
    ("SmithRoofing Ltd", "SMITH ROOFING LTD", False), ("Smith RoofingLtd", "SMITH ROOFING LTD", False),
    ("Smith Roofing Ltd", "SMITHROOFING LTD", False), ("Blacksmith & Sons Roofing Ltd", "SMITH & SONS ROOFING LTD", False),
    # near misses and longer names
    ("Smith Roofing Ltd", "SMITH & SONS ROOFING LTD", False), ("Smith & Sons Roofing Services Ltd", "SMITH & SONS ROOFING LTD", False),
    ("John Smith Roofing Ltd", "SMITH ROOFING LTD", False), ("A & Smith Roofing Ltd", "SMITH ROOFING LTD", False),
    ("Smith & Sons Roofing", "SMITH & SONS ROOFING LTD", False), ("Smith. Roofing is limited", "SMITH ROOFING LTD", False),
    ("Smith Roofing Ltd", "SMITH ROOFING", False), ("", "SMITH ROOFING LTD", False)])
def test_registered_name_matching_is_tolerant_but_exact(printed, registered, ok):
    assert identity.prints_registered_name(printed, registered) is ok


def test_number_is_the_stronger_proof_and_a_different_number_disqualifies():
    m = match("Northwind Roofing Ltd, company no. ZZ000101", "ZZ000101", "NORTHWIND ROOFING LTD")
    assert (m.status, m.company_number) == ("verified_number", "ZZ000101")
    for text in ("Northwind Roofing Ltd, company no. ZZ000999", "Northwind Roofing Ltd, registered in England and Wales No. 09999999"):
        m = match(text, "ZZ000101", "NORTHWIND ROOFING LTD")
        assert m.status == "not_found" and m.company_number is None and "different company number" in m.reason
    assert match("Northwind Roofing Ltd", "ZZ000101", "NORTHWIND ROOFING LTD").status == "verified_name"
    assert match("Northwind Roofing", "ZZ000101", "NORTHWIND ROOFING LTD").status == "not_found"


@pytest.mark.parametrize("text", [
    "Northwind Roofing Ltd, company no. ZZ000101. Group: company no. ZZ000999",     # two company numbers
    "Northwind Roofing Ltd is a subsidiary of Harbour Holdings PLC",                # a second company's name, no number
    "Northwind Roofing Ltd. Website by Pixel Works Ltd"])
def test_sites_naming_more_than_one_company_are_ambiguous(text):
    m = match(text, "ZZ000101", "NORTHWIND ROOFING LTD")
    assert m.status == "ambiguous" and m.company_number is None


def test_ordinary_use_of_limited_is_not_a_second_company():
    text = "Northwind Roofing Ltd. Offer for a limited time. Our stock is limited. Northwind Roofing Limited, Leeds."
    assert match(text, "ZZ000101", "NORTHWIND ROOFING LTD").status == "verified_name"


def test_no_valid_number_means_no_match():
    assert match("Northwind Roofing Ltd", "", "NORTHWIND ROOFING LTD").status == "not_found"
