import json
from datetime import datetime, timedelta

from atlas_showcase import scheduler as S

TARGETS = {"construction": 0.4, "cleaning": 0.3, "solar": 0.2, "events": 0.1}
COMPATIBLE = {"construction": ["registry", "map"], "cleaning": ["registry", "map"], "solar": ["registry"], "events": ["map"]}
WEIGHTS = {"registry": 1, "map": 1}
T0 = datetime(2027, 1, 4, 6)


def simulate(n, down=None, state=None):
    state = state or S.new_state()
    for i in range(n):
        at = T0 + timedelta(minutes=10 * i)
        for src, (a, b) in (down or {}).items():
            S.record(state, src, not (a <= i <= b), at) if i in (a, b + 1) else None
        job = S.pick(state, TARGETS, COMPATIBLE, WEIGHTS, at)
        if job:
            S.note_query(state, *job, results=3)
    return state


def test_every_compatible_pair_is_used_and_shares_follow_targets():
    st = simulate(400)
    for cat, sources in COMPATIBLE.items():
        assert all(st["queries"][cat].get(s) for s in sources), cat
    total = sum(st["done"].values())
    for cat, share in TARGETS.items():
        assert abs(st["done"][cat] / total - share) < 0.02


def test_outage_never_excludes_a_category_and_source_recovers():
    st = simulate(400, down={"map": (0, 150)})
    assert st["done"]["events"] > 0           # 'events' only has the map source: served once it recovers
    assert st["queries"]["cleaning"]["map"] > 0


def test_backoff_doubles_and_is_capped():
    st = S.new_state()
    for _ in range(3):
        S.record(st, "map", False, T0)
    assert st["health"]["map"]["until"] == (T0 + timedelta(minutes=60)).isoformat()
    for _ in range(20):
        S.record(st, "map", False, T0)
    assert datetime.fromisoformat(st["health"]["map"]["until"]) - T0 == S.BACKOFF_MAX
    S.record(st, "map", True, T0)
    assert S.healthy(st, "map", T0)


def test_state_survives_a_restart_as_json():
    first = simulate(50)
    resumed = simulate(50, state=json.loads(json.dumps(first)))
    straight = simulate(100)
    assert resumed == straight
