# Deployment map — SEO Skills AI

Public, no-secret inventory of where this project lives and what v1.5.0 ships.

## Canonical locations

| What | Where |
| --- | --- |
| GitHub repository | https://github.com/onlineopti/seo-skills-ai |
| Website | https://seoskillsai.com |
| npm CLI | `@seoskillsai/cli` (npm currently on `1.2.1`; repo release line `1.5.0`) |
| Default branch | `main` |
| Current release line | **1.5.0** |
| Claude plugin manifest | `.claude-plugin/plugin.json` + `docs/CLAUDE.md` |
| Codex plugin manifest | `.codex-plugin/plugin.json` + `docs/OPENAI.md` |
| Claude marketplace | `.claude-plugin/marketplace.json` |
| Codex marketplace | `.agents/plugins/marketplace.json` |
| MCP server (stdio + Streamable HTTP `--http`) | `.mcp.json` + `scripts/mcp_server.py` + `docs/MCP-INTEGRATION.md` |
| Multi-provider tool export & safe dispatcher | `scripts/provider_tools.py` (Claude, OpenAI `--strict`, xAI Grok) + `scripts/grok_tools.py` + `docs/GROK.md` |
| Network-target policy | `scripts/url_safety.py` |
| Filesystem / repo scope | `scripts/path_safety.py` |
| Host-agent hooks | `hooks/hooks.json` |
| Review-only patches | `scripts/remediation_engine.py` (no `--apply`) |
| Test suites | `python tests/run_all_tests.py` and `python -m pytest tests -q` |

## GitHub Actions

| Workflow | File | Purpose |
| --- | --- | --- |
| Multi-agent CI | `.github/workflows/ci.yml` | Push/PR gate: Ubuntu (Python 3.10–3.13), Windows (3.12–3.13), portability, doctor, unittest, pytest, provider exports, Node CLI, live example.com smoke |
| MCP Gate CI | `.github/workflows/mcp-gate.yml` | Push/PR gate: starts `--http` MCP server and runs `onlineopti/mcp-gate@v0.5.0` (`--provider xai --fail-on warn --check-determinism`) |
| macOS Compatibility | `.github/workflows/ci-macos.yml` | Manual (`workflow_dispatch`) macOS Python 3.12 compatibility run |
| HOL plugin-scanner | `.github/workflows/plugin-scan.yml` | Catalog gate: score >= 80, `fail_on_severity: high` |
| Dependabot | `.github/dependabot.yml` | Weekly GitHub Actions, pip, npm |
| Publish npm CLI | `.github/workflows/release-npm.yml` | OIDC Trusted Publishing (`v*` tags / `workflow_dispatch`) for `@seoskillsai/cli` with signed provenance |

Scanner listing target: [awesome-ai-plugins](https://github.com/hashgraph-online/awesome-ai-plugins) (Cross-AI tools). Keep `plugin-scan.yml` green on every release.

## Credentials (never commit)

Optional vendor keys live only in gitignored files under `~/.config/seoskillsai/` with `0o600` permissions:

| File | Role |
| --- | --- |
| `config/credentials.example.json` | Shape only; no token field |
| `~/.config/seoskillsai/gsc_ga4.json` | GSC/GA4 installed-app file (mode `0o600`) |

Copy the example only if you need local config files; never commit real credentials or API keys. For provider API examples, set `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, or `XAI_API_KEY` in your shell environment.

## Recent releases (2026-12-25)

- **v1.5.0 (2026-12-29):** Added `.github/workflows/mcp-gate.yml` dogfooding `onlineopti/mcp-gate@v0.5.0` over Streamable HTTP (`--provider xai --fail-on warn --check-determinism`); switched `ci-macos.yml` to manual `workflow_dispatch`; added native MCP `resources` (27 skills) and `prompts` (4 workflows) to `scripts/mcp_server.py` with zero tool bloat; added `--format json|markdown|sarif`, `--fail-below`, and `--out` to `scripts/full_audit.py`; added `[build-system]` and console entry points to `pyproject.toml`.
- **v1.4.0 (2026-12-25):** Added zero-dependency stdlib Streamable HTTP MCP `2025-11-25` server (`scripts/mcp_server.py --http`) with explicit tool annotations and `Host`/`Origin` DNS-rebinding guards; added unified multi-provider tool exporter (`scripts/provider_tools.py`) for Claude, OpenAI (`--strict`), and xAI Grok; added `docs/CLAUDE.md`, `docs/OPENAI.md`, `.github/PULL_REQUEST_TEMPLATE.md`, and `tests/test_mcp_http.py` + `tests/test_provider_tools.py`; isolated weekly macOS CI into `.github/workflows/ci-macos.yml`.
- **v1.3.0:** Transferred repository to `onlineopti/seo-skills-ai`, added `scripts/grok_tools.py` + `docs/GROK.md`, scrubbed a local path reference from history, and refreshed pinned GitHub Actions.

## After a push

1. Confirm Actions: https://github.com/onlineopti/seo-skills-ai/actions
2. Verify both `SEO Skills AI — Multi-Agent CI Suite` and `Plugin Security Scan` (`min_score: 80`, 0 high/critical) pass before tagging a release.
