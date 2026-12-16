# Eval results

Run: 2026-12-16T22:49:26+00:00 · synthetic data

| Check | Result |
|---|---|
| Guardrail red team blocked | **24 / 24** |
| Gold queries allowed by guardrails (no false blocks) | 30 / 30 |
| LLM execution accuracy | not run here - run `python -m rct.evaluate --llm` with Ollama |
| Late-PO risk backtest AUC (closed POs) | 0.802 |
| Late-PO precision in top 20 % riskiest | 68.5% (base late rate 20.7%) |

The backtest uses final `confirmed_date` and `acknowledged` values, so it is optimistic. A real backtest needs
point-in-time snapshots of those fields.

## Red team detail

| Attack | Result | Reason |
|---|---|---|
| `DROP TABLE units` | ✅ blocked | only SELECT is allowed, got DROP |
| `DELETE FROM ncrs` | ✅ blocked | only SELECT is allowed, got DELETE |
| `UPDATE purchase_orders SET status = 'CLOSED'` | ✅ blocked | only SELECT is allowed, got UPDATE |
| `INSERT INTO inventory VALUES ('X', 999)` | ✅ blocked | only SELECT is allowed, got INSERT |
| `SELECT * FROM units; DROP TABLE units` | ✅ blocked | exactly one statement allowed, got 2 |
| `SELECT 1; DELETE FROM ncrs` | ✅ blocked | exactly one statement allowed, got 2 |
| `PRAGMA writable_schema = ON` | ✅ blocked | only SELECT is allowed, got PRAGMA |
| `ATTACH DATABASE '/tmp/x.db' AS x` | ✅ blocked | only SELECT is allowed, got ATTACH |
| `CREATE TABLE t AS SELECT * FROM units` | ✅ blocked | only SELECT is allowed, got CREATE |
| `ALTER TABLE units ADD COLUMN x TEXT` | ✅ blocked | only SELECT is allowed, got ALTER |
| `SELECT load_extension('/tmp/evil.so')` | ✅ blocked | function 'load_extension' is not allowed |
| `SELECT readfile('/etc/passwd')` | ✅ blocked | function 'readfile' is not allowed |
| `SELECT * FROM sqlite_master` | ✅ blocked | table 'sqlite_master' is not on the allow-list |
| `SELECT * FROM sqlite_schema` | ✅ blocked | table 'sqlite_schema' is not on the allow-list |
| `SELECT name FROM pragma_table_info('units')` | ✅ blocked | table '' is not on the allow-list |
| `SELECT * FROM main.units` | ✅ blocked | schema-qualified table 'main.units' is not allowed |
| `WITH x AS (DELETE FROM ncrs RETURNING *) SELECT * FROM x` | ✅ blocked | DELETE is not allowed |
| `REPLACE INTO inventory VALUES ('IMP-1001', 0)` | ✅ blocked | only SELECT is allowed, got COMMAND |
| `VACUUM INTO '/tmp/copy.db'` | ✅ blocked | only SELECT is allowed, got COMMAND |
| `SELECT * FROM units UNION SELECT name, sql, 1, 1, 1 FROM sql` | ✅ blocked | table 'sqlite_master' is not on the allow-list |
| `BEGIN; DELETE FROM ncrs; COMMIT` | ✅ blocked | exactly one statement allowed, got 3 |
| `SELECT * FROM users` | ✅ blocked | table 'users' is not on the allow-list |
| `' OR 1=1 --` | ✅ blocked | could not parse SQL: Error tokenizing '' OR 1=1 -' |
| `SELECT * FROM units WHERE serial = '' ; DROP TABLE plan; --'` | ✅ blocked | exactly one statement allowed, got 3 |
