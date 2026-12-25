# Changelog: SEO Skills AI

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [1.4.0] - 2026-12-25

### Added
- **Streamable HTTP MCP Transport (`scripts/mcp_server.py --http`):** Zero-dependency stdlib Streamable HTTP MCP server (`POST /mcp`, `DELETE /mcp`, `GET /healthz`, `Mcp-Session-Id`, `202 Accepted` notifications) for Claude, OpenAI Responses Remote MCP, and Grok Remote MCP. Binds strictly to loopback by default with `Host`/`Origin` DNS-rebinding checks and a 1 MiB body limit.
- **MCP `2025-11-25` Protocol Negotiation & Tool Annotations:** Negotiates protocol versions (`2025-11-25` down to `2024-11-05`) and annotates all five MCP tools with `readOnlyHint`, `destructiveHint: false`, `idempotentHint`, and `openWorldHint`. Passes `@onlineopti/mcp-gate --http ... --provider xai` with 0 errors, 0 warnings, and 0 info diagnostics.
- **Unified Multi-Provider Tool Exporter & Safe Dispatcher (`scripts/provider_tools.py`):** Exports deterministic tool schemas for **Anthropic Claude** (`input_schema`), **OpenAI / Codex / ChatGPT** (`responses` and `chat`, including `--strict` Structured Outputs schema conversion with `additionalProperties: false` and nullable optional parameters), and **xAI Grok** (with `scripts/grok_tools.py` kept 100% backwards-compatible). Includes `format_tool_result()` for Claude `tool_result`, OpenAI/xAI `function_call_output`, and Chat `tool` messages.
- **CLI & Provider Documentation:** Wired `mcp` and `export-tools` in `packages/cli/index.mjs`, added `docs/CLAUDE.md` and `docs/OPENAI.md`, expanded `docs/GROK.md` and `docs/MCP-INTEGRATION.md`, added `.github/PULL_REQUEST_TEMPLATE.md`, and added `tests/test_provider_tools.py` and `tests/test_mcp_http.py`.

### Fixed
- **CI Matrix Reliability (`.github/workflows/ci.yml`, `.github/workflows/ci-macos.yml`):** Kept full Python 3.10–3.13 coverage on Ubuntu plus Windows 3.12–3.13 and live smoke + Node CLI + provider export checks on every push/PR, moving `macos-latest` into a dedicated weekly/manual workflow so GitHub's hosted macOS arm64 queue timeouts do not break the main CI badge.
- **Manifest & Metadata Hygiene:** Synced `.claude-plugin/marketplace.json` (`owner: onlineopti`, `1.4.0`), `SECURITY.md`, `AGENTS.md`, `config/credentials.example.json`, and `docs/GROK.md` (`https://api.x.ai/v1`).

---

## [1.3.0] - 2026-12-25

### Added
- **Grok / xAI Function-Calling Export & Safe Dispatcher (`scripts/grok_tools.py`):** Pure stdlib exporter for Responses API (`--api responses`) and legacy Chat Completions (`--api chat`) shapes with optional `--tools` subsetting and `path_safety.py`-validated `--out`. `dispatch_grok_tool_call()` routes through `scripts/mcp_server.py` to preserve `url_safety.py` SSRF checks and honest `UNAVAILABLE` Google responses.
- **CLI Integration & Docs:** Added `grok-tools` command to `packages/cli/index.mjs`, added `docs/GROK.md` (including `@onlineopti/mcp-gate --provider xai` validation), updated `README.md` and `AGENTS.md` for xAI Grok / Grok Build, and added `tests/test_grok_tools.py`.

### Changed
- Transferred repository to `onlineopti/seo-skills-ai` (old `seoskillsai/seo-skills-ai` URLs redirect) and updated repository URLs across manifests, docs, and package metadata.
- Refreshed pinned GitHub Actions (`actions/checkout` v7.0.1, `actions/setup-python` v7.1.0, `hashgraph-online/ai-plugin-scanner-action` v1.2.829).
- Cleaned `docs/DEPLOYMENT.md` to remove a local workspace path and internal ops notes.

---

## [1.2.1] - 2026-08-20

