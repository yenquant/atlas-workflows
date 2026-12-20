import json
from collections import Counter
from datetime import datetime, timedelta

import pytest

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
    total = sum(st["results"].values())
    for cat, share in TARGETS.items():
        assert abs(st["results"][cat] / total - share) < 0.02


def test_outage_never_excludes_a_category_and_source_recovers():
    st = simulate(400, down={"map": (0, 150)})
    assert st["results"]["events"] > 0           # 'events' only has the map source: served once it recovers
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


def test_a_prolonged_outage_never_overflows_the_backoff():
    st = S.new_state()
    for _ in range(5_000):  # more than 13 years of daily retries
        S.record(st, "map", False, T0)
        assert timedelta(0) < datetime.fromisoformat(st["health"]["map"]["until"]) - T0 <= S.BACKOFF_MAX
    assert S.backoff(10 ** 9) == S.BACKOFF_MAX
    assert S.healthy(st, "map", T0 + S.BACKOFF_MAX)  # still retried, never excluded


@pytest.mark.parametrize("zero", [{c} for c in TARGETS] + [{"construction", "cleaning"}, set(TARGETS)])
def test_categories_without_results_keep_their_share_of_queries_and_no_more(zero):
    st, count, n = S.new_state(), Counter(), 400
    for _ in range(n):
        cat, src = S.pick(st, TARGETS, COMPATIBLE, WEIGHTS, T0)
        S.note_query(st, cat, src, 0 if cat in zero else 3)
        count[cat] += 1
    for cat, share in TARGETS.items():
        assert abs(count[cat] / n - share) < 0.03, (cat, count)
    assert all(st["results"][c] == 0 for c in zero)  # the charge is for scheduling only: reported results stay true


def test_uneven_yields_stay_fair_on_results():
    st = S.new_state()
    for _ in range(600):
        cat, src = S.pick(st, TARGETS, COMPATIBLE, WEIGHTS, T0)
        S.note_query(st, cat, src, {"construction": 1, "cleaning": 5, "solar": 2, "events": 3}[cat])
    total = sum(st["results"].values())
    assert all(abs(st["results"][c] / total - share) < 0.03 for c, share in TARGETS.items())
