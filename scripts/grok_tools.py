#!/usr/bin/env python3
"""
SEO Skills AI — Grok / xAI Function-Calling Exporter & Safe Dispatcher.

Exports the local MCP server's tool definitions (scripts/mcp_server.py:TOOLS)
in xAI Responses API or legacy Chat Completions function-tool JSON format,
and dispatches returned tool calls through scripts.mcp_server.handle_request()
so SSRF protection (url_safety.py) and honest UNAVAILABLE responses remain active.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import sys
from typing import Any

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from scripts.mcp_server import TOOLS, handle_request
from scripts.path_safety import prepare_output_file

VALID_APIS = ("responses", "chat")


def export_grok_tools(
    api: str = "responses",
    tool_names: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Export SEO Skills AI tools as xAI function-calling JSON definitions.

    Args:
        api: Either ``"responses"`` (default flat shape for ``client.responses.create``)
            or ``"chat"`` (legacy Chat Completions nested ``{"type": "function", "function": ...}``).
        tool_names: Optional subset of tool names to include.
    """
    if api not in VALID_APIS:
        raise ValueError(f"Unsupported api {api!r}. Choose one of: {', '.join(VALID_APIS)}.")

    available = {tool["name"]: tool for tool in TOOLS}
    if tool_names is not None:
        cleaned = [name.strip() for name in tool_names if name.strip()]
        unknown = [name for name in cleaned if name not in available]
        if unknown:
            raise ValueError(
                f"Unknown tool name(s): {', '.join(unknown)}. "
                f"Available: {', '.join(available.keys())}."
            )
        selected = [available[name] for name in cleaned]
    else:
        selected = list(TOOLS)

    exported: list[dict[str, Any]] = []
    for tool in selected:
        definition: dict[str, Any] = {
            "name": tool["name"],
            "description": tool.get("description", ""),
            "parameters": copy.deepcopy(tool["inputSchema"]),
        }
        if api == "chat":
            exported.append({"type": "function", "function": definition})
        else:
            exported.append({"type": "function", **definition})
    return exported


def dispatch_grok_tool_call(
    name: str,
    arguments: dict[str, Any] | str | None,
) -> dict[str, Any]:
    """Execute a Grok/xAI function call safely through mcp_server.handle_request().

    Inherits scripts/url_safety.py SSRF checks and honest UNAVAILABLE responses
    for unconfigured Google credentials.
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

    resp = handle_request(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": name.strip(), "arguments": parsed_args},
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Export SEO Skills AI MCP tools as Grok/xAI function-calling JSON."
    )
    parser.add_argument(
        "--api",
        choices=VALID_APIS,
        default="responses",
        help="Target xAI tool schema format: responses (default) or chat.",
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
        tools = export_grok_tools(api=args.api, tool_names=tool_names)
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
