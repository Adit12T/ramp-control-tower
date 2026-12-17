"""MCP (Model Context Protocol) server: exposes the control tower to AI agents.

Every tool is read-only. Free-form SQL goes through the same guardrails as the UI.

Run (stdio):   python -m rct.mcp_server
Inspect:       npx @modelcontextprotocol/inspector python -m rct.mcp_server
Claude Desktop: add to claude_desktop_config.json ->
  {"mcpServers": {"ramp-control-tower": {"command": "python", "args": ["-m", "rct.mcp_server"],
                                          "cwd": "/path/to/ramp-control-tower"}}}

Built against the official MCP Python SDK, mcp==2.3.0 (pinned; the server API changed between majors).
"""
from __future__ import annotations

from mcp.server import MCPServer

from . import metrics as m
from .generate import DB
from .sqlguard import run_readonly

server = MCPServer(name="ramp-control-tower",
                   instructions="Read-only factory ramp data for a FICTIONAL product (synthetic data). "
                                "Use get_ramp_status first, then drill into quality, supply or SQL.")
_con = m.connect()


def _records(df, n=50):
    return df.head(n).astype(object).where(df.head(n).notna(), None).to_dict(orient="records")


@server.tool()
def get_ramp_status() -> dict:
    """Month-to-date build plan vs actual, projected month-end, rolled throughput yield and top risks."""
    f = m.month_forecast(_con)
    return {"month": f.month, "planned": f.planned, "completed": f.completed, "projected": f.projected,
            "gap": f.gap, "run_rate_per_week": f.run_rate, "rty_last_8_weeks": round(m.rty(_con, 8), 3),
            "top_risks": _records(m.top_risks(_con))}


@server.tool()
def list_open_ncrs(min_age_days: int = 0) -> list[dict]:
    """Open non-conformance reports (NCRs), oldest first. Optional minimum age in days."""
    df = m.ncr_aging(_con)
    return _records(df[df.age_days >= min_age_days][["ncr_id", "serial", "station", "defect_code", "severity",
                                                      "age_days", "supplier"]])


@server.tool()
def supplier_otif(days: int = 120) -> list[dict]:
    """Supplier on-time in-full (OTIF) on BOTH the original-promise basis and the confirmed-date basis."""
    return _records(m.supplier_otif(_con, days).round(3))


@server.tool()
def material_shortages(horizon_weeks: int = 8) -> list[dict]:
    """Parts that cannot cover planned builds inside their lead time, with units at risk."""
    return _records(m.shortages(_con, horizon_weeks))


@server.tool()
def late_po_risk(limit: int = 15) -> list[dict]:
    """Open purchase orders ranked by late-delivery risk, with the features that drive each score."""
    cols = ["po_number", "supplier", "part_no", "need_date", "confirmed_date", "slack_days", "acknowledged",
            "supplier_late_rate", "risk", "band"]
    return _records(m.late_po_risk(_con)[cols].round(3), limit)


@server.tool()
def expedite_candidates() -> list[dict]:
    """Open POs for parts that are short inside lead time and confirmed after their need date."""
    return _records(m.expedite_candidates(_con))


@server.tool()
def recovery_what_if(extra_units_per_week: float = 0.0, expedite_pos: list[str] | None = None) -> dict:
    """Month-end projection if we add capacity and/or expedite the given POs to their need date."""
    return m.what_if(_con, extra_units_per_week, tuple(expedite_pos or ()))


@server.tool()
def supplier_profile(supplier: str) -> dict:
    """OTIF, lateness, open POs with risk and linked NCRs for one supplier (exact name)."""
    sp = m.supplier_profile(_con, supplier)
    return {"otif_promise": round(sp["otif_promise"], 3), "otif_confirmed": round(sp["otif_confirmed"], 3),
            "avg_days_late": round(sp["avg_days_late"], 2), "high_risk_open_pos": sp["high_risk"],
            "open_pos": _records(sp["open_pos"][["po_number", "part_no", "need_date", "confirmed_date", "risk",
                                                 "band"]].round(3)),
            "ncrs": _records(sp["ncrs"])}


@server.tool()
def run_readonly_query(sql: str) -> dict:
    """Run ONE read-only SELECT on the factory tables (guardrailed, max 500 rows, 2 s limit)."""
    v, df = run_readonly(DB, sql)
    if not v.ok:
        return {"ok": False, "reason": v.reason}
    return {"ok": True, "sql": v.sql, "rows": _records(df, 500)}


if __name__ == "__main__":
    server.run("stdio")
