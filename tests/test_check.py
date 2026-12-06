"""publish.sh's check: a broken or emptied database is never published (owner, 2026-12-07)."""
import shutil

from agenda import check
from tests.conftest import fresh_db


def make(path, events, orgs_n=10):
    c = fresh_db(path)
    for i in range(events):
        c.execute("INSERT INTO events(key, date, title, sources) VALUES (?, date('now'), 't', '[]')", (f"k{i}",))
    for i in range(orgs_n):
        c.execute("INSERT INTO orgs(name, key) VALUES (?, ?)", (f"o{i}", f"o{i}"))
    c.commit()
    c.close()


def test_a_healthy_database_passes(tmp_path):
    make(tmp_path / "pub.db", 100)
    make(tmp_path / "now.db", 98)
    assert check.problems(tmp_path / "now.db", tmp_path / "pub.db") == []
    assert check.problems(tmp_path / "now.db") == []


def test_losing_many_events_or_orgs_fails(tmp_path):
    make(tmp_path / "pub.db", 100)
    make(tmp_path / "now.db", 40, orgs_n=3)
    bad = check.problems(tmp_path / "now.db", tmp_path / "pub.db")
    assert any(b.startswith("eventos:") for b in bad) and any(b.startswith("organizaciones:") for b in bad)


def test_a_corrupt_or_empty_file_fails(tmp_path):
    (tmp_path / "junk.db").write_bytes(b"not a database" * 100)
    assert check.problems(tmp_path / "junk.db")
    shutil.copy(tmp_path / "junk.db", tmp_path / "empty.db")
    (tmp_path / "empty.db").write_bytes(b"")
    assert check.problems(tmp_path / "empty.db")      # no tables
