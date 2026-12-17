"""Ramp Control Tower - Streamlit dashboard.  Run: streamlit run app.py

FICTIONAL product, SYNTHETIC data.
"""
from __future__ import annotations

import html
import warnings

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from rct import metrics as m
from rct import ui
from rct.ask import SCHEMA_DOC, examples, llm_to_sql
from rct.generate import AS_OF, DB
from rct.sqlguard import run_readonly

warnings.filterwarnings("ignore")
st.set_page_config(page_title="Ramp Control Tower", page_icon="◎", layout="wide",
                   initial_sidebar_state="collapsed")
st.markdown(ui.CSS, unsafe_allow_html=True)
ui.register_plotly_theme()
PLOT = {"displayModeBar": False}


@st.cache_resource
def con():
    return m.connect()


@st.cache_data
def load():
    c = con()
    return dict(
        f=m.month_forecast(c), wb=m.weekly_build(c), bh=m.build_hours(c), sy=m.station_yield(c, 8),
        sy_all=m.station_yield(c), rty8=m.rty(c, 8), fpy_t=m.fpy_trend(c), aging=m.ncr_aging(c),
        pareto=m.ncr_pareto(c), mrb=m.mrb_days(c), otif=m.supplier_otif(c), otif_t=m.otif_trend(c),
        short=m.shortages(c), risk=m.late_po_risk(c), top=m.top_risks(c, 7), bt=m.risk_backtest(c),
        po=m.po_delivery(c))


d = load()
f = d["f"]
status = ("ON TRACK", "good") if f.gap >= 0 else (("AT RISK", "warn") if f.gap >= -3 else ("OFF PLAN", "bad"))
st.markdown(ui.header(AS_OF.strftime("%b %d, %Y"), f"{status[0]} · {f.month}", status[1]), unsafe_allow_html=True)

tabs = st.tabs(["◎  COO brief", "▲  Ramp", "⟲  Recovery what-if", "✓  Quality", "⛓  Supply", "◈  Suppliers",
                "⌕  Ask the data", "ⓘ  Method"])
T_BRIEF, T_RAMP, T_WHATIF, T_QUAL, T_SUPPLY, T_SUP, T_ASK, T_METHOD = tabs

