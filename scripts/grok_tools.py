#!/usr/bin/env python3
"""
SEO Skills AI — Grok / xAI Function-Calling Exporter & Safe Dispatcher.

Thin, backwards-compatible xAI wrapper around scripts/provider_tools.py.
Exports scripts/mcp_server.py:TOOLS in xAI Responses API or legacy Chat Completions
format and dispatches returned tool calls through scripts.mcp_server.handle_request()
so SSRF protection (url_safety.py) and honest UNAVAILABLE responses remain active.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from scripts.path_safety import prepare_output_file
from scripts.provider_tools import dispatch_tool_call, export_tools

VALID_APIS = ("responses", "chat")


def export_grok_tools(
    api: str = "responses",
    tool_names: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Export SEO Skills AI tools as xAI function-calling JSON definitions."""
    if api not in VALID_APIS:
        raise ValueError(f"Unsupported api {api!r}. Choose one of: {', '.join(VALID_APIS)}.")
    return export_tools(provider="xai", api=api, tool_names=tool_names)


def dispatch_grok_tool_call(
    name: str,
    arguments: dict[str, Any] | str | None,
) -> dict[str, Any]:
    """Execute a Grok/xAI function call safely through mcp_server.handle_request()."""
    return dispatch_tool_call(name, arguments)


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
