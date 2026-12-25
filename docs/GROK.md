# Using SEO Skills AI with Grok (xAI)

SEO Skills AI integrates with **xAI Grok** in two ways:

1. **Streamable HTTP Remote MCP (`scripts/mcp_server.py --http`)** — native zero-dependency HTTP transport for Grok Remote MCP (`type: "mcp"`).
2. **Function-Calling Export & Safe Dispatcher (`scripts/grok_tools.py` / `scripts/provider_tools.py --provider xai`)** — exports the five deterministic tools (`seo_audit`, `seo_schema`, `seo_drift`, `seo_gsc`, `seo_ga4`) into xAI Responses API or Chat Completions JSON and executes calls safely through `scripts.mcp_server.handle_request()`.

---

## 1. Streamable HTTP MCP Server (Grok Remote MCP)

Grok Remote MCP requires **Streamable HTTP** (or SSE) rather than local stdio. Start the built-in stdlib Streamable HTTP MCP server on loopback:

```bash
python scripts/mcp_server.py --http --host 127.0.0.1 --port 8765
# MCP endpoint: http://127.0.0.1:8765/mcp
# Health probe: http://127.0.0.1:8765/healthz
```

When exposing the server to xAI's cloud over HTTPS, place an authenticated TLS reverse proxy or tunnel in front of `127.0.0.1:8765` and scope tools explicitly via `allowed_tools`:

```python
import os
from openai import OpenAI

client = OpenAI(
    api_key=os.environ.get("XAI_API_KEY"),
    base_url="https://api.x.ai/v1",
)

response = client.responses.create(
    model="grok-4",
    input=[{"role": "user", "content": "Validate this JSON-LD graph for Schema.org compliance."}],
    tools=[
        {
            "type": "mcp",
            "server_label": "seoskillsai",
            "server_url": "https://<your-authenticated-https-proxy>/mcp",
            "allowed_tools": ["seo_audit", "seo_schema"],
        }
    ],
)
```

---

## 2. Export Function-Calling Tool Definitions

```bash
# Responses API shape (default: { type: "function", name, description, parameters })
python scripts/grok_tools.py --api responses

# Legacy Chat Completions shape ({ type: "function", function: { ... } })
python scripts/grok_tools.py --api chat

# Equivalent unified exporter invocation
python scripts/provider_tools.py --provider xai --api responses --tools seo_audit,seo_schema --out grok-tools.json

# Via CLI wrapper
npx @seoskillsai/cli grok-tools --api responses --out grok-tools.json
```

All `--out` writes are validated by `scripts/path_safety.py` and stay inside `SEOSKILLS_OUT_DIR` (or the current working directory).

---

## 3. Call Tools Safely with the OpenAI-Compatible Client

```python
import os
from openai import OpenAI
from scripts.grok_tools import dispatch_grok_tool_call, export_grok_tools
from scripts.provider_tools import format_tool_result

tools = export_grok_tools(api="responses", tool_names=["seo_audit", "seo_schema"])

client = OpenAI(
    api_key=os.environ.get("XAI_API_KEY"),
    base_url="https://api.x.ai/v1",
)

response = client.responses.create(
    model="grok-4",
    input=[{"role": "user", "content": "Validate this JSON-LD graph for Schema.org compliance."}],
    tools=tools,
)

outputs = []
for item in response.output:
    if item.type == "function_call":
        result = dispatch_grok_tool_call(item.name, item.arguments)
        outputs.append(format_tool_result("xai", item.call_id, result, api="responses"))
```

`dispatch_grok_tool_call()` routes every invocation through `scripts/mcp_server.py`, so `scripts/url_safety.py` SSRF protection (blocking private/loopback/metadata IPs) and honest `UNAVAILABLE` Google responses remain enforced.

> Note: Live xAI API calls require your own `XAI_API_KEY` environment variable and are not executed by CI; exported schemas follow xAI's published Function Calling format.

---

## 4. Verify Compatibility with `@onlineopti/mcp-gate --provider xai`

Validate both stdio and live Streamable HTTP modes against xAI's documented schema rules with [`@onlineopti/mcp-gate`](https://github.com/onlineopti/mcp-gate):

```bash
# Audit Streamable HTTP endpoint (0 errors, 0 warnings, 0 info)
npx @onlineopti/mcp-gate --http http://127.0.0.1:8765/mcp --provider xai

# Audit local stdio server
npx @onlineopti/mcp-gate --stdio "python scripts/mcp_server.py" --provider xai
npx @onlineopti/mcp-gate export --provider xai -- python scripts/mcp_server.py
```
