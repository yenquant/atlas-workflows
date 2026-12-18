import sqlite3

from atlas_showcase import ledger


def test_daily_cap_and_one_contact_ever():
    db = ledger.connect()
    slots = [ledger.reserve(db, "2027-01-04", f"org{i}.example") for i in range(12)]
    assert slots[:10] == list(range(1, 11)) and slots[10:] == [None, None]
    assert ledger.reserve(db, "2027-01-05", "ORG3.example") is None  # contacted on another day: never again
    assert ledger.reserve(db, "2027-01-05", "new.example") == 1


def test_database_constraints_hold_even_if_application_checks_are_bypassed():
    db = ledger.connect()
    db.execute("insert into send_slot (day, slot, domain) values ('2027-01-04', 1, 'a.example')")
    for sql in ("insert into send_slot (day, slot, domain) values ('2027-01-04', 1, 'b.example')",   # same slot
                "insert into send_slot (day, slot, domain) values ('2027-01-05', 1, 'a.example')",   # same domain
                "insert into send_slot (day, slot, domain) values ('2027-01-04', 11, 'c.example')"):  # beyond the cap
        try:
            db.execute(sql)
            raise AssertionError(sql)
        except sqlite3.IntegrityError:
            pass


def test_two_connections_racing_never_exceed_the_cap(tmp_path):
    path = str(tmp_path / "ledger.db")
    a, b = ledger.connect(path), ledger.connect(path)
    got = [ledger.reserve(a if i % 2 else b, "2027-01-04", f"r{i}.example") for i in range(25)]
    assert sorted(s for s in got if s) == list(range(1, 11))
    a.close()
    b.close()
