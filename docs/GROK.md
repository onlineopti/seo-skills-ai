# Using SEO Skills AI with Grok (xAI)

`scripts/grok_tools.py` exports the five deterministic tools from `scripts/mcp_server.py` (`seo_audit`, `seo_schema`, `seo_drift`, `seo_gsc`, `seo_ga4`) into xAI function-calling JSON and executes returned tool calls safely through `scripts.mcp_server.handle_request()`.

## Export tool definitions

```bash
# Responses API shape (default: { type: "function", name, description, parameters })
python scripts/grok_tools.py --api responses

# Legacy Chat Completions shape ({ type: "function", function: { ... } })
python scripts/grok_tools.py --api chat

# Export a focused subset to a file inside SEOSKILLS_OUT_DIR / cwd
python scripts/grok_tools.py --tools seo_audit,seo_schema --out grok-tools.json

# Via CLI wrapper
npx @seoskillsai/cli grok-tools --api responses --out grok-tools.json
```

All `--out` writes are validated by `scripts/path_safety.py` and stay inside `SEOSKILLS_OUT_DIR` (or the current working directory).

## Call tools safely with the OpenAI-compatible client

```python
import os
from openai import OpenAI
from scripts.grok_tools import dispatch_grok_tool_call, export_grok_tools

tools = export_grok_tools(api="responses", tool_names=["seo_audit", "seo_schema"])

client = OpenAI(
    api_key=os.environ.get("XAI_API_KEY"),
    base_url="https://api.grok.com/v1",
)

response = client.responses.create(
    model="grok-4.7",
    input=[{"role": "user", "content": "Validate this JSON-LD graph for Schema.org compliance."}],
    tools=tools,
)

for item in response.output:
    if item.type == "function_call":
        result = dispatch_grok_tool_call(item.name, item.arguments)
        print(result)
```

`dispatch_grok_tool_call()` routes every invocation through `scripts/mcp_server.py`, so `scripts/url_safety.py` SSRF protection (blocking private/loopback/metadata IPs) and honest `UNAVAILABLE` Google responses remain enforced.

> Note: Live xAI API calls require your own `XAI_API_KEY` environment variable and are not executed by CI; exported schemas follow xAI's published Function Calling format.

## Verify compatibility with `mcp-gate --provider xai`

You can validate the underlying stdio MCP server against xAI's documented schema rules with [`@onlineopti/mcp-gate`](https://github.com/onlineopti/mcp-gate):

```bash
npx @onlineopti/mcp-gate --stdio "python scripts/mcp_server.py" --provider xai
npx @onlineopti/mcp-gate export --provider xai -- python scripts/mcp_server.py
```
