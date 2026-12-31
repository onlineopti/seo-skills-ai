#!/usr/bin/env python3
"""
SEO Skills AI — Multi-Provider Tool Exporter & Safe Dispatcher
(Anthropic Claude, OpenAI / ChatGPT / Codex, and xAI Grok).

Exports the five deterministic tools from scripts/mcp_server.py:TOOLS into
provider-native JSON tool definitions:
  - claude : Anthropic Messages API ({name, description, input_schema})
  - openai : OpenAI Responses API or Chat Completions (optional --strict mode)
  - xai    : xAI Grok Responses API or Chat Completions

Dispatches returned tool calls safely through scripts.mcp_server.handle_request()
so scripts/url_safety.py SSRF protection and honest UNAVAILABLE Google responses
remain active across every provider.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import sys
from typing import Any

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from scripts.mcp_server import SERVER_INFO, TOOLS, handle_request
from scripts.path_safety import prepare_output_file

VALID_PROVIDERS = ("claude", "openai", "xai")
DEFAULT_API_BY_PROVIDER: dict[str, str] = {
    "claude": "messages",
    "openai": "responses",
    "xai": "responses",
}
VALID_APIS_BY_PROVIDER: dict[str, tuple[str, ...]] = {
    "claude": ("messages",),
    "openai": ("responses", "chat"),
    "xai": ("responses", "chat"),
}


def _make_nullable(prop_schema: dict[str, Any]) -> None:
    prop_type = prop_schema.get("type")
    if isinstance(prop_type, str):
        if prop_type != "null":
            prop_schema["type"] = [prop_type, "null"]
    elif isinstance(prop_type, list):
        if "null" not in prop_type:
            prop_schema["type"] = [*prop_type, "null"]


def _apply_strict_schema(node: Any, *, make_optional_nullable: bool) -> Any:
    if not isinstance(node, dict):
        return node

    node_type = node.get("type")
    is_object = node_type == "object" or (isinstance(node_type, list) and "object" in node_type) or "properties" in node
    if is_object:
        node["additionalProperties"] = False
        props = node.get("properties")
        if isinstance(props, dict):
            existing_required = set(node.get("required") or [])
            for prop_name, prop_schema in props.items():
                _apply_strict_schema(prop_schema, make_optional_nullable=make_optional_nullable)
                if make_optional_nullable and prop_name not in existing_required and isinstance(prop_schema, dict):
                    _make_nullable(prop_schema)
            if make_optional_nullable:
                node["required"] = list(props.keys())

    items = node.get("items")
    if isinstance(items, dict):
        _apply_strict_schema(items, make_optional_nullable=make_optional_nullable)

    for combinator in ("anyOf", "oneOf", "allOf"):
        branches = node.get(combinator)
        if isinstance(branches, list):
            for branch in branches:
                _apply_strict_schema(branch, make_optional_nullable=make_optional_nullable)

    return node


def _select_tools(tool_names: list[str] | None) -> list[dict[str, Any]]:
    available = {tool["name"]: tool for tool in TOOLS}
    if tool_names is None:
        return list(TOOLS)
    cleaned = [name.strip() for name in tool_names if name.strip()]
    unknown = [name for name in cleaned if name not in available]
    if unknown:
        raise ValueError(
            f"Unknown tool name(s): {', '.join(unknown)}. "
            f"Available: {', '.join(available.keys())}."
        )
    return [available[name] for name in cleaned]


def export_tools(
    provider: str = "openai",
    *,
    api: str | None = None,
    strict: bool = False,
    tool_names: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Export SEO Skills AI tools for Claude, OpenAI, or xAI Grok."""
    norm_provider = (provider or "").strip().lower()
    if norm_provider not in VALID_PROVIDERS:
        raise ValueError(
            f"Unsupported provider {provider!r}. Choose one of: {', '.join(VALID_PROVIDERS)}."
        )

    resolved_api = (api or DEFAULT_API_BY_PROVIDER[norm_provider]).strip().lower()
    allowed_apis = VALID_APIS_BY_PROVIDER[norm_provider]
    if resolved_api not in allowed_apis:
        raise ValueError(
            f"Unsupported api {api!r} for provider {norm_provider!r}. "
            f"Choose one of: {', '.join(allowed_apis)}."
        )

    selected = _select_tools(tool_names)
    exported: list[dict[str, Any]] = []

    for tool in selected:
        schema = copy.deepcopy(tool["inputSchema"])
        if strict:
            _apply_strict_schema(schema, make_optional_nullable=(norm_provider == "openai"))

        if norm_provider == "claude":
            item: dict[str, Any] = {
                "name": tool["name"],
                "description": tool.get("description", ""),
                "input_schema": schema,
            }
            if strict:
                item["strict"] = True
            exported.append(item)
            continue

        definition: dict[str, Any] = {
            "name": tool["name"],
            "description": tool.get("description", ""),
            "parameters": schema,
        }
        if strict:
            definition["strict"] = True

        if resolved_api == "chat":
            exported.append({"type": "function", "function": definition})
        else:
            exported.append({"type": "function", **definition})

    return exported


