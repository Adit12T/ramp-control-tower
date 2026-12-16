"""Ask-the-data: question -> SQL -> guarded read-only execution.

Two modes:
  * LLM mode (local Ollama, JSON-schema output) for free-text questions.
  * Demo mode (no model): pick a curated example, or type SQL directly. The SQL still
    goes through every guardrail, so you can see them work.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from pydantic import BaseModel

ROOT = Path(__file__).resolve().parent.parent
BENCHMARK = ROOT / "eval" / "nl2sql_benchmark.json"

SCHEMA_DOC = """SQLite tables (all data synthetic):
suppliers(supplier_id, name)
parts(part_no, description, supplier_id, qty_per_unit, lead_time_days, critical 0/1)
plan(week_start 'YYYY-MM-DD' Monday, planned_units)
units(serial, start_date, completed_date NULL if WIP, status 'WIP'|'SHIPPED-READY', build_hours)
station_results(serial, station, station_name, attempt 1=first try, result 'PASS'|'FAIL', ts date, hours)
ncrs(ncr_id, serial, station, defect_code, part_no, supplier_id, severity 'Minor'|'Major'|'Critical',
     opened date, closed date NULL if open, disposition 'Rework'|'Use-as-is'|'Repair'|'Scrap')
purchase_orders(po_number, supplier_id, part_no, qty, order_date, promise_date original promise,
     confirmed_date latest supplier confirmation, need_date, acknowledged 0/1, status 'OPEN'|'CLOSED')
receipts(po_number, qty_received, received_date)
inventory(part_no, on_hand)
Data as-of date: 2026-12-14. Dates are ISO text."""


class SQLAnswer(BaseModel):
    sql: str
    explanation: str


def examples() -> list[dict]:
    return json.loads(BENCHMARK.read_text())["questions"]


def llm_to_sql(question: str) -> SQLAnswer:
    import ollama

    client = ollama.Client(host=os.getenv("OLLAMA_HOST", "http://localhost:11434"))
    prompt = (f"{SCHEMA_DOC}\n\nWrite ONE SQLite SELECT query that answers the question. "
              "Use only these tables and columns. Do not modify data.\n"
              f"Question: {question}")
    resp = client.chat(model=os.getenv("OLLAMA_MODEL", "llama3.1:8b"), options={"temperature": 0},
                       messages=[{"role": "user", "content": prompt}], format=SQLAnswer.model_json_schema())
    return SQLAnswer.model_validate_json(resp.message.content)
