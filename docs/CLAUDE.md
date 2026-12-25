# Using SEO Skills AI with Anthropic Claude & Claude Code

SEO Skills AI supports **Anthropic Claude** across three native integration paths:

1. **Claude Code Plugin & PreToolUse Security Hooks** (`.claude-plugin/plugin.json`, `CLAUDE.md`, `hooks/hooks.json`)
2. **Local MCP Server** (`scripts/mcp_server.py`, MCP `2025-11-25` with tool annotations over stdio or Streamable HTTP)
3. **Anthropic Messages API Tool Use** (`scripts/provider_tools.py --provider claude`)

---

## 1. Claude Code Plugin & Security Hooks

Install directly from GitHub inside Claude Code:

```text
/plugin marketplace add onlineopti/seo-skills-ai
/plugin install seo-skills@seoskillsai-seo-skills
/seo setup
/seo doctor
```

All 27 skills (`skills/*/SKILL.md`) and 18 specialist sub-agents (`agents/*.md`) load automatically, while `hooks/hooks.json` enforces `PreToolUse` gates on `WebFetch` (`scripts/hook_validate_fetch.py`) and `Write` / `Edit` (`scripts/hook_validate_write.py`) via stdin JSON.

---

## 2. MCP Server for Claude Code & Claude Desktop (stdio or Streamable HTTP)

### Local stdio (`.mcp.json`)

```json
{
  "mcpServers": {
    "seoskillsai": {
      "command": "python",
      "args": ["scripts/mcp_server.py"],
      "env": {
        "PYTHONPATH": "."
      }
    }
  }
}
```

### Streamable HTTP (`--http`)

```bash
python scripts/mcp_server.py --http --host 127.0.0.1 --port 8765
```

Every tool declares explicit MCP `2025-11-25` annotations (`readOnlyHint`, `destructiveHint: false`, `idempotentHint`, `openWorldHint`) so Claude hosts can prompt accurately without auto-approving network fetch tools.

---

## 3. Anthropic Messages API Tool Export & Safe Dispatch

Export all five deterministic tools (`seo_audit`, `seo_schema`, `seo_drift`, `seo_gsc`, `seo_ga4`) in Anthropic's `input_schema` format:

```bash
# Standard Anthropic Messages API tools JSON
python scripts/provider_tools.py --provider claude

# Strict mode (adds strict: true and additionalProperties: false)
python scripts/provider_tools.py --provider claude --strict --tools seo_audit,seo_schema --out claude-tools.json

# Via CLI wrapper
npx @seoskillsai/cli export-tools --provider claude --out claude-tools.json
```

Execute returned `tool_use` blocks safely through `dispatch_tool_call()` and format `tool_result` blocks with `format_tool_result()`:

```python
import os
import anthropic
from scripts.provider_tools import dispatch_tool_call, export_tools, format_tool_result

tools = export_tools(provider="claude", tool_names=["seo_audit", "seo_schema"])
client = anthropic.Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY"))

response = client.messages.create(
    model="claude-sonnet-4-6",
    max_tokens=1024,
    tools=tools,
    messages=[{"role": "user", "content": "Validate this JSON-LD graph for Schema.org compliance."}],
)

tool_results = []
for block in response.content:
    if block.type == "tool_use":
        result = dispatch_tool_call(block.name, block.input)
        tool_results.append(format_tool_result("claude", block.id, result))
```

All calls route through `scripts/mcp_server.py`, keeping `scripts/url_safety.py` SSRF protection and honest `UNAVAILABLE` Google responses enforced.

> Note: Live Anthropic API calls require your own `ANTHROPIC_API_KEY` environment variable and are never executed by CI.
