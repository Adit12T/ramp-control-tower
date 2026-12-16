# Security

## Reporting

Please report security issues privately through GitHub's "Report a vulnerability" (Security tab), not in a public issue.

## Controls in this repository

| Area | Control |
|---|---|
| Secrets | No secrets are needed. `.env` and `.streamlit/secrets.toml` are git-ignored; only `.env.example` (no values) is committed. |
| Secret scanning | gitleaks pre-commit hook (`.pre-commit-config.yaml`) and gitleaks in CI. Keep GitHub push protection on. |
| Dependencies | Versions are pinned in `requirements.txt`. Dependabot is configured. CI runs `pip-audit`. |
| Static analysis | CI runs `bandit` on the source. |
| SQL from users or the LLM | Six guardrail layers (see README): single SELECT only, no write/DDL/PRAGMA/ATTACH nodes, table allow-list, denied functions, row limit, and read-only execution with a SQLite authorizer and a time limit. A red-team set of 24 attacks is in `eval/nl2sql_benchmark.json` and runs in CI. |
| HTML rendering | Values placed into custom HTML are escaped with `html.escape`. |
| MCP server | Read-only tools only. Free-form SQL uses the same guardrails. |
| Container | Runs as a non-root user. |
| Data | All data is synthetic. Do not load real company data into a public deployment. |

## If a secret leaks

1. Rotate (revoke) the secret first.
2. Then remove it from git history, and force-push.
