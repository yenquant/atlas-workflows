import multiprocessing as mp
import sqlite3
import threading

import pytest

from atlas_showcase import ledger

DAY = "2027-01-04"


def number(i):
    return f"ZZ{i:06d}"


def test_daily_cap_and_one_contact_ever():
    db = ledger.connect()
    got = [ledger.reserve(db, DAY, f"org{i}.example", number(i)) for i in range(12)]
    assert [r.slot for r in got] == [*range(1, 11), None, None] and {r.refused for r in got[10:]} == {"day_full"}
    assert ledger.reserve(db, "2027-01-05", "ORG3.example", number(3)).refused == "domain_contacted"  # another day: never again
    assert ledger.reserve(db, "2027-01-05", "new.example", number(50)).slot == 1


@pytest.mark.parametrize("spelling", ["WWW.acme.example", "acme.example.", "ACME.EXAMPLE", "https://www.acme.example/contact"])
def test_one_domain_cannot_be_reserved_under_another_spelling(spelling):
    db = ledger.connect()
    assert ledger.reserve(db, DAY, "acme.example", number(1)).slot == 1
    assert ledger.reserve(db, DAY, spelling, number(2)).refused == "domain_contacted"


def test_domain_level_and_organisation_level_are_separate_guarantees():
    db = ledger.connect()
    assert ledger.reserve(db, DAY, "acme.example", "ZZ000001").slot == 1
    assert ledger.reserve(db, DAY, "acme-group.example", "zz000001").refused == "organisation_contacted"  # same company, new domain
    assert ledger.reserve(db, DAY, "acme.example", "ZZ000002").refused == "domain_contacted"              # new company, same domain
    assert ledger.used(db, DAY) == 1


def test_one_day_has_one_capacity_however_the_date_is_written():
    db = ledger.connect()
    assert ledger.reserve(db, "2027-01-04", "a.example", number(1)).slot == 1
    assert ledger.reserve(db, "20270104", "b.example", number(2)).slot == 2
    with pytest.raises(ValueError):
        ledger.reserve(db, "4 January", "c.example", number(3))


def test_the_cap_argument_cannot_raise_the_limit():
    db = ledger.connect()
    assert sum(1 for i in range(15) if ledger.reserve(db, DAY, f"o{i}.example", number(i + 1), cap=99).slot) == ledger.DAILY_CAP


@pytest.mark.parametrize("domain,company", [("", "ZZ000001"), ("acme", "ZZ000001"), ("acme.example", ""), ("acme.example", "n/a")])
def test_unidentified_organisations_cannot_reserve(domain, company):
    with pytest.raises(ValueError):
        ledger.reserve(ledger.connect(), DAY, domain, company)


@pytest.mark.parametrize("row", [
    (DAY, 1, "b.example", "ZZ000002"),            # same slot
    ("2027-01-05", 1, "a.example", "ZZ000002"),   # same domain
    ("2027-01-05", 1, "b.example", "ZZ000001"),   # same organisation
    (DAY, 11, "b.example", "ZZ000002"),           # beyond the cap
    (DAY, 2, "b.example", None)])                 # organisation missing
def test_database_constraints_hold_even_if_application_checks_are_bypassed(row):
    db, sql = ledger.connect(), "insert into send_slot (day, slot, domain, company_number) values (?, ?, ?, ?)"
    db.execute(sql, (DAY, 1, "a.example", "ZZ000001"))
    with pytest.raises(sqlite3.IntegrityError):
        db.execute(sql, row)


def _worker(path, barrier, jobs, put):
    """One independent worker: its own connection, released at the same moment as the others."""
    try:
        barrier.wait(60)
        db = ledger.connect(path)
        put([ledger.reserve(db, DAY, d, c).slot for d, c in jobs])
        db.close()
    except Exception as e:  # noqa: BLE001 - reported to the test, which fails on it
        put(repr(e))


def _race(kind, path, jobs_per_worker):
    """Run every worker at once, as threads or as separate operating-system processes. Returns the slots they got."""
    if kind == "threads":
        results, barrier = [], threading.Barrier(len(jobs_per_worker))
        workers = [threading.Thread(target=_worker, args=(path, barrier, jobs, results.append)) for jobs in jobs_per_worker]
        [w.start() for w in workers]
        [w.join(120) for w in workers]
    else:
        ctx = mp.get_context("spawn")
        queue, barrier = ctx.Queue(), ctx.Barrier(len(jobs_per_worker))
        workers = [ctx.Process(target=_worker, args=(path, barrier, jobs, queue.put)) for jobs in jobs_per_worker]
        [w.start() for w in workers]
        results = [queue.get(timeout=120) for _ in workers]
        [w.join(120) for w in workers]
    assert len(results) == len(jobs_per_worker) and all(isinstance(r, list) for r in results), results
    return sorted(slot for r in results for slot in r if slot)


CONCURRENT = pytest.mark.parametrize("kind,workers", [("threads", 16), ("processes", 4)])


@CONCURRENT
def test_concurrent_workers_fill_the_day_exactly(tmp_path, kind, workers):
    jobs = [[(f"w{w}-{i}.example", number(w * 100 + i + 1)) for i in range(5)] for w in range(workers)]
    assert _race(kind, str(tmp_path / "l.db"), jobs) == list(range(1, 11))  # every slot used once, none lost, none over


@CONCURRENT
def test_concurrent_workers_reserve_one_domain_once(tmp_path, kind, workers):
    spellings = ["acme.example", "WWW.acme.example", "acme.example.", "https://acme.example/"]
    assert _race(kind, str(tmp_path / "l.db"), [[(spellings[w % 4], number(w + 1))] for w in range(workers)]) == [1]


@CONCURRENT
def test_concurrent_workers_reserve_one_organisation_once(tmp_path, kind, workers):
    assert _race(kind, str(tmp_path / "l.db"), [[(f"site{w}.example", "ZZ000001")] for w in range(workers)]) == [1]


def test_a_blocked_writer_fails_without_reserving(tmp_path):
    path = str(tmp_path / "l.db")
    holder, waiting = ledger.connect(path), ledger.connect(path, timeout=0.05)
    holder.execute("begin immediate")
    with pytest.raises(sqlite3.OperationalError):
        ledger.reserve(waiting, DAY, "a.example", number(1))
    holder.execute("rollback")
    assert ledger.used(waiting, DAY) == 0 and ledger.reserve(waiting, DAY, "a.example", number(1)).slot == 1
    holder.close()
    waiting.close()