def dispatch_tool_call(
    name: str,
    arguments: dict[str, Any] | str | None,
) -> dict[str, Any]:
    """Execute a tool call from Claude, OpenAI, or Grok through mcp_server.handle_request().

    Drops top-level ``None`` values (emitted for nullable optional parameters in
    OpenAI strict mode) and inherits scripts/url_safety.py SSRF checks plus
    honest UNAVAILABLE responses for unconfigured Google credentials.
    """
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Tool name must be a non-empty string.")

    if arguments is None:
        parsed_args: dict[str, Any] = {}
    elif isinstance(arguments, str):
        raw = arguments.strip()
        if not raw:
            parsed_args = {}
        else:
            try:
                loaded = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Tool arguments must be valid JSON: {exc}") from exc
            if not isinstance(loaded, dict):
                raise ValueError("Tool arguments JSON must decode to an object.")
            parsed_args = loaded
    elif isinstance(arguments, dict):
        parsed_args = copy.deepcopy(arguments)
    else:
        raise ValueError("Tool arguments must be a JSON string, dict, or None.")

    cleaned_args = {k: v for k, v in parsed_args.items() if v is not None}

    resp = handle_request(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": name.strip(), "arguments": cleaned_args},
        }
    )

    if resp is None:
        return {"ok": False, "tool": name.strip(), "data": {"error": "No response from MCP handler."}}

    if "error" in resp:
        return {"ok": False, "tool": name.strip(), "data": resp["error"]}

    result = resp.get("result", {})
    is_error = bool(result.get("isError", False))
    content = result.get("content") or []
    text = ""
    if content and isinstance(content[0], dict):
        text = str(content[0].get("text", ""))

    data: Any
    if text:
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            data = {"text": text}
    else:
        data = result

    return {"ok": not is_error, "tool": name.strip(), "data": data}


def format_tool_result(
    provider: str,
    call_id: str,
    result: dict[str, Any],
    *,
    api: str | None = None,
) -> dict[str, Any]:
    """Format a dispatch_tool_call() return value for the target provider's tool-result message."""
    norm_provider = (provider or "").strip().lower()
    if norm_provider not in VALID_PROVIDERS:
        raise ValueError(
            f"Unsupported provider {provider!r}. Choose one of: {', '.join(VALID_PROVIDERS)}."
        )
    if not isinstance(call_id, str) or not call_id.strip():
        raise ValueError("call_id must be a non-empty string.")

    resolved_api = (api or DEFAULT_API_BY_PROVIDER[norm_provider]).strip().lower()
    allowed_apis = VALID_APIS_BY_PROVIDER[norm_provider]
    if resolved_api not in allowed_apis:
        raise ValueError(
            f"Unsupported api {api!r} for provider {norm_provider!r}. "
            f"Choose one of: {', '.join(allowed_apis)}."
        )

    serialized = json.dumps(result.get("data", {}))
    if norm_provider == "claude":
        return {
            "type": "tool_result",
            "tool_use_id": call_id.strip(),
            "content": serialized,
            "is_error": not bool(result.get("ok", False)),
        }
    if resolved_api == "chat":
        return {
            "role": "tool",
            "tool_call_id": call_id.strip(),
            "content": serialized,
        }
    return {
        "type": "function_call_output",
        "call_id": call_id.strip(),
        "output": serialized,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Export SEO Skills AI MCP tools for Claude, OpenAI/Codex, or xAI Grok."
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {SERVER_INFO['version']}")
    parser.add_argument(
        "--provider",
        choices=VALID_PROVIDERS,
        default="openai",
        help="Target LLM provider: claude, openai (default), or xai.",
    )
    parser.add_argument(
        "--api",
        default=None,
        help="Target API shape (claude: messages; openai/xai: responses or chat).",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Emit strict tool schemas (additionalProperties: false; nullable optional params for OpenAI).",
    )
    parser.add_argument(
        "--tools",
        default=None,
        help="Optional comma-separated subset of tool names to export.",
    )
    parser.add_argument(
        "--out",
        default=None,
        help="Optional output JSON path (restricted to SEOSKILLS_OUT_DIR / cwd).",
    )
    args = parser.parse_args(argv)

    tool_names = args.tools.split(",") if args.tools is not None else None
    try:
        tools = export_tools(
            provider=args.provider,
            api=args.api,
            strict=args.strict,
            tool_names=tool_names,
        )
        payload = json.dumps(tools, indent=2) + "\n"
        if args.out:
            out_path = prepare_output_file(args.out)
            out_path.write_text(payload, encoding="utf-8")
        else:
            sys.stdout.write(payload)
    except (ValueError, PermissionError) as exc:
        sys.stderr.write(f"Error: {exc}\n")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