# =========================================================== COO BRIEF
with T_BRIEF:
    st.markdown(ui.hero(f), unsafe_allow_html=True)
    st.download_button("⤓ Download this week's brief (Markdown)", m.weekly_brief_md(con()),
                       f"ramp-brief-{AS_OF:%Y-%m-%d}.md", "text/markdown")
    st.write("")
    wb, sy, otif, aging, short = d["wb"], d["sy"], d["otif"], d["aging"], d["short"]
    hist = wb[~wb.is_future]
    last4, prev4 = hist.tail(4), hist.iloc[-8:-4]
    att = last4.completed.sum() / last4.planned_units.sum()
    att_prev = prev4.completed.sum() / prev4.planned_units.sum()
    weekly_att = (hist.completed / hist.planned_units).tail(12)
    po = d["po"]
    po["month"] = pd.to_datetime(po.promise_date).dt.to_period("M")
    otif_m = po.groupby("month").otif_promise.mean().tail(6)
    fpy_m = d["fpy_t"].fpy.tail(6)
    old_ncr = int((aging.age_days > 14).sum())
    units_risk = int(short.units_at_risk.sum())
    overall_otif = (otif.otif_promise * otif.pos_due).sum() / otif.pos_due.sum()

    c = st.columns(6)
    cards = [
        ui.kpi("Attainment · 4 wk", f"{att:.0%}", f"{(att - att_prev) * 100:+.0f} pts",
               "up" if att >= att_prev else "down", ui.sparkline(weekly_att, ui.CYAN)),
        ui.kpi("Run rate / wk", f"{f.run_rate:.1f}", f"plan {last4.planned_units.mean():.1f}",
               "down" if f.run_rate < last4.planned_units.mean() else "up", ui.sparkline(hist.completed.tail(12),
                                                                                         ui.CYAN)),
        ui.kpi("RTY · 8 wk", f"{d['rty8']:.0%}", "rolled yield", "flat",
               ui.sparkline(fpy_m, ui.GREEN)),
        ui.kpi("Supplier OTIF", f"{overall_otif:.0%}", "vs promise", "flat",
               ui.sparkline(otif_m, ui.AMBER)),
        ui.kpi("Open NCRs", f"{len(aging)}", f"{old_ncr} over 14 days", "down" if old_ncr else "up"),
        ui.kpi("Units at risk", f"{units_risk}", "material shortage", "down" if units_risk else "up"),
    ]
    for col, html_ in zip(c, cards):
        col.markdown(html_, unsafe_allow_html=True)

    st.write("")
    left, right = st.columns([1.05, 1])
    with left:
        st.markdown(ui.section("What can stop the ramp", "Ranked by units at risk, then by type"),
                    unsafe_allow_html=True)
        st.markdown(ui.risk_list(d["top"]), unsafe_allow_html=True)
    with right:
        st.markdown(ui.section("Cumulative build vs plan", "Gap is the ramp debt to recover"),
                    unsafe_allow_html=True)
        fig = go.Figure()
        fig.add_scatter(x=wb.week_start, y=wb.cum_plan, name="Plan", line=dict(color=ui.TEXT, width=2, dash="dot"))
        fig.add_scatter(x=wb.week_start, y=wb.cum_actual, name="Actual", fill="tozeroy",
                        line=dict(color=ui.CYAN, width=3), fillcolor="rgba(34,211,238,.12)")
        fig.add_vline(x=pd.Timestamp(AS_OF), line=dict(color=ui.AMBER, width=1, dash="dash"))
        fig.add_annotation(x=pd.Timestamp(AS_OF), y=wb.cum_plan.max(), text="today", showarrow=False,
                           font=dict(color=ui.AMBER), yshift=8)
        fig.update_layout(height=390, hovermode="x unified")
        st.plotly_chart(fig, width="stretch", config=PLOT)

# =========================================================== RAMP
with T_RAMP:
    wb, bh = d["wb"], d["bh"]
    st.markdown(ui.section("Weekly output vs ramp plan", "S-curve plan; bars are completed units"),
                unsafe_allow_html=True)
    fig = go.Figure()
    past = wb[~wb.is_future]
    colors = [ui.GREEN if a >= p else ui.ROSE for a, p in zip(past.completed, past.planned_units)]
    fig.add_bar(x=past.week_start, y=past.completed, name="Completed", marker=dict(color=colors, opacity=.9),
                marker_line_width=0, showlegend=False, hovertemplate="%{x|%b %d}: %{y} units<extra></extra>")
    for name, colr in (("Met plan", ui.GREEN), ("Missed plan", ui.ROSE)):  # legend keys for the bar colors
        fig.add_bar(x=[None], y=[None], name=name, marker_color=colr)
    fig.add_scatter(x=wb.week_start, y=wb.planned_units, name="Plan", mode="lines+markers",
                    line=dict(color=ui.AMBER, width=3, shape="hvh"), marker=dict(size=5))
    fig.add_vrect(x0=pd.Timestamp(AS_OF), x1=wb.week_start.max() + pd.Timedelta(days=7),
                  fillcolor="rgba(245,158,11,.06)", line_width=0, annotation_text="future plan",
                  annotation_position="top left", annotation_font_color=ui.MUTED)
    fig.update_layout(height=400, bargap=.25)
    st.plotly_chart(fig, width="stretch", config=PLOT)

    a, b = st.columns(2)
    with a:
        lr = bh.attrs.get("learning_rate")
        fig = go.Figure()
        fig.add_scatter(x=bh.unit_index, y=bh.build_hours, mode="markers", name="Unit",
                        marker=dict(color=ui.CYAN, size=8, opacity=.75, line=dict(width=0)))
        if "fit" in bh:
            fig.add_scatter(x=bh.unit_index, y=bh.fit, name=f"Fit: {lr:.0%} learning curve",
                            line=dict(color=ui.AMBER, width=3))
        fig.update_layout(title="Build hours per unit (learning curve)", height=360,
                          xaxis_title="Unit number", yaxis_title="Hours")
        st.plotly_chart(fig, width="stretch", config=PLOT)
        st.caption(f"Power-law fit hours = a·nᵇ. A {lr:.0%} curve means each doubling of cumulative units "
                   f"cuts hours per unit to {lr:.0%}." if lr else "")
    with b:
        att = past.assign(att=past.completed.rolling(4).sum() / past.planned_units.rolling(4).sum()).dropna()
        fig = go.Figure(go.Scatter(x=att.week_start, y=att.att, mode="lines+markers", fill="tozeroy",
                                   line=dict(color=ui.VIOLET, width=3), marker=dict(size=6),
                                   fillcolor="rgba(167,139,250,.12)", name="4-week rolling attainment"))
        fig.add_hline(y=1, line=dict(color=ui.GREEN, dash="dot"), annotation_text="100 % of plan",
                      annotation_font_color=ui.GREEN)
        fig.update_layout(title="Plan attainment (4-week rolling)", height=360, yaxis_tickformat=".0%",
                          yaxis_range=[0, 1.3])
        st.plotly_chart(fig, width="stretch", config=PLOT)

