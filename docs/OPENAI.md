# Using SEO Skills AI with OpenAI Codex & ChatGPT

SEO Skills AI supports **OpenAI Codex CLI**, **ChatGPT**, and the **OpenAI Responses / Chat Completions APIs** through three native paths:

1. **Codex Plugin & `AGENTS.md`** (`.codex-plugin/plugin.json`, `.codex-plugin/marketplace.json`, `.agents/plugins/marketplace.json`, `AGENTS.md`)
2. **Streamable HTTP & stdio MCP Server** (`scripts/mcp_server.py` with MCP `2025-11-25` tool annotations)
3. **Strict Function-Calling Export & Safe Dispatcher** (`scripts/provider_tools.py --provider openai --strict`)

---

## 1. OpenAI Codex CLI & Workspace Plugin

Clone or copy the package into your project workspace:

```bash
git clone https://github.com/onlineopti/seo-skills-ai.git
cd seo-skills-ai
python scripts/doctor.py
```

Or copy into an existing workspace via npm:

```bash
npx @seoskillsai/cli add codex
```

Codex reads `AGENTS.md`, discovers all 27 skills under `skills/`, and loads `.codex-plugin/plugin.json` along with the local MCP configuration (`scripts/mcp_server.py`).

---

## 2. Strict Function Calling (Responses API & Chat Completions)

OpenAI's Structured Outputs / strict function-calling mode requires `"strict": true`, `"additionalProperties": false`, every parameter listed in `"required"`, and optional parameters typed as nullable (`["string", "null"]`). `scripts/provider_tools.py --provider openai --strict` handles that transformation automatically and strips `null` optional arguments during dispatch:

```bash
# Responses API strict tools (default)
python scripts/provider_tools.py --provider openai --api responses --strict

# Chat Completions strict tools
python scripts/provider_tools.py --provider openai --api chat --strict --tools seo_audit,seo_schema --out openai-tools.json

# Via CLI wrapper
npx @seoskillsai/cli export-tools --provider openai --api responses --strict
```

### Python Example (OpenAI Responses API)

```python
import os
from openai import OpenAI
from scripts.provider_tools import dispatch_tool_call, export_tools, format_tool_result

tools = export_tools(provider="openai", api="responses", strict=True, tool_names=["seo_audit", "seo_schema"])
client = OpenAI(api_key=os.environ.get("OPENAI_API_KEY"))

response = client.responses.create(
    model="gpt-4.1",
    input=[{"role": "user", "content": "Validate this Schema.org JSON-LD snippet."}],
    tools=tools,
)

outputs = []
for item in response.output:
    if item.type == "function_call":
        result = dispatch_tool_call(item.name, item.arguments)
        outputs.append(format_tool_result("openai", item.call_id, result, api="responses"))
```

Every dispatched call runs through `scripts/mcp_server.py`, preserving `scripts/url_safety.py` SSRF checks (blocking loopback, private, and metadata IPs) and honest `UNAVAILABLE` Google responses.

> Note: Live OpenAI API calls require your own `OPENAI_API_KEY` environment variable and are never executed by CI.

---

## 3. Streamable HTTP MCP (Local or Behind a TLS Reverse Proxy)

Start the zero-dependency Streamable HTTP MCP server locally:

```bash
python scripts/mcp_server.py --http --host 127.0.0.1 --port 8765
# Endpoint: http://127.0.0.1:8765/mcp
# Health:   http://127.0.0.1:8765/healthz
```

For OpenAI Responses Remote MCP (`type: "mcp"`) or ChatGPT MCP connectors, expose `http://127.0.0.1:8765/mcp` only behind an authenticated HTTPS reverse proxy or tunnel (never expose an unauthenticated server directly to the public internet). See [docs/MCP-INTEGRATION.md](./MCP-INTEGRATION.md) and [SECURITY.md](../SECURITY.md).