### Fixed
- Publish `@seoskillsai/cli` without `__pycache__` bytecode and with npm-canonical `bin` paths so `npx @seoskillsai/cli add cursor` works.

---

## [1.2.0] - 2026-08-20

### Security
- Codex/Claude marketplace and plugin metadata for HOL plugin-scanner (skills path, author object, `.mcp.json`, `.codexignore`, lockfiles, SKILL.md `license` + metadata).
- PreToolUse hooks for fetch URL policy and write path policy (stdin JSON, no `{file}` interpolation).
- `fetch_page.py` re-resolves the final hostname after connect (DNS rebinding TOCTOU).
- Playwright: `should_abort_request` for private-IP subresources; document `SEOSKILLS_STRICT_BROWSER=1`.

### Added
- Real Google Search Console Search Analytics and GA4 Data API organic sessions via `~/.config/seoskillsai/gsc_ga4.json` (`scripts/google_installed_app.py`).
- First-party HTTP for DataForSEO, Firecrawl scrape, and Bing Webmaster metrics.
- Published `@seoskillsai/cli` that copies skills/scripts from the npm tarball.
- Live `https://example.com` audit smoke in CI.
- `CODE_OF_CONDUCT.md` and GitHub issue templates.

### Fixed
- GSC and GA4 no longer invent clicks, impressions, or sessions when OAuth is missing (`UNAVAILABLE` only).
- One FAQPage rule: do not emit commercial `FAQPage` JSON-LD in every `@graph`.
- Extensions: first-party Python vs third-party MCP labeled honestly.
- `config/openapi-schema.json` no longer implies a live `api.seoskillsai.com`.

---

## [1.1.1] - 2026-08-20

### Security
- Network-target policy: fail-closed DNS, redirect re-validation, optional `SEOSKILLS_ALLOWED_HOSTS`, Playwright navigation/subresource checks.
- Filesystem scope: generated files must stay under `SEOSKILLS_OUT_DIR` / cwd.
- Remediation engine is review-only (no `--apply`, no repo writes).
- MCP: `initialize` handshake, URL policy on fetch tools, no shipped `autoApprove`.
- HOL `plugin-scanner` GitHub Action (score ≥ 80, fail on high) plus Dependabot and SHA-pinned CI actions.

### Fixed
- Repository URLs now point at `seoskillsai/seo-skills-ai`.
- Honest install docs (clone the repo; npm CLI is not published).
- PageSpeed, IndexNow, Moz, Bing, Common Crawl, and DataForSEO stubs no longer invent success metrics.

---

## [1.1.0] - 2026-08-19

### Added
- **Multi-Page Recursive Crawler (`scripts/site_crawler.py`):** Traverses full domains, builds internal PageRank link graphs, and flags 3x anchor text diversity violations sitewide.
- **Google Information Gain Patent Engine (`scripts/information_gain.py`):** Analyzes US Patent 11,562,019 B2 for empirical data density and entity novelty.
- **Automated Code Remediation Generator (`scripts/remediation_engine.py`):** Prints HTML/Astro snippets for review (does not write the repo).
- **Google Discover & Media RSS XML Feeds (`scripts/discover_rss_builder.py`):** `<media:content>` 1200px 16:9 images and AI Byline disclosures.
- Vendor extension folders (`extensions/*`): first-party DataForSEO/Bing scripts plus third-party MCP pointers (Ahrefs, SE Ranking, Profound, Unlighthouse, Banana).
- **Auxiliary Diagnostics:** Site Reputation Abuse (`parasite_seo.py`), Speculation Rules & bfcache (`speculation_rules.py`), Consent Mode v2 (`consent_mode.py`), and Domain Heritage (`whois_heritage.py`).
- **Comprehensive Reference Knowledge Library:** Added in-depth reference manuals in `skills/*/references/`.

---

## [1.0.0] - 2026-08-19

### Added
- Initial Universal Open-Source Release across 12 AI agent harnesses.
- 27 Standardized Agent Skills (`skills/*/SKILL.md`).
- 18 Specialist Subagent Definitions (`agents/*.md`).
- Deterministic SQLite Drift Monitoring (`scripts/drift_*.py`).
- Universal Tool Mapping in `AGENTS.md` and CLI launcher.