# =========================================================== QUALITY
with T_QUAL:
    sy, sya = d["sy"], d["sy_all"]
    k = st.columns(4)
    k[0].markdown(ui.kpi("RTY · last 8 wk", f"{d['rty8']:.0%}", f"all-time {m.rty(con()):.0%}",
                         "up" if d["rty8"] > m.rty(con()) else "down"), unsafe_allow_html=True)
    worst = sy.sort_values("fpy").iloc[0]
    k[1].markdown(ui.kpi("Bottleneck station (FPY)", worst.station, f"FPY {worst.fpy:.0%}", "down"),
                  unsafe_allow_html=True)
    k[2].markdown(ui.kpi("Rework hours · 8 wk", f"{sy.rework_hours.sum():,.0f} h", "hidden factory", "flat"),
                  unsafe_allow_html=True)
    k[3].markdown(ui.kpi("Open NCRs", f"{len(d['aging'])}", f"{int((d['aging'].age_days > 30).sum())} over 30 days",
                         "down"), unsafe_allow_html=True)
    st.write("")
    a, b = st.columns([1.2, 1])
    with a:
        fig = go.Figure()
        fig.add_bar(y=sy.station, x=sy.final_yield, orientation="h", name="Final yield",
                    marker=dict(color="rgba(52,211,153,.18)", line=dict(color=ui.GREEN, width=1)))
        fig.add_bar(y=sy.station, x=sy.fpy, orientation="h", name="First-pass yield",
                    marker=dict(color=[ui.ROSE if v < .85 else ui.CYAN for v in sy.fpy]),
                    text=[f"{v:.0%}" for v in sy.fpy], textposition="inside", insidetextanchor="end")
        fig.update_layout(title="FPY vs final yield by station · last 8 weeks", barmode="overlay", height=420,
                          xaxis=dict(tickformat=".0%", range=[0.5, 1.02]), yaxis=dict(autorange="reversed"))
        st.plotly_chart(fig, width="stretch", config=PLOT)
        st.caption("The gap between the bars is rework. Final yield hides it; FPY shows it.")
    with b:
        p = d["pareto"]
        fig = go.Figure()
        fig.add_bar(x=p.defect_code, y=p.n, name="NCRs", marker_color=ui.VIOLET)
        fig.add_scatter(x=p.defect_code, y=p.cum_pct, name="Cumulative %", yaxis="y2",
                        line=dict(color=ui.AMBER, width=3), mode="lines+markers")
        fig.update_layout(title="NCR Pareto by defect code", height=420,
                          yaxis2=dict(overlaying="y", side="right", tickformat=".0%", range=[0, 1.05],
                                      showgrid=False), xaxis_tickangle=-35, margin=dict(r=56, b=110))
        st.plotly_chart(fig, width="stretch", config=PLOT)
    a, b = st.columns([1, 1.3])
    with a:
        ag = d["aging"]
        buckets = ag.bucket.value_counts().reindex(["0-7 d", "8-14 d", "15-30 d", ">30 d"]).fillna(0)
        fig = go.Figure(go.Bar(x=buckets.index, y=buckets.values,
                               marker_color=[ui.GREEN, ui.CYAN, ui.AMBER, ui.ROSE]))
        fig.update_layout(title="Open NCR aging", height=320)
        st.plotly_chart(fig, width="stretch", config=PLOT)
    with b:
        st.markdown(ui.section("Open NCRs", "Oldest first"), unsafe_allow_html=True)
        st.dataframe(d["aging"][["ncr_id", "serial", "station", "defect_code", "severity", "age_days", "supplier"]]
                     .fillna({"supplier": "— (process)"}),
                     hide_index=True, width="stretch", height=280,
                     column_config={"age_days": st.column_config.ProgressColumn(
                         "Age (days)", min_value=0, max_value=60, format="%d d")})
    st.markdown(ui.section("MRB disposition", "Material Review Board: time from NCR open to disposition"),
                unsafe_allow_html=True)
    st.dataframe(d["mrb"], hide_index=True, width="stretch")

