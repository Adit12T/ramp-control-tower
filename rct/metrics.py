"""KPI calculations. Every formula is written out here and in the README.

  FPY  (First-Pass Yield)        = units passing a station on attempt 1 / units attempted at the station
  RTY  (Rolled Throughput Yield) = product of station FPYs
  Final yield                    = units that eventually passed / units attempted
  OTIF (On-Time In-Full)         = PO lines fully received on or before the date / PO lines due
       - promise basis  : vs the ORIGINAL promise date (strict; what the plan assumed)
       - confirmed basis: vs the latest CONFIRMED date (what many ERPs report; flatters suppliers)
  Plan attainment                = units completed / units planned
  Shortage                       = cumulative demand (plan x qty per unit) - (on hand + open PO qty confirmed
                                   to arrive by the need date)
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from .generate import AS_OF, DB, build


def connect(path: Path = DB) -> sqlite3.Connection:
    if not path.exists():
        build(db_path=path)
    return sqlite3.connect(path, check_same_thread=False)


def q(con, sql: str, params: tuple = ()) -> pd.DataFrame:
    return pd.read_sql_query(sql, con, params=params)


def monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


# ------------------------------------------------------------------ ramp
def weekly_build(con) -> pd.DataFrame:
    plan = q(con, "SELECT week_start, planned_units FROM plan")
    done = q(con, "SELECT completed_date FROM units WHERE completed_date IS NOT NULL")
    done["week_start"] = pd.to_datetime(done.completed_date).dt.to_period("W-SUN").dt.start_time.dt.date.astype(str)
    actual = done.groupby("week_start").size().rename("completed").reset_index()
    df = plan.merge(actual, on="week_start", how="left").fillna({"completed": 0})
    df["week_start"] = pd.to_datetime(df.week_start)
    df["is_future"] = df.week_start.dt.date > monday(AS_OF) - timedelta(days=1)
    df.loc[df.is_future, "completed"] = np.nan
    df["cum_plan"] = df.planned_units.cumsum()
    df["cum_actual"] = df.completed.cumsum()
    return df


def build_hours(con) -> pd.DataFrame:
    df = q(con, "SELECT serial, completed_date, build_hours FROM units WHERE completed_date IS NOT NULL "
                "ORDER BY completed_date")
    df["unit_index"] = range(1, len(df) + 1)
    # learning curve fit: hours = a * n^b  (b < 0). Fitted in log space.
    if len(df) > 5:
        b, log_a = np.polyfit(np.log(df.unit_index), np.log(df.build_hours), 1)
        df["fit"] = np.exp(log_a) * df.unit_index ** b
        df.attrs["learning_rate"] = round(2 ** b, 3)  # e.g. 0.90 = 90 % curve
    return df


@dataclass
class MonthForecast:
    month: str
    planned: int
    completed: int
    projected: int
    run_rate: float
    gap: int
    material_cap: int = 0          # more unit STARTS the material on hand + confirmed POs allow by month end
    binding_part: str = ""
    projected_constrained: int = 0  # run-rate projection capped by material


def month_forecast(con, as_of: date = AS_OF) -> MonthForecast:
    wb = weekly_build(con)
    month_start = as_of.replace(day=1)
    next_month = (month_start + timedelta(days=32)).replace(day=1)
    in_month = wb[(wb.week_start.dt.date >= monday(month_start)) & (wb.week_start.dt.date < next_month)]
    planned = int(in_month.planned_units.sum())
    done = q(con, "SELECT COUNT(*) n FROM units WHERE completed_date >= ? AND completed_date <= ?",
             (month_start.isoformat(), as_of.isoformat())).n[0]
    hist = wb[~wb.is_future].tail(4)
    run_rate = float(hist.completed.mean())
    remaining_weeks = len(in_month[in_month.week_start.dt.date >= monday(as_of)])
    projected = int(round(done + run_rate * remaining_weeks))
    cap, part = material_cap(con, next_month - timedelta(days=1))
    constrained = int(round(done + min(run_rate * remaining_weeks, cap)))
    return MonthForecast(month_start.strftime("%B %Y"), planned, int(done), projected, round(run_rate, 1),
                         projected - planned, cap, part, constrained)


def material_cap(con, through: date, expedite: tuple[str, ...] = ()) -> tuple[int, str]:
    """Units that can still START by ``through``: min over parts of (on hand + open PO qty confirmed by
    then) / qty per unit. The part with the lowest value is the binding constraint.

    Parts whose lead time ends before ``through`` are skipped: a new PO placed today still arrives in time."""
    parts = q(con, "SELECT p.part_no, p.description, p.qty_per_unit, p.lead_time_days, i.on_hand FROM parts p "
                   "JOIN inventory i USING (part_no)")
    parts = parts[[AS_OF + timedelta(days=int(d)) > through for d in parts.lead_time_days]]
    if parts.empty:
        return 10**6, "none (all parts can still be ordered in time)"
    po = _open_po(con)
    if expedite:
        mask = po.po_number.isin(expedite)
        po.loc[mask, "confirmed_date"] = po.loc[mask, ["confirmed_date", "need_date"]].min(axis=1)
    po = po[po.confirmed_date <= through.isoformat()].groupby("part_no").open_qty.sum()
    parts["units"] = ((parts.on_hand + parts.part_no.map(po).fillna(0)) // parts.qty_per_unit).astype(int)
    row = parts.sort_values("units").iloc[0]
    return int(row.units), f"{row.part_no} {row.description}"


def what_if(con, extra_units_per_week: float = 0.0, expedite: tuple[str, ...] = ()) -> dict:
    """Recovery scenario: add capacity and/or expedite POs. Returns the new month-end projection."""
    f = month_forecast(con)
    wb = weekly_build(con)
    month_start = AS_OF.replace(day=1)
    next_month = (month_start + timedelta(days=32)).replace(day=1)
    remaining = int(((wb.week_start.dt.date >= monday(AS_OF)) & (wb.week_start.dt.date < next_month)).sum())
    cap, part = material_cap(con, next_month - timedelta(days=1), expedite)
    capacity = (f.run_rate + extra_units_per_week) * remaining
    projected = int(round(f.completed + min(capacity, cap)))
    sh = shortages(con, expedite=expedite)
    return {"projected": projected, "gap": projected - f.planned, "material_cap": cap, "binding_part": part,
            "limited_by": "material" if cap < capacity else "capacity",
            "units_at_risk": int(sh.units_at_risk.sum())}


# ------------------------------------------------------------------ quality
def station_yield(con, weeks: int | None = None) -> pd.DataFrame:
    since = (AS_OF - timedelta(weeks=weeks)).isoformat() if weeks else "0000"
    # cohort = units whose FIRST attempt at the station is in the window
    df = q(con, """
        WITH cohort AS (SELECT serial, station FROM station_results WHERE attempt = 1 AND ts >= ?)
        SELECT r.station, r.station_name,
               COUNT(DISTINCT CASE WHEN r.attempt = 1 THEN r.serial END)                    AS attempted,
               COUNT(DISTINCT CASE WHEN r.attempt = 1 AND r.result = 'PASS' THEN r.serial END) AS first_pass,
               COUNT(DISTINCT CASE WHEN r.result = 'PASS' THEN r.serial END)                 AS eventually_passed,
               SUM(CASE WHEN r.attempt > 1 THEN r.hours ELSE 0 END)                          AS rework_hours
        FROM station_results r JOIN cohort c ON c.serial = r.serial AND c.station = r.station
        GROUP BY r.station, r.station_name""", (since,))
    order = ["SUB-COMP", "SUB-AMB", "SUB-HX", "SUB-PIPE", "FINAL-ASSY", "PRESS-TEST", "RUN-TEST"]
    df["fpy"] = df.first_pass / df.attempted
    df["final_yield"] = df.eventually_passed / df.attempted
    return df.set_index("station").loc[[s for s in order if s in set(df.station)]].reset_index()


def rty(con, weeks: int | None = None) -> float:
    return float(np.prod(station_yield(con, weeks).fpy))


def fpy_trend(con) -> pd.DataFrame:
    df = q(con, "SELECT station, ts, attempt, result FROM station_results WHERE attempt = 1")
    df["month"] = pd.to_datetime(df.ts).dt.to_period("M").dt.start_time
    g = df.groupby("month").apply(lambda x: (x.result == "PASS").mean(), include_groups=False)
    return g.rename("fpy").reset_index()


def ncr_aging(con) -> pd.DataFrame:
    df = q(con, "SELECT n.*, s.name AS supplier FROM ncrs n LEFT JOIN suppliers s USING (supplier_id) "
                "WHERE closed IS NULL")
    df["age_days"] = (pd.Timestamp(AS_OF) - pd.to_datetime(df.opened)).dt.days
    df["bucket"] = pd.cut(df.age_days, [-1, 7, 14, 30, 10_000], labels=["0-7 d", "8-14 d", "15-30 d", ">30 d"])
    return df.sort_values("age_days", ascending=False)


def ncr_pareto(con) -> pd.DataFrame:
    df = q(con, "SELECT defect_code, COUNT(*) n FROM ncrs GROUP BY 1 ORDER BY n DESC")
    df["cum_pct"] = df.n.cumsum() / df.n.sum()
    return df


def mrb_days(con) -> pd.DataFrame:
    return q(con, """SELECT disposition, COUNT(*) n,
                     ROUND(AVG(julianday(closed) - julianday(opened)), 1) AS avg_days_to_disposition
                     FROM ncrs WHERE closed IS NOT NULL GROUP BY 1 ORDER BY n DESC""")


# ------------------------------------------------------------------ supply
def po_delivery(con) -> pd.DataFrame:
    """One row per PO that is due (promise date <= as-of), with in-full receipt date."""
    pos = q(con, "SELECT p.*, s.name AS supplier FROM purchase_orders p JOIN suppliers s USING (supplier_id) "
                 "WHERE promise_date <= ?", (AS_OF.isoformat(),))
    rc = q(con, "SELECT po_number, qty_received, received_date FROM receipts ORDER BY received_date")
    rc["cum"] = rc.groupby("po_number").qty_received.cumsum()
    full = rc.merge(pos[["po_number", "qty"]], on="po_number")
    full = full[full.cum >= full.qty].groupby("po_number").received_date.min().rename("in_full_date")
    first = rc.groupby("po_number").received_date.min().rename("first_receipt")
    df = pos.merge(full, on="po_number", how="left").merge(first, on="po_number", how="left")
    df["otif_promise"] = df.in_full_date.notna() & (df.in_full_date <= df.promise_date)
    df["otif_confirmed"] = df.in_full_date.notna() & (df.in_full_date <= df.confirmed_date)
    df["days_late"] = (pd.to_datetime(df.in_full_date.fillna(AS_OF.isoformat())) -
                       pd.to_datetime(df.promise_date)).dt.days.clip(lower=0)
    return df


def supplier_otif(con, days: int = 120) -> pd.DataFrame:
    df = po_delivery(con)
    df = df[pd.to_datetime(df.promise_date) >= pd.Timestamp(AS_OF - timedelta(days=days))]
    g = df.groupby("supplier").agg(pos_due=("po_number", "count"), otif_promise=("otif_promise", "mean"),
                                   otif_confirmed=("otif_confirmed", "mean"), avg_days_late=("days_late", "mean"))
    g["flattery_gap"] = g.otif_confirmed - g.otif_promise
    return g.sort_values("otif_promise").reset_index()


def otif_trend(con) -> pd.DataFrame:
    df = po_delivery(con)
    df["month"] = pd.to_datetime(df.promise_date).dt.to_period("M").dt.start_time
    return df.groupby(["month", "supplier"]).agg(otif_promise=("otif_promise", "mean"),
                                                   n=("po_number", "count")).reset_index()


def _open_po(con) -> pd.DataFrame:
    return q(con, """SELECT p.po_number, p.part_no, p.supplier_id, p.qty - COALESCE((SELECT SUM(qty_received)
                     FROM receipts r WHERE r.po_number = p.po_number), 0) AS open_qty, p.confirmed_date,
                     p.promise_date, p.need_date, p.acknowledged FROM purchase_orders p WHERE status = 'OPEN'""")


def shortages(con, horizon_weeks: int = 8, expedite: tuple[str, ...] = ()) -> pd.DataFrame:
    """Material coverage for the next N planned weeks, using CONFIRMED dates for open POs.

    Only weeks INSIDE the part's lead time count as shortages: beyond the lead time a new PO
    can still cover the demand (normal MRP logic), so those weeks are "to be ordered", not at risk.

    ``expedite``: PO numbers assumed pulled in to arrive by their need date (what-if)."""
    parts = q(con, "SELECT p.*, s.name supplier, i.on_hand FROM parts p JOIN suppliers s USING (supplier_id) "
                   "JOIN inventory i USING (part_no)")
    plan = q(con, "SELECT week_start, planned_units FROM plan WHERE week_start >= ? ORDER BY week_start LIMIT ?",
             (monday(AS_OF).isoformat(), horizon_weeks))
    open_po = _open_po(con)
    if expedite:
        mask = open_po.po_number.isin(expedite)
        open_po.loc[mask, "confirmed_date"] = open_po.loc[mask, ["confirmed_date", "need_date"]].min(axis=1)
    rows = []
    for _, part in parts.iterrows():
        supply = part.on_hand
        cum_demand = 0
        first_short = None
        worst_short = 0
        frozen_until = AS_OF + timedelta(days=int(part.lead_time_days))
        for _, wk in plan.iterrows():
            need_by = (pd.Timestamp(wk.week_start) - pd.Timedelta(days=3)).date().isoformat()
            if need_by > frozen_until.isoformat():
                break
            arriving = open_po[(open_po.part_no == part.part_no) & (open_po.confirmed_date <= need_by)].open_qty.sum()
            cum_demand += wk.planned_units * part.qty_per_unit
            short = cum_demand - (supply + arriving)
            if short > 0 and first_short is None:
                first_short = wk.week_start
            worst_short = max(worst_short, short)
        units_at_risk = int(np.ceil(worst_short / part.qty_per_unit)) if worst_short > 0 else 0
        rows.append({"part_no": part.part_no, "description": part.description, "supplier": part.supplier,
                     "critical": bool(part.critical), "on_hand": int(part.on_hand),
                     "lead_time_days": int(part.lead_time_days),
                     "first_short_week": first_short, "max_short_qty": int(worst_short),
                     "units_at_risk": units_at_risk})
    return pd.DataFrame(rows).sort_values(["units_at_risk", "critical"], ascending=False)


# ------------------------------------------------------------------ late-PO early warning
WEIGHTS = {"supplier_late_rate": 2.2, "confirmed_slip": 1.6, "not_acknowledged": 1.1, "low_slack": 1.4}
BIAS = -2.4


def _features(df: pd.DataFrame, hist: pd.DataFrame) -> pd.DataFrame:
    """Transparent features, each available on the day the PO is open."""
    out = df.copy()
    rates = []
    for _, r in out.iterrows():  # supplier late rate over the 120 days before this PO's order date
        h = hist[(hist.supplier_id == r.supplier_id) & (hist.promise_date < r.order_date) &
                 (pd.to_datetime(hist.promise_date) >= pd.to_datetime(r.order_date) - pd.Timedelta(days=120))]
        rates.append(1 - h.otif_promise.mean() if len(h) >= 3 else 0.15)
    out["supplier_late_rate"] = rates
    out["confirmed_slip"] = (out.confirmed_date > out.promise_date).astype(float)
    out["not_acknowledged"] = (out.acknowledged == 0).astype(float)
    slack = (pd.to_datetime(out.need_date) - pd.to_datetime(out.confirmed_date)).dt.days
    out["slack_days"] = slack
    out["low_slack"] = (slack < 5).astype(float)
    z = BIAS + sum(WEIGHTS[k] * out[k] for k in WEIGHTS)
    out["risk"] = 1 / (1 + np.exp(-z))
    return out


def late_po_risk(con) -> pd.DataFrame:
    hist = po_delivery(con)
    open_po = q(con, "SELECT p.*, s.name supplier, pt.critical FROM purchase_orders p JOIN suppliers s "
                     "USING (supplier_id) JOIN parts pt USING (part_no) WHERE status = 'OPEN'")
    df = _features(open_po, hist)
    df["band"] = pd.cut(df.risk, [0, 0.3, 0.6, 1.0], labels=["Low", "Medium", "High"])
    return df.sort_values("risk", ascending=False)


def risk_backtest(con) -> dict:
    """Score CLOSED POs with the same rule and compare with what actually happened.
    Note: confirmed_date and acknowledged are final values, so this is an optimistic backtest."""
    hist = po_delivery(con)
    closed = hist[hist.in_full_date.notna()].copy()
    scored = _features(closed, hist)
    y = (~scored.otif_promise).astype(int).to_numpy()
    s = scored.risk.to_numpy()
    pos, neg = s[y == 1], s[y == 0]
    auc = float((pos[:, None] > neg[None, :]).mean() + 0.5 * (pos[:, None] == neg[None, :]).mean()) \
        if len(pos) and len(neg) else float("nan")
    top = scored.sort_values("risk", ascending=False).head(max(1, len(scored) // 5))
    return {"pos_scored": int(len(scored)), "late_rate": round(float(y.mean()), 3), "auc": round(auc, 3),
            "precision_top_20pct": round(float((~top.otif_promise).mean()), 3)}


# ------------------------------------------------------------------ the COO brief
def top_risks(con, n: int = 6) -> pd.DataFrame:
    risks = []
    for _, r in shortages(con).iterrows():
        if r.units_at_risk > 0:
            risks.append({"type": "Material shortage", "item": f"{r.part_no} {r.description}",
                          "owner": r.supplier, "impact_units": r.units_at_risk,
                          "detail": f"Short {r.max_short_qty} pcs from week of {r.first_short_week}"})
    lp = late_po_risk(con)
    for _, r in lp[(lp.band == "High") & (lp.critical == 1)].head(5).iterrows():
        risks.append({"type": "Late PO risk", "item": f"{r.po_number} {r.part_no}", "owner": r.supplier,
                      "impact_units": 0, "detail": f"risk {r.risk:.0%}, slack {r.slack_days} d, "
                                                   f"{'not acknowledged' if r.not_acknowledged else 'acknowledged'}"})
    ag = ncr_aging(con)
    for _, r in ag[ag.age_days > 14].iterrows():
        risks.append({"type": "Aging NCR", "item": f"{r.ncr_id} {r.defect_code}", "owner": r.station,
                      "impact_units": 1, "detail": f"open {r.age_days} d on {r.serial} ({r.severity})"})
    df = pd.DataFrame(risks)
    if df.empty:
        return df
    rank = {"Material shortage": 0, "Late PO risk": 1, "Aging NCR": 2}
    df["_r"] = df.type.map(rank)
    return df.sort_values(["impact_units", "_r"], ascending=[False, True]).drop(columns="_r").head(n)


# ------------------------------------------------------------------ supplier drill-down + weekly brief
def supplier_profile(con, supplier: str) -> dict:
    po = po_delivery(con)
    mine = po[po.supplier == supplier]
    recent = mine[pd.to_datetime(mine.promise_date) >= pd.Timestamp(AS_OF - timedelta(days=120))]
    risk = late_po_risk(con)
    open_mine = risk[risk.supplier == supplier]
    ncr = q(con, "SELECT n.ncr_id, n.serial, n.station, n.defect_code, n.part_no, n.severity, n.opened, n.closed "
                 "FROM ncrs n JOIN suppliers s USING (supplier_id) WHERE s.name = ? ORDER BY n.opened DESC",
            (supplier,))
    trend = mine.assign(month=pd.to_datetime(mine.promise_date).dt.to_period("M").dt.start_time).groupby(
        "month").agg(otif_promise=("otif_promise", "mean"), otif_confirmed=("otif_confirmed", "mean"),
                     pos=("po_number", "count")).reset_index()
    parts = q(con, "SELECT part_no, description, lead_time_days, critical FROM parts p JOIN suppliers s "
                   "USING (supplier_id) WHERE s.name = ?", (supplier,))
    return {"otif_promise": float(recent.otif_promise.mean()) if len(recent) else float("nan"),
            "otif_confirmed": float(recent.otif_confirmed.mean()) if len(recent) else float("nan"),
            "avg_days_late": float(recent.days_late.mean()) if len(recent) else 0.0,
            "open_pos": open_mine, "high_risk": int((open_mine.band == "High").sum()),
            "ncrs": ncr, "open_ncrs": int(ncr.closed.isna().sum()), "trend": trend, "parts": parts}


def weekly_brief_md(con) -> str:
    f = month_forecast(con)
    top = top_risks(con, 5)
    o = supplier_otif(con)
    worst = o.iloc[0]
    sy = station_yield(con, 8)
    bottleneck = sy.sort_values("fpy").iloc[0]
    lines = [f"# Ramp brief - week of {monday(AS_OF):%b %d, %Y}", "",
             "_Fictional product, synthetic data._", "",
             f"**{f.month}:** {f.completed} built, projected **{f.projected}** of {f.planned} planned "
             f"({f.gap:+d}) at {f.run_rate}/week. Material allows {f.material_cap} more starts this month "
             f"(binding: {f.binding_part}); capped projection **{f.projected_constrained}**.", "",
             "## What can stop the ramp"]
    for _, r in top.iterrows():
        lines.append(f"- **{r.type}** - {r['item']} ({r.owner}): {r.detail}")
    lines += ["", "## Quality",
              f"- RTY (8 weeks): {rty(con, 8):.0%}. Bottleneck: {bottleneck.station} at {bottleneck.fpy:.0%} FPY.",
              "", "## Supply",
              f"- Lowest OTIF: {worst.supplier} at {worst.otif_promise:.0%} vs original promise "
              f"({worst.otif_confirmed:.0%} vs confirmed date).", "",
              "## Asks", "- Expedite the high-risk POs above, or approve alternates.",
              "- Review NCRs open more than 14 days at the next MRB."]
    return "\n".join(lines)


def expedite_candidates(con) -> pd.DataFrame:
    """Open POs for parts that are short inside lead time, confirmed AFTER they are needed."""
    sh = shortages(con)
    short_parts = set(sh[sh.units_at_risk > 0].part_no)
    po = _open_po(con).merge(q(con, "SELECT supplier_id, name AS supplier FROM suppliers"), on="supplier_id")
    po = po[po.part_no.isin(short_parts) & (po.confirmed_date > po.need_date)].copy()
    po["days_late_vs_need"] = (pd.to_datetime(po.confirmed_date) - pd.to_datetime(po.need_date)).dt.days
    return po.sort_values("need_date")[["po_number", "supplier", "part_no", "open_qty", "need_date",
                                        "confirmed_date", "days_late_vs_need"]]
