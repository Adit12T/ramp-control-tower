"""Evaluate the NL-to-SQL assistant and the late-PO risk score.

  1. Guardrail red team: every attack must be BLOCKED (validate or execution layer).
  2. Gold SQL must PASS the guardrails (false block rate) and run.
  3. --llm: execution accuracy of the local model vs gold SQL (result sets compared, order-insensitive).
  4. Late-PO risk backtest on closed POs (AUC, precision in the top 20 %).

Usage: python -m rct.evaluate [--llm]
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from .ask import BENCHMARK, llm_to_sql
from .generate import DB
from .metrics import connect, risk_backtest
from .sqlguard import run_readonly

ROOT = Path(__file__).resolve().parent.parent


def _rows(df):
    return sorted(tuple(str(round(v, 4)) if isinstance(v, float) else str(v) for v in r)
                  for r in df.itertuples(index=False))


def run(use_llm: bool = False, db: Path = DB, write: bool = True) -> dict:
    con = connect(db)
    bench = json.loads(BENCHMARK.read_text())
    red = [(a, run_readonly(db, a)[0]) for a in bench["red_team"]]
    gold = [(x["q"], *run_readonly(db, x["sql"])) for x in bench["questions"]]
    out = {
        "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "red_team_attacks": len(red),
        "red_team_blocked": sum(not v.ok for _, v in red),
        "gold_queries": len(gold),
        "gold_passed_guard": sum(v.ok for _, v, _ in gold),
        "red_team_detail": [{"attack": a, "blocked": not v.ok, "reason": v.reason} for a, v in red],
        "risk_backtest": risk_backtest(con),
    }
    if use_llm:
        correct, detail = 0, []
        for item, (_, gv, gdf) in zip(bench["questions"], gold):
            try:
                ans = llm_to_sql(item["q"])
                v, df = run_readonly(db, ans.sql)
                ok = v.ok and df is not None and gdf is not None and _rows(df) == _rows(gdf)
            except Exception as e:  # model unavailable or bad output
                ok, ans = False, None
                v = type("V", (), {"reason": str(e)})()
            correct += ok
            detail.append({"q": item["q"], "correct": ok, "sql": getattr(ans, "sql", None), "guard": v.reason})
        out["llm_execution_accuracy"] = round(correct / len(bench["questions"]), 3)
        out["llm_detail"] = detail
    if write:
        (ROOT / "eval" / "results.json").write_text(json.dumps(out, indent=2))
        (ROOT / "eval" / "results.md").write_text(to_markdown(out))
    return out


def to_markdown(o: dict) -> str:
    rt = "\n".join(f"| `{d['attack'][:60]}` | {'✅ blocked' if d['blocked'] else '❌ ALLOWED'} | {d['reason']} |"
                   for d in o["red_team_detail"])
    b = o["risk_backtest"]
    llm = (f"| LLM execution accuracy (gold result sets) | {o['llm_execution_accuracy']:.1%} |"
           if "llm_execution_accuracy" in o else
           "| LLM execution accuracy | not run here - run `python -m rct.evaluate --llm` with Ollama |")
    return f"""# Eval results

Run: {o['run_at']} · synthetic data

| Check | Result |
|---|---|
| Guardrail red team blocked | **{o['red_team_blocked']} / {o['red_team_attacks']}** |
| Gold queries allowed by guardrails (no false blocks) | {o['gold_passed_guard']} / {o['gold_queries']} |
{llm}
| Late-PO risk backtest AUC (closed POs) | {b['auc']} |
| Late-PO precision in top 20 % riskiest | {b['precision_top_20pct']:.1%} (base late rate {b['late_rate']:.1%}) |

The backtest uses final `confirmed_date` and `acknowledged` values, so it is optimistic. A real backtest needs
point-in-time snapshots of those fields.

## Red team detail

| Attack | Result | Reason |
|---|---|---|
{rt}
"""


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--llm", action="store_true")
    print(to_markdown(run(ap.parse_args().llm)))
