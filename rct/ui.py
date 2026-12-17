"""Visual system for the dashboard: CSS, Plotly template, HTML components.

Palette: deep-space background, heat amber (#F59E0B) and coolant cyan (#22D3EE) for a thermal product,
emerald for good, rose for risk. Numbers use a monospace face so columns line up.
"""
from __future__ import annotations

import html

import plotly.graph_objects as go
import plotly.io as pio

BG, PANEL, BORDER = "#0A0E16", "#111723", "#1E2635"
TEXT, MUTED = "#E6EAF2", "#8B95A7"
AMBER, CYAN, GREEN, ROSE, VIOLET = "#F59E0B", "#22D3EE", "#34D399", "#F43F5E", "#A78BFA"

CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=JetBrains+Mono:wght@500;700&display=swap');
html, body, [class*="css"], .stMarkdown, .stText {{ font-family: 'Inter', system-ui, sans-serif; }}
.stApp {{
  background:
    radial-gradient(1200px 500px at 10% -10%, rgba(245,158,11,.10), transparent 60%),
    radial-gradient(900px 500px at 100% 0%, rgba(34,211,238,.10), transparent 60%),
    {BG};
}}
.block-container {{ padding-top: 1.2rem; max-width: 1480px; }}
header[data-testid="stHeader"] {{ background: transparent; }}
#MainMenu, footer {{ visibility: hidden; }}

/* tabs as pills */
.stTabs [role="tablist"], .stTabs [data-baseweb="tab-list"] {{ gap: 6px; background: {PANEL}; padding: 6px; border-radius: 14px;
  border: 1px solid {BORDER}; width: fit-content; }}
.stTabs [role="tab"], .stTabs [data-baseweb="tab"] {{ height: 38px; padding: 0 18px; border-radius: 10px; color: {MUTED};
  font-weight: 600; letter-spacing: .2px; }}
.stTabs [role="tab"][aria-selected="true"] {{ background: linear-gradient(135deg, rgba(245,158,11,.22), rgba(34,211,238,.18));
  color: {TEXT} !important; box-shadow: inset 0 0 0 1px rgba(255,255,255,.08); }}
.stTabs [data-baseweb="tab-highlight"], .stTabs [data-baseweb="tab-border"] {{ display: none; }}
.stTabs [role="tab"] p {{ font-weight:600; font-size:.9rem; }}
.stTabs [role="tab"]:hover {{ color:{TEXT}; }}
.stAppDeployButton, [data-testid="stAppDeployButton"], [data-testid="stToolbarActions"] {{ display:none; }}

/* header */
.rct-top {{ display:flex; align-items:center; justify-content:space-between; gap:16px; margin-bottom: 14px; }}
.rct-brand {{ display:flex; align-items:center; gap:14px; }}
.rct-logo {{ width:46px; height:46px; border-radius:13px; display:grid; place-items:center; font-size:22px;
  background: conic-gradient(from 210deg, {AMBER}, {ROSE}, {VIOLET}, {CYAN}, {AMBER});
  box-shadow: 0 8px 30px rgba(245,158,11,.25); }}
.rct-title {{ font-size: 1.55rem; font-weight: 800; letter-spacing: .5px; line-height: 1.1; color:{TEXT}; }}
.rct-sub {{ color:{MUTED}; font-size:.86rem; margin-top:3px; }}
.chip {{ display:inline-flex; align-items:center; gap:6px; padding:5px 11px; border-radius:999px; font-size:.78rem;
  font-weight:600; border:1px solid {BORDER}; background:{PANEL}; color:{MUTED}; }}
.chip.warn {{ color:{AMBER}; border-color: rgba(245,158,11,.4); background: rgba(245,158,11,.08); }}
.chip.bad  {{ color:{ROSE};  border-color: rgba(244,63,94,.4);  background: rgba(244,63,94,.08); }}
.chip.good {{ color:{GREEN}; border-color: rgba(52,211,153,.4); background: rgba(52,211,153,.08); }}
.dot {{ width:8px; height:8px; border-radius:50%; background: currentColor; box-shadow: 0 0 10px currentColor;
  animation: pulse 1.8s ease-in-out infinite; }}
@keyframes pulse {{ 50% {{ opacity:.35; }} }}

/* cards */
.card {{ background: linear-gradient(180deg, rgba(255,255,255,.025), rgba(255,255,255,0)) , {PANEL};
  border:1px solid {BORDER}; border-radius:18px; padding:18px 20px; height:100%;
  box-shadow: 0 10px 30px rgba(0,0,0,.25); min-height: 138px; transition: transform .15s ease, border-color .15s ease; }}