# =========================================================== SUPPLY
with T_SUPPLY:
    o = d["otif"]
    st.markdown(ui.section("Supplier OTIF: the flattery gap",
                           "Many ERPs measure on-time against the latest CONFIRMED date. Measured against the "
                           "ORIGINAL promise, the picture is worse. The gap is the schedule risk your plan absorbed."),
                unsafe_allow_html=True)
    fig = go.Figure()
    for _, r in o.iterrows():
        fig.add_shape(type="line", x0=r.otif_promise, x1=r.otif_confirmed, y0=r.supplier, y1=r.supplier,
                      line=dict(color="rgba(255,255,255,.18)", width=6))
    fig.add_scatter(x=o.otif_promise, y=o.supplier, mode="markers", name="vs original promise",
                    marker=dict(color=ui.ROSE, size=15, line=dict(color=ui.BG, width=2)))
    fig.add_scatter(x=o.otif_confirmed, y=o.supplier, mode="markers", name="vs confirmed date",
                    marker=dict(color=ui.GREEN, size=15, line=dict(color=ui.BG, width=2)))
    fig.update_layout(height=420, xaxis=dict(tickformat=".0%", range=[0.3, 1.03]), title="OTIF · last 120 days",
                      margin=dict(l=16, r=28, t=78, b=50))
    st.plotly_chart(fig, width="stretch", config=PLOT)

    a, b = st.columns([1.15, 1])
    with a:
        ot = d["otif_t"]
        t = ot.pivot(index="supplier", columns="month", values="otif_promise")
        t = t.where(ot.pivot(index="supplier", columns="month", values="n") >= 3)  # too few POs -> blank
        t.columns = [c.strftime("%b") for c in t.columns]
        fig = go.Figure(go.Heatmap(z=t.values, x=t.columns, y=t.index, zmin=0.4, zmax=1,
                                   colorscale=[[0, ui.ROSE], [0.5, ui.AMBER], [1, ui.GREEN]],
                                   text=[[f"{v:.0%}" if v == v else "" for v in row] for row in t.values],
                                   texttemplate="%{text}", xgap=3, ygap=3, hoverongaps=False,
                                   colorbar=dict(tickformat=".0%", thickness=10, outlinewidth=0)))
        fig.update_layout(title="OTIF trend by month (original promise)", height=400,
                          margin=dict(l=16, r=16, t=60, b=40), xaxis=dict(side="bottom", showgrid=False),
                          yaxis=dict(showgrid=False))
        st.plotly_chart(fig, width="stretch", config=PLOT)
        st.caption("Blank cells: fewer than 3 POs due that month.")
    with b:
        s = d["short"]
        st.markdown(ui.section("Material coverage inside lead time",
                               "Demand = plan × qty per unit. Supply = on hand + open POs confirmed by need date."),
                    unsafe_allow_html=True)
        st.dataframe(s[["part_no", "description", "supplier", "on_hand", "first_short_week", "max_short_qty",
                        "units_at_risk"]].fillna({"first_short_week": "covered"}), hide_index=True,
                     width="stretch", height=330,
                     column_config={"part_no": "Part", "description": "Description", "supplier": "Supplier",
                                    "on_hand": "On hand", "first_short_week": "First short week",
                                    "max_short_qty": "Short qty","units_at_risk": st.column_config.ProgressColumn(
                         "Units at risk", min_value=0, max_value=max(5, int(s.units_at_risk.max())), format="%d")})

    st.markdown(ui.section("Late-PO early warning",
                           f"Transparent logistic score. Backtest on closed POs: AUC {d['bt']['auc']}, "
                           f"{d['bt']['precision_top_20pct']:.0%} of the top-20 % riskiest were late "
                           f"(base rate {d['bt']['late_rate']:.0%})."), unsafe_allow_html=True)
    r = d["risk"]
    st.download_button("Download late-PO list (CSV)", r.drop(columns=["band"]).to_csv(index=False),
                       "late_po_risk.csv", "text/csv")
    st.dataframe(r[["po_number", "supplier", "part_no", "need_date", "confirmed_date", "slack_days", "acknowledged",
                    "supplier_late_rate", "risk", "band"]], hide_index=True, width="stretch", height=360,
                 column_config={
                     "risk": st.column_config.ProgressColumn("Risk", min_value=0, max_value=1, format="percent"),
                     "supplier_late_rate": st.column_config.NumberColumn("Supplier late rate", format="percent"),
                     "acknowledged": st.column_config.CheckboxColumn("Ack'd")})

