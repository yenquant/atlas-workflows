"""Fair, restart-safe scheduling of research work across categories and data sources.

The production system once chose both the category and the source from a single cursor, so some category/source pairs
were never scheduled. The fix, shown here, schedules each dimension independently:

- category: the one furthest below its target share of work actually done (not of queries issued);
- source: among the healthy sources compatible with that category, the least used relative to its weight;
- health: a failing source backs off exponentially, its capacity goes to the others meanwhile, and it is retried
  after the back-off, so an outage can never permanently exclude a category.

All state is a plain dict, so it can be persisted after every step and survives restarts.
"""
from datetime import datetime, timedelta

BACKOFF_BASE, BACKOFF_MAX = timedelta(minutes=15), timedelta(hours=24)


def new_state() -> dict:
    return {"done": {}, "queries": {}, "health": {}}


def healthy(state: dict, source: str, at: datetime) -> bool:
    until = (state["health"].get(source) or {}).get("until")
    return not until or at >= datetime.fromisoformat(until)


def record(state: dict, source: str, ok: bool, at: datetime):
    h = state["health"].setdefault(source, {"fails": 0, "until": None})
    if ok:
        h.update(fails=0, until=None)
    else:
        h["fails"] += 1
        h["until"] = (at + min(BACKOFF_BASE * 2 ** (h["fails"] - 1), BACKOFF_MAX)).isoformat()


def pick(state: dict, targets: dict[str, float], compatible: dict[str, list[str]], weights: dict[str, float],
         at: datetime) -> tuple[str, str] | None:
    """Next (category, source), or None if every compatible source is backing off."""
    total = sum(state["done"].values()) + 1
    for category in sorted(targets, key=lambda c: (-(targets[c] * total - state["done"].get(c, 0)), c)):
        sources = [s for s in compatible.get(category, []) if healthy(state, s, at) and weights.get(s, 0) > 0]
        if sources:
            used = state["queries"].get(category, {})
            return category, min(sources, key=lambda s: (used.get(s, 0) / weights[s], s))
    return None


def note_query(state: dict, category: str, source: str, results: int):
    q = state["queries"].setdefault(category, {})
    q[source] = q.get(source, 0) + 1
    state["done"][category] = state["done"].get(category, 0) + results
