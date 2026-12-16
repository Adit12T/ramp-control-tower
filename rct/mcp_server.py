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
def run_readonly_query(sql: str) -> dict:
    """Run ONE read-only SELECT on the factory tables (guardrailed, max 500 rows, 2 s limit)."""
    v, df = run_readonly(DB, sql)
    if not v.ok:
        return {"ok": False, "reason": v.reason}
    return {"ok": True, "sql": v.sql, "rows": _records(df, 500)}


if __name__ == "__main__":
    server.run("stdio")