# =========================================================== RECOVERY WHAT-IF
with T_WHATIF:
    st.markdown(ui.section("How do we close the gap this month?",
                           "Add capacity, expedite the POs that feed short parts, and see the new month-end "
                           "projection. The projection is capped by long-lead material."), unsafe_allow_html=True)
    cands = m.expedite_candidates(con())
    a, b = st.columns([1, 2])
    extra = a.slider("Extra units / week (shift, overtime, rework crew)", 0.0, 5.0, 0.0, 0.5, format="+%.1f")
    pick = b.multiselect("Expedite these POs to arrive by their need date", cands.po_number.tolist(),
                         format_func=lambda x: (f"{x} · {cands.set_index('po_number').loc[x, 'part_no']} · "
                                                f"{cands.set_index('po_number').loc[x, 'days_late_vs_need']} d late"))
    base = m.what_if(con())
    sc = m.what_if(con(), extra, tuple(pick))
    k = st.columns(4)
    k[0].markdown(ui.kpi("Projected month-end", f"{sc['projected']}", f"{sc['projected'] - base['projected']:+d} vs "
                         f"today's path", "up" if sc["projected"] > base["projected"] else "flat"),
                  unsafe_allow_html=True)
    k[1].markdown(ui.kpi("Gap to plan", f"{sc['gap']:+d}", f"plan {f.planned}", "up" if sc["gap"] >= 0 else "down"),
                  unsafe_allow_html=True)
    k[2].markdown(ui.kpi("Units at risk (8 wk)", f"{sc['units_at_risk']}",
                         f"{sc['units_at_risk'] - base['units_at_risk']:+d} vs today",
                         "up" if sc["units_at_risk"] < base["units_at_risk"] else "flat"), unsafe_allow_html=True)
    k[3].markdown(ui.kpi("Limited by", sc["limited_by"].title(), "capacity or material", "flat"),
                  unsafe_allow_html=True)
    st.write("")
    st.markdown(ui.section("Expedite candidates", "Open POs for short parts whose confirmed date is after the "
                           "need date"), unsafe_allow_html=True)
    st.dataframe(cands, hide_index=True, width="stretch",
                 column_config={"po_number": "PO", "supplier": "Supplier", "part_no": "Part", "open_qty": "Open qty",
                                "need_date": "Need date", "confirmed_date": "Confirmed",
                                "days_late_vs_need": st.column_config.ProgressColumn(
                     "Days late vs need", min_value=0, max_value=max(10, int(cands.days_late_vs_need.max() or 0)),
                     format="%d d")})
    st.caption("Simple model: weekly capacity is the last-4-week run rate plus your added units; material allows "
               "only as many starts as long-lead parts on hand plus confirmed POs. It is a planning aid, not a "
               "schedule.")

