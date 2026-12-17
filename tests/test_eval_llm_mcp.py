import asyncio
import json
from types import SimpleNamespace

from rct import ask
from rct.evaluate import run


class Fake:
    def __init__(self, answer):
        self.answer = answer

    def chat(self, **kw):
        assert kw["format"]["type"] == "object" and kw["options"]["temperature"] == 0
        return SimpleNamespace(message=SimpleNamespace(content=json.dumps(self.answer)))


def test_eval_blocks_all_red_team_and_allows_all_gold():
    out = run(use_llm=False, write=False)
    assert out["red_team_blocked"] == out["red_team_attacks"] == 24
    assert out["gold_passed_guard"] == out["gold_queries"] == 30
    assert out["risk_backtest"]["auc"] > 0.6


def test_llm_path_scored_against_gold(monkeypatch):
    gold = {x["q"]: x["sql"] for x in ask.examples()}

    def fake_llm(q):
        return ask.SQLAnswer(sql=gold[q] if "NCR" not in q else "DROP TABLE ncrs", explanation="x")

    monkeypatch.setattr("rct.evaluate.llm_to_sql", fake_llm)
    out = run(use_llm=True, write=False)
    n_ncr = sum("NCR" in q for q in gold)
    assert out["llm_execution_accuracy"] == round((len(gold) - n_ncr) / len(gold), 3)


def test_llm_to_sql_uses_schema_and_json(monkeypatch):
    monkeypatch.setattr("ollama.Client", lambda host=None: Fake({"sql": "SELECT 1", "explanation": "e"}))
    assert ask.llm_to_sql("anything").sql == "SELECT 1"


def test_all_mcp_tools_answer():
    from rct.mcp_server import server

    async def go():
        out = {}
        for name, args in [("get_ramp_status", {}), ("list_open_ncrs", {"min_age_days": 14}),
                           ("supplier_otif", {}), ("material_shortages", {}), ("late_po_risk", {"limit": 3}), ("expedite_candidates", {}),
                           ("recovery_what_if", {"extra_units_per_week": 2}),
                           ("supplier_profile", {"supplier": "SYN Heat Exchanger Works"}),
                           ("run_readonly_query", {"sql": "SELECT COUNT(*) AS n FROM units"})]:
            out[name] = str(await server.call_tool(name, args))
        return out

    out = asyncio.run(go())
    assert all("error" not in v.lower()[:200] for v in out.values()), out
    assert '"ok": true' in out["run_readonly_query"].lower() or "'ok': true" in out["run_readonly_query"].lower()
