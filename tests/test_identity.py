import pytest

from atlas_showcase import identity


def test_company_numbers_only_next_to_a_label():
    text = "Call 01132 496000. Registered in England, company no. ZZ000101. VAT 123456789."
    assert identity.company_numbers(text) == ["ZZ000101"]
    assert identity.company_numbers("Registration number: 1234567") == ["01234567"]  # numeric numbers padded to 8


@pytest.mark.parametrize("printed,registered,ok", [
    ("Smith and Sons Roofing Limited", "SMITH & SONS ROOFING LTD", True),
    ("smith & sons roofing ltd", "SMITH AND SONS ROOFING LIMITED", True),
    ("Acme Roofing Yorkshire Ltd", "ACME ROOFING (YORKSHIRE) LIMITED", True),
    ("North-East Scaffolding Limited", "NORTH-EAST SCAFFOLDING LIMITED", True),
    ("Smith Roofing Ltd", "SMITH & SONS ROOFING LTD", False),                # a word missing
    ("Smith & Sons Roofing Services Ltd", "SMITH & SONS ROOFING LTD", False),  # an extra word
    ("Smith & Sons Roofing", "SMITH & SONS ROOFING LTD", False),             # no company suffix
    ("Blacksmith & Sons Roofing Ltd", "SMITH & SONS ROOFING LTD", False),    # inside another word
])
def test_registered_name_matching_is_tolerant_but_exact(printed, registered, ok):
    assert identity.prints_registered_name(printed, registered) is ok


def test_number_is_the_stronger_proof_and_a_different_number_disqualifies():
    m = identity.match_site_to_company("Northwind Roofing Ltd, company no. ZZ000101", "ZZ000101", "NORTHWIND ROOFING LTD")
    assert m.status == "verified_number"
    m = identity.match_site_to_company("Northwind Roofing Ltd, company no. ZZ000999", "ZZ000101", "NORTHWIND ROOFING LTD")
    assert m.status == "not_found" and "different company number" in m.reason
    assert identity.match_site_to_company("Northwind Roofing Ltd", "ZZ000101", "NORTHWIND ROOFING LTD").status == "verified_name"
    assert identity.match_site_to_company("Northwind Roofing", "ZZ000101", "NORTHWIND ROOFING LTD").status == "not_found"