# =========================================================== SUPPLIER DRILL-DOWN
with T_SUP:
    names = m.supplier_otif(con()).supplier.tolist()
    who = st.selectbox("Supplier", names, help="Sorted worst OTIF first")
    sp = m.supplier_profile(con(), who)
    k = st.columns(5)
    k[0].markdown(ui.kpi("OTIF vs promise", f"{sp['otif_promise']:.0%}", "last 120 days",
                         "down" if sp["otif_promise"] < .85 else "up"), unsafe_allow_html=True)
    k[1].markdown(ui.kpi("OTIF vs confirmed", f"{sp['otif_confirmed']:.0%}",
                         f"gap {(sp['otif_confirmed'] - sp['otif_promise']) * 100:.0f} pts", "flat"),
                  unsafe_allow_html=True)
    k[2].markdown(ui.kpi("Avg days late", f"{sp['avg_days_late']:.1f}", "vs promise", "flat"),
                  unsafe_allow_html=True)
    k[3].markdown(ui.kpi("Open POs", f"{len(sp['open_pos'])}", f"{sp['high_risk']} high risk",
                         "down" if sp["high_risk"] else "up"), unsafe_allow_html=True)
    k[4].markdown(ui.kpi("Linked NCRs", f"{len(sp['ncrs'])}", f"{sp['open_ncrs']} open",
                         "down" if sp["open_ncrs"] else "flat"), unsafe_allow_html=True)
    st.write("")
    a, b = st.columns([1.3, 1])
    with a:
        t = sp["trend"].copy()
        thin = t.pos < 3  # too few POs that month to read a rate
        t.loc[thin, ["otif_promise", "otif_confirmed"]] = None
        fig = go.Figure()
        fig.add_bar(x=t.month, y=t.pos, name="POs due", marker_color="rgba(148,163,184,.25)", yaxis="y2")
        fig.add_scatter(x=t.month, y=t.otif_confirmed, name="vs confirmed", line=dict(color=ui.GREEN, width=3))
        fig.add_scatter(x=t.month, y=t.otif_promise, name="vs promise", line=dict(color=ui.ROSE, width=3))
        fig.update_layout(title=f"OTIF by month · {who}", height=380, yaxis=dict(tickformat=".0%", range=[0, 1.05]),
                          yaxis2=dict(overlaying="y", side="right", showgrid=False, title="POs due", dtick=1,
                                      rangemode="tozero"))
        st.plotly_chart(fig, width="stretch", config=PLOT)
        st.caption("Rates are hidden for months with fewer than 3 POs due.")
    with b:
        st.markdown(ui.section("Parts supplied"), unsafe_allow_html=True)
        st.dataframe(sp["parts"], hide_index=True, width="stretch",
                     column_config={"part_no": "Part", "description": "Description", "lead_time_days": "Lead time (d)",
                                    "critical": st.column_config.CheckboxColumn("Critical")})
    st.markdown(ui.section("Open POs, riskiest first"), unsafe_allow_html=True)
    st.dataframe(sp["open_pos"][["po_number", "part_no", "need_date", "confirmed_date", "slack_days", "acknowledged",
                                 "risk", "band"]], hide_index=True, width="stretch",
                 column_config={"po_number": "PO", "part_no": "Part", "need_date": "Need date",
                                "confirmed_date": "Confirmed", "slack_days": "Slack (d)", "band": "Band",
                                "risk": st.column_config.ProgressColumn("Risk", min_value=0, max_value=1,
                                                                        format="percent"),
                                "acknowledged": st.column_config.CheckboxColumn("Ack'd")})
    if len(sp["ncrs"]):
        st.markdown(ui.section("NCRs linked to this supplier's parts"), unsafe_allow_html=True)
        st.dataframe(sp["ncrs"], hide_index=True, width="stretch")

