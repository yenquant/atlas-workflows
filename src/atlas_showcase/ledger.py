"""A daily capacity ledger enforced by the database, not by application code.

Three separate guarantees, each a constraint, so they hold whatever the application does:
1. capacity: at most DAILY_CAP reservations per calendar day (slot numbers 1..DAILY_CAP, unique per day);
2. domain level: a website domain is reserved at most once, ever;
3. organisation level: a company number is reserved at most once, ever, even if it uses several domains.

Level 2 alone is NOT one contact per organisation: one company can run many websites, and one domain can serve a group
of companies. Level 3 relies on the caller supplying a verified company number; it cannot see that two different
companies belong to the same group.

Each reservation runs in a BEGIN IMMEDIATE transaction, so concurrent workers queue for the write lock and never act on a
stale read. If the lock cannot be obtained in time, sqlite3.OperationalError is raised and nothing is reserved.
"""
import sqlite3
from dataclasses import dataclass
from datetime import date

from .identity import normalise_number
from .normalise import normalise_domain

DAILY_CAP = 10

SCHEMA = f"""
create table if not exists send_slot (
  id integer primary key,
  day text not null,
  slot integer not null check (slot between 1 and {DAILY_CAP}),
  domain text not null unique,
  company_number text not null unique,
  status text not null default 'reserved',
  unique (day, slot)
);
"""


@dataclass(frozen=True)
class Reservation:
    slot: int | None
    refused: str | None = None  # domain_contacted | organisation_contacted | day_full


def connect(path: str = ":memory:", timeout: float = 30) -> sqlite3.Connection:
    db = sqlite3.connect(path, timeout=timeout, isolation_level=None)  # transactions are explicit, below
    db.executescript(SCHEMA)
    return db


def used(db: sqlite3.Connection, day: str) -> int:
    return db.execute("select count(*) from send_slot where day = ?", (date.fromisoformat(day).isoformat(),)).fetchone()[0]


def reserve(db: sqlite3.Connection, day: str, domain: str, company_number: str, cap: int = DAILY_CAP) -> Reservation:
    """Take the day's next slot. `cap` can lower the daily limit but never raise it above DAILY_CAP."""
    day = date.fromisoformat(day).isoformat()  # '20270104' and '2027-01-04' are the same day, so the same capacity
    site, number = normalise_domain(domain), normalise_number(company_number)
    if not site or not number:
        raise ValueError("a valid domain and company number are required to reserve capacity")
    db.execute("begin immediate")
    try:
        last = db.execute("select coalesce(max(slot), 0) from send_slot where day = ?", (day,)).fetchone()[0]
        if db.execute("select 1 from send_slot where domain = ?", (site,)).fetchone():
            result = Reservation(None, "domain_contacted")
        elif db.execute("select 1 from send_slot where company_number = ?", (number,)).fetchone():
            result = Reservation(None, "organisation_contacted")
        elif last >= min(cap, DAILY_CAP):
            result = Reservation(None, "day_full")
        else:
            db.execute("insert into send_slot (day, slot, domain, company_number) values (?, ?, ?, ?)", (day, last + 1, site, number))
            result = Reservation(last + 1)
        db.execute("commit")
        return result
    except BaseException:
        if db.in_transaction:
            db.execute("rollback")
        raise