.card:hover {{ transform: translateY(-2px); border-color: #2B3547; }}
.kpi-label {{ color:{MUTED}; font-size:.74rem; font-weight:700; text-transform:uppercase; letter-spacing:1.1px; }}
.kpi-value {{ font-family:'JetBrains Mono', ui-monospace, monospace; font-size:2.05rem; font-weight:700; color:{TEXT};
  margin-top:6px; line-height:1; }}
.kpi-foot {{ display:flex; align-items:center; justify-content:space-between; gap:8px; margin-top:12px; }}
.kpi-foot svg {{ flex-shrink:0; }}
.delta {{ font-size:.74rem; font-weight:700; padding:3px 8px; border-radius:8px; white-space:nowrap;
  flex-shrink:0; }}
.delta.up {{ color:{GREEN}; background: rgba(52,211,153,.10); }}
.delta.down {{ color:{ROSE}; background: rgba(244,63,94,.10); }}
.delta.flat {{ color:{MUTED}; background: rgba(139,149,167,.10); }}

/* hero */
.hero {{ padding: 24px 26px; border-radius: 22px; border:1px solid {BORDER};
  background: linear-gradient(120deg, rgba(245,158,11,.14), rgba(17,23,35,.6) 45%, rgba(34,211,238,.12)), {PANEL}; }}
.hero h2 {{ margin:0; font-size:1.6rem; font-weight:800; color:{TEXT}; letter-spacing:.2px; }}
.hero p {{ color:{MUTED}; margin:.45rem 0 0 0; font-size:.95rem; }}
.track {{ position:relative; height:16px; border-radius:999px; background:#0B1220; border:1px solid {BORDER};
  margin-top:20px; overflow:visible; }}
.fill-done {{ position:absolute; left:0; top:0; bottom:0; border-radius:999px;
  background: linear-gradient(90deg, {CYAN}, #67E8F9); box-shadow: 0 0 18px rgba(34,211,238,.45); }}
.fill-proj {{ position:absolute; left:0; top:0; bottom:0; border-radius:999px;
  background: repeating-linear-gradient(45deg, rgba(245,158,11,.55) 0 8px, rgba(245,158,11,.25) 8px 16px); }}
.marker {{ position:absolute; top:-7px; width:3px; height:30px; background:{TEXT}; border-radius:2px; }}
.legend {{ display:flex; gap:18px; margin-top:12px; color:{MUTED}; font-size:.82rem; flex-wrap:wrap; }}
.legend b {{ color:{TEXT}; font-family:'JetBrains Mono', monospace; }}
.sw {{ display:inline-block; width:10px; height:10px; border-radius:3px; margin-right:6px; vertical-align:middle; }}

/* risk list */
.risk {{ display:flex; gap:14px; align-items:flex-start; padding:12px 4px; border-bottom:1px dashed {BORDER}; }}
.risk:last-child {{ border-bottom:none; }}
.badge {{ font-size:.68rem; font-weight:800; letter-spacing:.8px; padding:4px 8px; border-radius:7px;
  white-space:nowrap; text-transform:uppercase; }}
.b-short {{ color:{ROSE}; background: rgba(244,63,94,.12); }}
.b-po {{ color:{AMBER}; background: rgba(245,158,11,.12); }}
.b-ncr {{ color:{VIOLET}; background: rgba(167,139,250,.12); }}
.risk-main {{ color:{TEXT}; font-weight:600; font-size:.92rem; }}
.risk-sub {{ color:{MUTED}; font-size:.8rem; margin-top:2px; }}
.risk-imp {{ margin-left:auto; text-align:right; font-family:'JetBrains Mono', monospace; color:{TEXT};
  font-weight:700; }}
.risk-imp small {{ display:block; color:{MUTED}; font-family:Inter; font-weight:500; font-size:.7rem; }}
.section {{ color:{TEXT}; font-weight:800; font-size:1.02rem; margin: 6px 0 2px 0; letter-spacing:.2px; }}
.section-sub {{ color:{MUTED}; font-size:.82rem; margin-bottom: 8px; }}
.sql-ok {{ color:{GREEN}; }} .sql-bad {{ color:{ROSE}; }}
div[data-testid="stDataFrame"] {{ border:1px solid {BORDER}; border-radius:14px; overflow:hidden; }}
div[data-testid="stPlotlyChart"] {{ background:{PANEL}; border:1px solid {BORDER}; border-radius:18px;
  overflow:hidden; }}
.stButton>button {{ border-radius:999px; border:1px solid {BORDER}; background:{PANEL}; color:{TEXT};
  font-weight:600; font-size:.82rem; }}
.stButton>button:hover {{ border-color:{AMBER}; color:{AMBER}; }}
</style>
"""


def register_plotly_theme():
    t = go.layout.Template()
    t.layout = go.Layout(
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Inter, system-ui, sans-serif", color=TEXT, size=12),
        title=dict(font=dict(size=15, color=TEXT), x=0.01, xanchor="left", y=0.97),
        colorway=[CYAN, AMBER, GREEN, VIOLET, ROSE, "#60A5FA", "#FB923C", "#2DD4BF"],
        xaxis=dict(gridcolor="rgba(255,255,255,.05)", zeroline=False, linecolor=BORDER, tickcolor=BORDER),
        yaxis=dict(gridcolor="rgba(255,255,255,.06)", zeroline=False, linecolor=BORDER),
        legend=dict(bgcolor="rgba(0,0,0,0)", orientation="h", yanchor="bottom", y=1.01, x=0, font=dict(color=MUTED)),
        margin=dict(l=16, r=28, t=78, b=46),
        hoverlabel=dict(bgcolor="#0F1522", bordercolor=BORDER, font=dict(family="Inter", color=TEXT)),
    )
    pio.templates["tower"] = t
    pio.templates.default = "tower"


def sparkline(values, color=CYAN, w=70, h=32) -> str:
    vals = [float(v) for v in values if v == v]
    if len(vals) < 2:
        return ""
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or 1
    pts = [(i * w / (len(vals) - 1), h - 3 - (v - lo) / span * (h - 6)) for i, v in enumerate(vals)]
    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    area = f"0,{h} {line} {w},{h}"
    gid = f"g{abs(hash((color, tuple(vals)))) % 10**8}"
    return (f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}"><defs><linearGradient id="{gid}" x1="0" y1="0" '
            f'x2="0" y2="1"><stop offset="0" stop-color="{color}" stop-opacity=".35"/><stop offset="1" '
            f'stop-color="{color}" stop-opacity="0"/></linearGradient></defs><polygon points="{area}" '
            f'fill="url(#{gid})"/><polyline points="{line}" fill="none" stroke="{color}" stroke-width="2" '
            f'stroke-linecap="round" stroke-linejoin="round"/><circle cx="{pts[-1][0]:.1f}" cy="{pts[-1][1]:.1f}" '
            f'r="3" fill="{color}"/></svg>')


def kpi(label: str, value: str, delta: str = "", direction: str = "flat", spark: str = "") -> str:
    d = f'<span class="delta {direction}">{html.escape(delta)}</span>' if delta else "<span></span>"
    return (f'<div class="card"><div class="kpi-label">{html.escape(label)}</div>'
            f'<div class="kpi-value">{html.escape(value)}</div><div class="kpi-foot">{d}{spark}</div></div>')


def header(as_of: str, status: str, status_cls: str) -> str:
    return f"""<div class="rct-top"><div class="rct-brand"><div class="rct-logo">◎</div><div>
      <div class="rct-title">RAMP CONTROL TOWER</div>
      <div class="rct-sub">TX-10 Thermal Skid · fictional product · synthetic data · not affiliated with any company</div>
      </div></div><div style="display:flex;gap:8px;flex-wrap:wrap;justify-content:flex-end">
      <span class="chip">Data as of {html.escape(as_of)}</span>
      <span class="chip {status_cls}"><span class="dot"></span>{html.escape(status)}</span></div></div>"""


def hero(f) -> str:
    scale = max(f.planned, f.projected, 1)
    pct_done = f.completed / scale * 100
    pct_proj = min(f.projected, scale) / scale * 100
    pct_plan = f.planned / scale * 100
    gap = f"{f.gap:+d}"
    tone = "on track" if f.gap >= 0 else f"{abs(f.gap)} units short"
    return f"""<div class="hero"><h2>{html.escape(f.month)}: projected <span style="color:{AMBER}">{f.projected}</span>
      of {f.planned} planned units <span style="color:{GREEN if f.gap >= 0 else ROSE}">({gap})</span></h2>
      <p>At the last-4-week run rate of <b>{f.run_rate}</b> units/week the month ends {tone}.
      Material on hand and confirmed POs allow <b>{f.material_cap if f.material_cap < 10**5 else "unlimited"}</b>
      more starts this month (tightest long-lead part: {html.escape(f.binding_part)}).
      The risks below are ranked by units they can stop.</p>
      <div class="track"><div class="fill-proj" style="width:{pct_proj:.1f}%"></div>
      <div class="fill-done" style="width:{pct_done:.1f}%"></div>
      <div class="marker" style="left:calc({pct_plan:.1f}% - 2px)"></div></div>
      <div class="legend"><span><span class="sw" style="background:{CYAN}"></span>Completed <b>{f.completed}</b></span>
      <span><span class="sw" style="background:{AMBER}"></span>Projected <b>{f.projected}</b></span>
      <span><span class="sw" style="background:{TEXT}"></span>Plan <b>{f.planned}</b></span></div></div>"""


def risk_list(df) -> str:
    cls = {"Material shortage": "b-short", "Late PO risk": "b-po", "Aging NCR": "b-ncr"}
    rows = []
    for _, r in df.iterrows():
        imp = (f'{int(r.impact_units)}<small>units at risk</small>' if r.impact_units
               else '—<small>watch</small>')
        rows.append(f'<div class="risk"><span class="badge {cls.get(r.type, "b-po")}">{html.escape(r.type)}</span>'
                    f'<div><div class="risk-main">{html.escape(str(r["item"]))}</div>'
                    f'<div class="risk-sub">{html.escape(str(r.owner))} · {html.escape(str(r.detail))}</div></div>'
                    f'<div class="risk-imp">{imp}</div></div>')
    return '<div class="card">' + "".join(rows) + "</div>"


def section(title: str, sub: str = "") -> str:
    return f'<div class="section">{html.escape(title)}</div>' + (
        f'<div class="section-sub">{html.escape(sub)}</div>' if sub else "")