# =========================================================== ASK THE DATA
with T_ASK:
    st.markdown(ui.section("Ask the data",
                           "Question → SQL → guarded, read-only execution. The SQL is always shown."),
                unsafe_allow_html=True)
    mode = st.segmented_control("Mode", ["Examples", "Write SQL", "Local LLM (Ollama)"], default="Examples")
    sql = ""
    if mode == "Examples":
        ex = examples()
        featured = [19, 7, 11, 14, 17, 29, 4, 24, 10]  # the most operational questions first
        cols = st.columns(3)
        for i, e in enumerate([ex[j] for j in featured]):
            if cols[i % 3].button(e["q"], key=f"ex{i}", width="stretch"):
                st.session_state["sql"] = e["sql"]
                st.session_state["q"] = e["q"]
        sql = st.session_state.get("sql", "")
        if sql:
            st.caption(f"Example: {st.session_state.get('q')}  ·  curated SQL, no model involved")
    elif mode == "Write SQL":
        sql = st.text_area("SQL (try `DROP TABLE units` to see the guardrails)",
                           "SELECT station, ROUND(SUM(hours),1) AS rework_hours FROM station_results\n"
                           "WHERE attempt > 1 GROUP BY station ORDER BY rework_hours DESC", height=120)
    else:
        qtext = st.text_input("Question", "Which supplier has the most open POs confirmed after the need date?")
        if st.button("Ask", type="primary"):
            try:
                ans = llm_to_sql(qtext)
                st.session_state["llm_sql"] = ans.sql
                st.info(ans.explanation)
            except Exception as e:
                st.error(f"Local LLM not reachable ({type(e).__name__}). Start Ollama or use the other modes.")
        sql = st.session_state.get("llm_sql", "")
        with st.expander("Schema given to the model"):
            st.code(SCHEMA_DOC)
    if sql:
        v, df = run_readonly(DB, sql)
        st.code(v.sql or sql, language="sql")
        if not v.ok:
            st.markdown(f'<div class="card sql-bad" style="min-height:auto">⛔ Blocked by guardrails: {html.escape(v.reason)}</div>',
                        unsafe_allow_html=True)
        else:
            st.markdown(f'<span class="chip good">✓ read-only · {len(df)} rows</span>', unsafe_allow_html=True)
            st.dataframe(df, hide_index=True, width="stretch")
            num = df.select_dtypes("number").columns
            if len(df.columns) == 2 and len(num) == 1 and 1 < len(df) <= 40:
                fig = go.Figure(go.Bar(x=df.iloc[:, 0].astype(str), y=df[num[0]], marker_color=ui.CYAN))
                fig.update_layout(height=320, title=num[0])
                st.plotly_chart(fig, width="stretch", config=PLOT)

# =========================================================== METHOD
with T_METHOD:
    st.markdown(ui.section("KPI definitions"), unsafe_allow_html=True)
    st.markdown("""
| KPI | Formula |
|---|---|
| **FPY** (First-Pass Yield) | units passing a station on attempt 1 ÷ units attempting it |
| **Final yield** | units that eventually passed ÷ units attempting (hides rework) |
| **RTY** (Rolled Throughput Yield) | product of station FPYs |
| **OTIF** (On-Time In-Full), promise basis | PO lines received in full by the ORIGINAL promise date ÷ PO lines due |
| **OTIF**, confirmed basis | same, vs the latest CONFIRMED date (flatters suppliers) |
| **Plan attainment** | completed units ÷ planned units |
| **Shortage** | cumulative demand − (on hand + open PO qty confirmed by need date), only inside lead time |
| **Learning curve** | hours = a·nᵇ; learning rate = 2ᵇ |
| **Late-PO risk** | logistic(−2.4 + 2.2·supplier late rate + 1.6·confirmed slip + 1.1·not acknowledged + 1.4·slack < 5 d) |
""")
    st.markdown(ui.section("About the data"), unsafe_allow_html=True)
    st.markdown("All data is **synthetic** and generated by `rct/generate.py` (seed 42) for a **fictional** "
                "product. Supplier names start with *SYN*. One supplier is built to get worse over time and one "
                "to improve, so the trends have a story to find. Nothing here is real company data.")
