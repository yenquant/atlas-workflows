"""Fair, restart-safe scheduling of research work across categories and data sources.

The production system once chose both the category and the source from a single cursor, so some category/source pairs
were never scheduled. The fix, shown here, schedules each dimension independently:

- category: the one furthest below its target share of work;
- source: among the healthy sources compatible with that category, the least used relative to its weight;
- health: a failing source backs off exponentially, its capacity goes to the others meanwhile, and it is retried
  after the back-off, so an outage can never permanently exclude a category.

Work is measured in results, so a productive query counts for more. A query that returns nothing is charged the average
of the productive ones: if it were free, a category with no results would stay "furthest behind" and take every query.

All state is a plain dict, so it can be persisted after every step and survives restarts.
"""
from datetime import datetime, timedelta

BACKOFF_BASE, BACKOFF_MAX = timedelta(minutes=15), timedelta(hours=24)
MAX_DOUBLINGS = 10  # 15 min x 2^10 is far beyond BACKOFF_MAX; without a bound a long outage overflows timedelta


def new_state() -> dict:
    return {"results": {}, "charged": {}, "queries": {}, "health": {}, "productive": {"queries": 0, "results": 0}}


def healthy(state: dict, source: str, at: datetime) -> bool:
    until = (state["health"].get(source) or {}).get("until")
    return not until or at >= datetime.fromisoformat(until)


def backoff(fails: int) -> timedelta:
    return min(BACKOFF_BASE * 2 ** min(max(fails, 1) - 1, MAX_DOUBLINGS), BACKOFF_MAX)


def record(state: dict, source: str, ok: bool, at: datetime):
    h = state["health"].setdefault(source, {"fails": 0, "until": None})
    if ok:
        h.update(fails=0, until=None)
    else:
        h["fails"] += 1
        h["until"] = (at + backoff(h["fails"])).isoformat()


def pick(state: dict, targets: dict[str, float], compatible: dict[str, list[str]], weights: dict[str, float],
         at: datetime) -> tuple[str, str] | None:
    """Next (category, source), or None if every compatible source is backing off."""
    total = sum(state["charged"].values()) + 1
    for category in sorted(targets, key=lambda c: (-(targets[c] * total - state["charged"].get(c, 0)), c)):
        sources = [s for s in compatible.get(category, []) if healthy(state, s, at) and weights.get(s, 0) > 0]
        if sources:
            used = state["queries"].get(category, {})
            return category, min(sources, key=lambda s: (used.get(s, 0) / weights[s], s))
    return None


def note_query(state: dict, category: str, source: str, results: int):
    """Record a finished query. `results` is what it really returned; what it is charged may differ (see above)."""
    if results < 0:
        raise ValueError("results cannot be negative")
    q = state["queries"].setdefault(category, {})
    q[source] = q.get(source, 0) + 1
    state["results"][category] = state["results"].get(category, 0) + results
    p = state["productive"]
    if results:
        p["queries"] += 1
        p["results"] += results
    charge = results or (p["results"] / p["queries"] if p["queries"] else 1)
    state["charged"][category] = state["charged"].get(category, 0) + charge
