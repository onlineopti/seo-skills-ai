# Deployment map — SEO Skills AI

Public, no-secret inventory of where this project lives and what v1.3.0 ships.

## Canonical locations

| What | Where |
| --- | --- |
| GitHub repository | https://github.com/onlineopti/seo-skills-ai |
| Website | https://seoskillsai.com |
| npm CLI | `@seoskillsai/cli` (currently `1.2.1` on npm) |
| Default branch | `main` |
| Current release line | **1.3.0** |
| Claude plugin manifest | `.claude-plugin/plugin.json` |
| Codex plugin manifest | `.codex-plugin/plugin.json` |
| Claude marketplace | `.claude-plugin/marketplace.json` |
| Codex marketplace | `.agents/plugins/marketplace.json` |
| MCP stdio + scanner root | `.mcp.json` + `scripts/mcp_server.py` |
| Grok / xAI tool export & dispatcher | `scripts/grok_tools.py` + `docs/GROK.md` |
| Network-target policy | `scripts/url_safety.py` |
| Filesystem / repo scope | `scripts/path_safety.py` |
| Host-agent hooks | `hooks/hooks.json` |
| Review-only patches | `scripts/remediation_engine.py` (no `--apply`) |
| Test suites | `python tests/run_all_tests.py` and `python -m pytest tests -q` |

## GitHub Actions (run on every push / PR to `main`)

| Workflow | File | Purpose |
| --- | --- | --- |
| Multi-agent CI | `.github/workflows/ci.yml` | Portability, doctor, unittest, pytest, live example.com smoke |
| HOL plugin-scanner | `.github/workflows/plugin-scan.yml` | Catalog gate: score >= 80, `fail_on_severity: high` |
| Dependabot | `.github/dependabot.yml` | Weekly GitHub Actions, pip, npm |

Scanner listing target: [awesome-ai-plugins](https://github.com/hashgraph-online/awesome-ai-plugins) (Cross-AI tools). Keep `plugin-scan.yml` green on every release.

## Credentials (never commit)

Optional vendor keys live only in gitignored files under `~/.config/seoskillsai/` with `0o600` permissions:

| File | Role |
| --- | --- |
| `config/credentials.example.json` | Shape only; no token field |
| `~/.config/seoskillsai/gsc_ga4.json` | GSC/GA4 installed-app file (mode `0o600`) |

Copy the example only if you need local config files; never commit real credentials or API keys. For Grok/xAI API usage, set `XAI_API_KEY` in your shell environment.

## What v1.3.0 changed (2026-12-25)

1. Transferred repository to `onlineopti/seo-skills-ai` (old `seoskillsai/seo-skills-ai` URLs redirect) and updated repository links across manifests, docs, and package metadata.
2. Added `scripts/grok_tools.py` (Grok/xAI Responses & Chat Completions function-calling exporter + safe dispatcher routed through `scripts/mcp_server.py` and `scripts/path_safety.py`), CLI `grok-tools` command, `docs/GROK.md`, and unit tests.
3. Scrubbed a local path reference from `docs/DEPLOYMENT.md` and refreshed CI GitHub Actions pins.

## After a push

1. Confirm Actions: https://github.com/onlineopti/seo-skills-ai/actions
2. Verify both `SEO Skills AI — Multi-Agent CI Suite` and `Plugin Security Scan` (`min_score: 80`, 0 high/critical) pass before tagging a release.
