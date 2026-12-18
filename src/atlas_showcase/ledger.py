"""A daily capacity ledger enforced by the database, not by application code.

Two guarantees, both from UNIQUE constraints, so no number of concurrent workers, retries or restarts can break them:
1. at most DAILY_CAP sends per calendar day: slot numbers 1..DAILY_CAP, unique per day;
2. one contact per organisation, ever: the domain is unique across all days.

The loser of a race gets an IntegrityError, re-reads and tries the next slot, and never goes past the cap.
"""
import sqlite3

DAILY_CAP = 10

SCHEMA = """
create table if not exists send_slot (
  id integer primary key,
  day text not null,
  slot integer not null check (slot between 1 and %d),
  domain text not null unique,
  status text not null default 'reserved',
  unique (day, slot)
);
""" % DAILY_CAP


def connect(path: str = ":memory:") -> sqlite3.Connection:
    db = sqlite3.connect(path, isolation_level=None)  # autocommit; each reservation is one atomic INSERT
    db.executescript(SCHEMA)
    return db


def used(db: sqlite3.Connection, day: str) -> int:
    return db.execute("select count(*) from send_slot where day = ?", (day,)).fetchone()[0]


def reserve(db: sqlite3.Connection, day: str, domain: str, attempts: int = 3) -> int | None:
    """Take the day's next slot for this domain. Returns the slot number, or None (day full, or domain ever contacted)."""
    domain = domain.lower()
    for _ in range(attempts):
        if db.execute("select 1 from send_slot where domain = ?", (domain,)).fetchone():
            return None
        n = db.execute("select coalesce(max(slot), 0) from send_slot where day = ?", (day,)).fetchone()[0]
        if n >= DAILY_CAP:
            return None
        try:
            db.execute("insert into send_slot (day, slot, domain) values (?, ?, ?)", (day, n + 1, domain))
            return n + 1
        except sqlite3.IntegrityError:
            continue  # lost a race for this slot number (or this domain): re-read and try again
    return None
