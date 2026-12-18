from atlas_showcase import demo


def test_demo_is_deterministic_and_respects_the_cap():
    a, b = demo.run(), demo.run()
    assert a == b
    assert a["reserved"] == demo.DEMO_CAP == 2
    outcomes = dict((d, o) for d, _, o in a["rows"])
    assert outcomes["northwind-roofing.example"].startswith("eligible: reserved")
    assert outcomes["kestrel-glazing.example"] == "eligible: daily capacity reached, kept for tomorrow"
    assert outcomes["holloway-solar.example"] == "rejected: Company files dormant accounts"
    assert outcomes["tidewater-fm.example"].startswith("rejected: Address not published")


def test_demo_data_is_fictional():
    import json
    for name in ("fictional_businesses.json", "fictional_registry.json"):
        d = json.loads((demo.DATA / name).read_text(encoding="utf-8"))
        assert d["_notice"].startswith("FICTIONAL DATA")
    text = (demo.DATA / "fictional_businesses.json").read_text(encoding="utf-8")
    import re
    assert all(dom.endswith(".example") for dom in re.findall(r"[a-z0-9.-]+\.[a-z]+(?=[\"/])", text) if "." in dom)
