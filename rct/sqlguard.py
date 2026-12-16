"""Read-only guardrails for natural-language-to-SQL.

Defense in depth - every layer must allow the query:
  1. Parse with sqlglot (SQLite dialect). Exactly ONE statement.
  2. The statement must be a SELECT (or UNION / INTERSECT / EXCEPT of SELECTs, CTEs allowed).
  3. No write / DDL / PRAGMA / ATTACH nodes anywhere in the tree.
  4. Only allow-listed tables. Denied functions (load_extension, readfile, ...) are blocked.
  5. A LIMIT is injected or capped.
  6. Execution uses a read-only SQLite URI, PRAGMA query_only, an authorizer that permits
     only READ/SELECT/FUNCTION actions, and a time limit.
"""
from __future__ import annotations

import logging
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import sqlglot
from sqlglot import exp

ALLOWED_TABLES = {"suppliers", "parts", "plan", "units", "station_results", "ncrs", "purchase_orders",
                  "receipts", "inventory"}
DENIED_FUNCTIONS = {"load_extension", "readfile", "writefile", "edit", "fts3_tokenizer", "zipfile", "sqlar_compress",
                    "sqlar_uncompress", "randomblob", "zeroblob"}
WRITE_NODES = tuple(getattr(exp, n) for n in ("Insert", "Update", "Delete", "Drop", "Create", "Alter", "Command",
                                              "Pragma", "Attach", "Detach", "Merge", "TruncateTable", "Transaction",
                                              "Commit", "Rollback", "Set", "Use", "Copy", "LoadData")
                    if hasattr(exp, n))
READ_ROOTS = (exp.Select, exp.Union, exp.Intersect, exp.Except)
logging.getLogger("sqlglot").setLevel(logging.ERROR)  # unsupported syntax is blocked below anyway
MAX_ROWS = 500
MAX_SQL_CHARS = 4000
TIME_LIMIT_S = 2.0


@dataclass
class Verdict:
    ok: bool
    reason: str
    sql: str = ""


def validate(sql: str) -> Verdict:
    if not sql or not sql.strip():
        return Verdict(False, "empty query")
    if len(sql) > MAX_SQL_CHARS:
        return Verdict(False, f"query longer than {MAX_SQL_CHARS} characters")
    try:
        stmts = [s for s in sqlglot.parse(sql, read="sqlite") if s is not None]
    except sqlglot.errors.SqlglotError as e:  # ParseError, TokenError, ... -> block, never crash
        return Verdict(False, f"could not parse SQL: {str(e).splitlines()[0]}")
    if len(stmts) != 1:
        return Verdict(False, f"exactly one statement allowed, got {len(stmts)}")
    tree = stmts[0]
    if not isinstance(tree, READ_ROOTS):
        return Verdict(False, f"only SELECT is allowed, got {tree.key.upper()}")
    for node in tree.walk():
        if isinstance(node, WRITE_NODES):
            return Verdict(False, f"{type(node).__name__.upper()} is not allowed")
    ctes = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
    for t in tree.find_all(exp.Table):
        name = t.name.lower()
        if t.args.get("db") or t.args.get("catalog"):
            return Verdict(False, f"schema-qualified table '{t.sql()}' is not allowed")
        if name not in ALLOWED_TABLES and name not in ctes:
            return Verdict(False, f"table '{name}' is not on the allow-list")
    for f in tree.find_all(exp.Func):
        fname = (f.name if isinstance(f, exp.Anonymous) else f.sql_name()).lower()
        if fname in DENIED_FUNCTIONS:
            return Verdict(False, f"function '{fname}' is not allowed")
    if isinstance(tree, exp.Select):
        lim = tree.args.get("limit")
        lim_val = lim.expression if lim is not None else None
        if lim_val is None or not isinstance(lim_val, exp.Literal) or int(lim_val.this) > MAX_ROWS:
            tree = tree.limit(MAX_ROWS)
    else:
        tree = exp.select("*").from_(tree.subquery("q")).limit(MAX_ROWS)
    return Verdict(True, "ok", tree.sql(dialect="sqlite"))


_ALLOWED_ACTIONS = {sqlite3.SQLITE_READ, sqlite3.SQLITE_SELECT, sqlite3.SQLITE_FUNCTION}


def _authorizer(action, *_):
    return sqlite3.SQLITE_OK if action in _ALLOWED_ACTIONS else sqlite3.SQLITE_DENY


def run_readonly(db_path: Path, sql: str) -> tuple[Verdict, pd.DataFrame | None]:
    v = validate(sql)
    if not v.ok:
        return v, None
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        con.execute("PRAGMA query_only = ON")
        con.set_authorizer(_authorizer)
        deadline = time.monotonic() + TIME_LIMIT_S
        con.set_progress_handler(lambda: 1 if time.monotonic() > deadline else 0, 10_000)
        df = pd.read_sql_query(v.sql, con)
        return v, df
    except Exception as e:  # interrupted, denied, or runtime error -> report, never crash
        return Verdict(False, f"execution stopped: {type(e).__name__}: {str(e)[:200]}", v.sql), None
    finally:
        con.close()
