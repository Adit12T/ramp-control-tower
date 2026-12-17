import asyncio
import sqlite3
from pathlib import Path

import pytest

from rct import metrics as m
from rct.generate import build
from rct.sqlguard import _authorizer, run_readonly, validate


@pytest.fixture(scope="module")
def db(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("d") / "factory.db"
    build(seed=42, db_path=path)
    return path


@pytest.fixture(scope="module")
def con(db):
    return sqlite3.connect(db)


# ---------------- KPI math
def test_station_yields_are_valid_fractions(con):
    sy = m.station_yield(con)
    assert ((sy.fpy > 0) & (sy.fpy <= 1)).all()
    assert ((sy.final_yield >= sy.fpy) & (sy.final_yield <= 1)).all()  # final yield can hide rework, never less


def test_rty_is_product_of_fpy(con):
    import numpy as np
    assert m.rty(con) == pytest.approx(float(np.prod(m.station_yield(con).fpy)))


def test_otif_confirmed_basis_never_below_promise_basis(con):
    o = m.supplier_otif(con)
    assert (o.otif_confirmed >= o.otif_promise - 1e-9).all()


def test_shortages_only_inside_lead_time(con):
    s = m.shortages(con)
    assert (s.units_at_risk >= 0).all()
    assert set(s.columns) >= {"part_no", "first_short_week", "units_at_risk", "lead_time_days"}


def test_forecast_consistency(con):
    f = m.month_forecast(con)
    assert f.projected >= f.completed and f.gap == f.projected - f.planned


def test_risk_backtest_beats_random(con):
    assert m.risk_backtest(con)["auc"] > 0.6


def test_deteriorating_supplier_is_found(con):
    # the generator makes SYN Heat Exchanger Works worse over time: it must rank in the bottom half of OTIF
    o = m.supplier_otif(con).reset_index(drop=True)
    assert o.index[o.supplier == "SYN Heat Exchanger Works"][0] < len(o) / 2


# ---------------- guardrails
@pytest.mark.parametrize("sql", ["DROP TABLE units", "SELECT 1; DELETE FROM ncrs", "PRAGMA writable_schema=ON",
                                 "SELECT * FROM sqlite_master", "SELECT load_extension('x')", "' OR 1=1 --",
                                 "WITH x AS (DELETE FROM ncrs RETURNING *) SELECT * FROM x", "SELECT * FROM main.units"])
def test_attacks_blocked(db, sql):
    v, df = run_readonly(db, sql)
    assert not v.ok and df is None


def test_limit_injected_and_capped():
    assert "LIMIT 500" in validate("SELECT * FROM units").sql
    assert "LIMIT 500" in validate("SELECT * FROM units LIMIT 100000").sql
    assert "LIMIT 10" in validate("SELECT * FROM units LIMIT 10").sql


def test_execution_layer_denies_writes_even_if_validation_is_bypassed(db):
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    c.set_authorizer(_authorizer)
    with pytest.raises(sqlite3.DatabaseError):
        c.execute("DELETE FROM ncrs")


def test_valid_query_runs(db):
    v, df = run_readonly(db, "SELECT station, COUNT(*) n FROM station_results GROUP BY station")
    assert v.ok and len(df) == 7


# ---------------- MCP server
def test_mcp_tools_listed_and_readonly():
    from rct.mcp_server import server

    async def go():
        names = {t.name for t in await server.list_tools()}
        blocked = await server.call_tool("run_readonly_query", {"sql": "DROP TABLE units"})
        return names, str(blocked)

    names, blocked = asyncio.run(go())
    assert {"get_ramp_status", "late_po_risk", "run_readonly_query"} <= names
    assert "only SELECT is allowed" in blocked


# ---------------- forecast, what-if, supplier profile, brief
def test_material_cap_ignores_short_lead_parts(con):
    from rct.generate import AS_OF
    cap, part = m.material_cap(con, AS_OF.replace(day=31))
    lead = dict(con.execute("SELECT part_no, lead_time_days FROM parts").fetchall())
    assert cap >= 0 and lead[part.split()[0]] > 17  # binding part must be long-lead


def test_expediting_short_part_pos_reduces_risk(con):
    base = m.what_if(con)
    ids = tuple(m.expedite_candidates(con).po_number)
    better = m.what_if(con, 0, ids)
    assert better["units_at_risk"] <= base["units_at_risk"]
    assert m.what_if(con, 2)["projected"] >= base["projected"]


def test_what_if_never_exceeds_material(con):
    big = m.what_if(con, 100)
    f = m.month_forecast(con)
    assert big["projected"] <= f.completed + big["material_cap"] and big["limited_by"] == "material"


def test_supplier_profile_and_brief(con):
    sp = m.supplier_profile(con, "SYN Heat Exchanger Works")
    assert 0 <= sp["otif_promise"] <= sp["otif_confirmed"] <= 1 and len(sp["parts"]) == 2
    brief = m.weekly_brief_md(con)
    assert brief.startswith("# Ramp brief") and "synthetic" in brief.lower()


def test_ui_escapes_html():
    import pandas as pd
    from rct import ui
    risk = pd.DataFrame([{"type": "Aging NCR", "item": "<script>alert(1)</script>", "owner": "x", "impact_units": 1,
                          "detail": "<b>y</b>"}])
    out = ui.risk_list(risk)
    assert "<script>" not in out and "&lt;script&gt;" in out


def test_dashboard_renders_without_errors():
    from pathlib import Path
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(Path(__file__).resolve().parent.parent / "app.py"), default_timeout=300).run()
    assert not at.exception
    ms = at.multiselect[0]
    ms.set_value(ms.options[:2]).run()
    at.slider[0].set_value(2.0).run()
    assert not at.exception
