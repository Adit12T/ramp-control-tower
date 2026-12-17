"""Fuzz the SQL guardrails: random and mutated input must never crash and never change the database."""
import hashlib
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from rct.generate import build
from rct.sqlguard import run_readonly, validate

WRITES = ["DELETE FROM ncrs", "DROP TABLE units", "UPDATE parts SET critical = 0", "INSERT INTO plan VALUES ('x', 1)",
          "CREATE TABLE t (a)", "PRAGMA query_only = OFF", "ATTACH DATABASE 'x' AS y", "VACUUM", "REINDEX",
          "ANALYZE", "DETACH y", "REPLACE INTO inventory VALUES ('a', 1)"]
SAFE = ["SELECT * FROM units", "SELECT COUNT(*) FROM ncrs", "SELECT part_no FROM parts WHERE critical = 1"]
GLUE = ["; ", " UNION ", " -- ", " /* x */ ", " ", "\n", "'); ", " WITH ", " AS ", ")"]


@pytest.fixture(scope="module")
def db(tmp_path_factory) -> Path:
    p = tmp_path_factory.mktemp("f") / "factory.db"
    build(seed=1, db_path=p)
    return p


def digest(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


@settings(max_examples=500, deadline=None)
@given(st.text(max_size=300))
def test_validate_never_crashes(s):
    v = validate(s)
    assert isinstance(v.ok, bool)


@settings(max_examples=300, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(st.lists(st.sampled_from(WRITES + SAFE + GLUE), min_size=1, max_size=6))
def test_no_combination_changes_the_database(db, parts):
    before = digest(db)
    sql = "".join(parts)
    v, _ = run_readonly(db, sql)
    assert digest(db) == before, sql
    if any(w.split()[0] in sql.upper() for w in WRITES if w.split()[0] not in ("SELECT",)) and v.ok:
        # anything allowed must be a pure read: re-validate gives a SELECT root
        assert validate(v.sql).ok


def test_recursive_cte_is_denied_by_authorizer(db):
    sql = "WITH RECURSIVE r(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM r) SELECT COUNT(*) FROM r"
    v, df = run_readonly(db, sql)
    assert not v.ok and df is None and "not authorized" in v.reason


def test_slow_query_is_stopped_by_time_limit(db):
    import time
    sql = "SELECT SUM(a.hours * b.hours * c.hours) FROM station_results a, station_results b, station_results c"
    t0 = time.monotonic()
    v, df = run_readonly(db, sql)
    assert not v.ok and df is None and "interrupted" in v.reason.lower()
    assert time.monotonic() - t0 < 5
