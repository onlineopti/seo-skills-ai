#!/usr/bin/env python3
"""
SEO Skills AI — Model Context Protocol (MCP) Server (stdio + Streamable HTTP)

Network tools validate URLs with scripts/url_safety.py before fetching.
This server never auto-approves tools; host configs must not set autoApprove
for seo_audit / seo_drift. Patches are not applied from MCP.

Transports:
  - stdio (default): python scripts/mcp_server.py
  - Streamable HTTP: python scripts/mcp_server.py --http --host 127.0.0.1 --port 8765
    Binds to loopback by default and enforces Host/Origin DNS-rebinding checks.
"""
from __future__ import annotations

import argparse
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import sys
import threading
from typing import Any
from urllib.parse import urlparse
import uuid

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from scripts.full_audit import run_full_audit
from scripts.schema_validator import validate_schema_json
from scripts.drift_compare import compare_drift
from scripts.gsc_query import query_gsc
from scripts.ga4_report import fetch_ga4_organic_report
from scripts.url_safety import validate_url

PROTOCOL_VERSION = "2025-11-25"
SUPPORTED_PROTOCOL_VERSIONS = (
    "2025-11-25",
    "2025-06-18",
    "2025-03-26",
    "2024-11-05",
)
SERVER_INFO = {"name": "seoskillsai", "version": "1.5.0"}

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
MAX_HTTP_BODY_BYTES = 1_048_576
MAX_SESSIONS = 1_000

SKILLS_ROOT = (Path(__file__).resolve().parents[1] / "skills").resolve()
SKILL_URI_PREFIX = "seoskills://skills/"
SKILL_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")

PROMPTS = [
    {
        "name": "seo_full_audit",
        "description": "Run a full technical, E-E-A-T, schema, and GEO audit using the seo_audit tool.",
        "arguments": [
            {"name": "url", "description": "Public http(s) URL to audit", "required": True}
        ],
    },
    {
        "name": "seo_schema_review",
        "description": "Validate JSON-LD structured data for 2026 Schema.org compliance using seo_schema.",
        "arguments": [
            {"name": "schema_json", "description": "Raw JSON-LD string to validate", "required": True}
        ],
    },
    {
        "name": "seo_geo_citability",
        "description": "Evaluate 130-170 word passage citability and AI search readiness for a public URL.",
        "arguments": [
            {"name": "url", "description": "Public http(s) URL to evaluate", "required": True}
        ],
    },
    {
        "name": "seo_llms_txt",
        "description": "Review or plan llms.txt, llms-full.txt, and AI crawler directives for a public URL.",
        "arguments": [
            {"name": "url", "description": "Public http(s) site URL", "required": True}
        ],
    },
]

TOOLS = [
    {
        "name": "seo_audit",
        "description": "Run a full-site SEO audit. The URL must pass the network-target policy (public http/https only).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "Public http(s) website URL"}
            },
            "required": ["url"],
        },
        "annotations": {
            "title": "Full-Site SEO Audit",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": True,
        },
    },
    {
        "name": "seo_schema",
        "description": "Validate Schema.org JSON-LD structured data. Does not fetch URLs or write files.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "schema_json": {"type": "string", "description": "Raw JSON-LD string"}
            },
            "required": ["schema_json"],
        },
        "annotations": {
            "title": "JSON-LD Schema Validator",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        },
    },
    {
        "name": "seo_drift",
        "description": "Compare a live public URL against the local SQLite baseline. URL must pass the network-target policy.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "Public http(s) website URL"}
            },
            "required": ["url"],
        },
        "annotations": {
            "title": "On-Page SEO Drift Compare",
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": False,
            "openWorldHint": True,
        },
    },
    {
        "name": "seo_gsc",
        "description": "Google Search Console Search Analytics for a user-supplied site URL. Returns UNAVAILABLE until local OAuth credentials exist.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "site_url": {"type": "string", "description": "Search Console property URL (sc-domain: or https://)"},
                "filter": {"type": "string", "description": "all or striking-distance"},
            },
            "required": ["site_url"],
        },
        "annotations": {
            "title": "Google Search Console Query",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": True,
        },
    },
    {
        "name": "seo_ga4",
        "description": "GA4 Data API organic-search sessions. Returns UNAVAILABLE unless ga4_property_id is in local Google credentials.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "property_id": {"type": "string", "description": "Optional GA4 numeric property id override"}
            },
        },
        "annotations": {
            "title": "GA4 Organic Search Report",
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": True,
        },
    },
]


def _tool_error(req_id, message: str):
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "result": {
            "content": [{"type": "text", "text": json.dumps({"error": message}, indent=2)}],
            "isError": True,
        },
    }


def _tool_text(req_id, payload) -> dict:
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "result": {"content": [{"type": "text", "text": json.dumps(payload, indent=2)}]},
    }


def _require_public_url(args: dict) -> str:
    url = args.get("url")
    if not isinstance(url, str) or not url.strip():
        raise ValueError("url is required")
    validate_url(url.strip(), role="navigation")
    return url.strip()


def _extract_frontmatter_description(text: str) -> str:
    match = re.match(r"^---\r?\n([\s\S]*?)\r?\n---", text)
    if not match:
        return ""
    fm = match.group(1)
    desc_match = re.search(r"^description:\s*(.+)$", fm, re.MULTILINE)
    if not desc_match:
        return ""
    raw = desc_match.group(1).strip()
    if (raw.startswith('"') and raw.endswith('"')) or (raw.startswith("'") and raw.endswith("'")):
        return raw[1:-1].strip()
    return raw


def _list_skill_resources() -> list[dict[str, str]]:
    if not SKILLS_ROOT.exists():
        return []
    resources: list[dict[str, str]] = []
    for entry in sorted(SKILLS_ROOT.iterdir(), key=lambda p: p.name):
        if not entry.is_dir() or not SKILL_NAME_RE.match(entry.name):
            continue
        skill_file = (entry / "SKILL.md").resolve()
        try:
            skill_file.relative_to(SKILLS_ROOT)
        except ValueError:
            continue
        if not skill_file.is_file():
            continue
        desc = _extract_frontmatter_description(skill_file.read_text(encoding="utf-8", errors="replace"))
        resources.append(
            {
                "uri": f"{SKILL_URI_PREFIX}{entry.name}",
                "name": entry.name,
                "description": desc or f"Agent skill specification for {entry.name}",
                "mimeType": "text/markdown",
            }
        )
    return resources


def _read_skill_resource(uri: Any) -> dict[str, Any]:
    if not isinstance(uri, str) or not uri.startswith(SKILL_URI_PREFIX):
        raise ValueError(f"Unsupported resource URI: {uri!r}")
    skill_name = uri[len(SKILL_URI_PREFIX):]
    if not SKILL_NAME_RE.match(skill_name):
        raise ValueError(f"Invalid skill resource name: {skill_name!r}")
    target = (SKILLS_ROOT / skill_name / "SKILL.md").resolve()
    try:
        target.relative_to(SKILLS_ROOT)
    except ValueError as exc:
        raise ValueError(f"Invalid skill resource path: {uri!r}") from exc
    if not target.is_file():
        raise ValueError(f"Skill resource not found: {uri!r}")
    return {
        "contents": [
            {
                "uri": uri,
                "mimeType": "text/markdown",
                "text": target.read_text(encoding="utf-8", errors="replace"),
            }
        ]
    }


def _get_prompt_result(name: Any, args: dict[str, Any]) -> dict[str, Any]:
    if name == "seo_full_audit":
        url = args.get("url")
        if not isinstance(url, str) or not url.strip():
            raise ValueError("Missing required prompt argument: url")
        text = (
            f"Run the `seo_audit` tool on {url.strip()}, then read `seoskills://skills/seo-audit` "
            "if needed. Summarize discipline scores, critical issues, and a prioritized action plan "
            "with falsifiability checks."
        )
        desc = PROMPTS[0]["description"]
    elif name == "seo_schema_review":
        schema_json = args.get("schema_json")
        if not isinstance(schema_json, str) or not schema_json.strip():
            raise ValueError("Missing required prompt argument: schema_json")
        text = (
            "Call `seo_schema` with the following JSON-LD payload and flag any deprecated types "
            f"or missing required 2026 Schema.org properties:\n\n```json\n{schema_json.strip()}\n```"
        )
        desc = PROMPTS[1]["description"]
    elif name == "seo_geo_citability":
        url = args.get("url")
        if not isinstance(url, str) or not url.strip():
            raise ValueError("Missing required prompt argument: url")
        text = (
            f"Call `seo_audit` on {url.strip()} and consult `seoskills://skills/seo-geo`. Evaluate "
            "130-170 word self-contained answer passages, entity attribution density, and AI overview "
            "citability improvements."
        )
        desc = PROMPTS[2]["description"]
    elif name == "seo_llms_txt":
        url = args.get("url")
        if not isinstance(url, str) or not url.strip():
            raise ValueError("Missing required prompt argument: url")
        text = (
            f"Consult `seoskills://skills/seo-llms-txt` and `seoskills://skills/seo-robots-ai`, "
            f"then audit {url.strip()} using `seo_audit`. Propose an `llms.txt` outline and explicit "
            "AI crawler policies for GPTBot, ClaudeBot, and Google-Extended."
        )
        desc = PROMPTS[3]["description"]
    else:
        raise ValueError(f"Unknown prompt: {name!r}")

    return {
        "description": desc,
        "messages": [
            {
                "role": "user",
                "content": {"type": "text", "text": text},
            }
        ],
    }


def handle_request(req):
    if not isinstance(req, dict):
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}}

    method = req.get("method")
    req_id = req.get("id")

    if method == "initialize":
        params = req.get("params") if isinstance(req.get("params"), dict) else {}
        requested_ver = params.get("protocolVersion")
        negotiated = requested_ver if requested_ver in SUPPORTED_PROTOCOL_VERSIONS else PROTOCOL_VERSION
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": negotiated,
                "capabilities": {
                    "tools": {"listChanged": False},
                    "resources": {"subscribe": False, "listChanged": False},
                    "prompts": {"listChanged": False},
                },
                "serverInfo": SERVER_INFO,
            },
        }
    if method == "notifications/initialized":
        return None
    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}
    if method == "resources/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"resources": _list_skill_resources()}}
    if method == "resources/read":
        params = req.get("params") if isinstance(req.get("params"), dict) else {}
        try:
            return {"jsonrpc": "2.0", "id": req_id, "result": _read_skill_resource(params.get("uri"))}
        except ValueError as exc:
            return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32602, "message": str(exc)}}
    if method == "prompts/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"prompts": PROMPTS}}
    if method == "prompts/get":
        params = req.get("params") if isinstance(req.get("params"), dict) else {}
        prompt_args = params.get("arguments")
        if not isinstance(prompt_args, dict):
            prompt_args = {}
        try:
            return {"jsonrpc": "2.0", "id": req_id, "result": _get_prompt_result(params.get("name"), prompt_args)}
        except ValueError as exc:
            return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32602, "message": str(exc)}}
    if method == "tools/call":
        params = req.get("params") if isinstance(req.get("params"), dict) else {}
        tool_name = params.get("name")
        args = params.get("arguments")
        if not isinstance(args, dict):
            args = {}

        try:
            if tool_name == "seo_audit":
                url = _require_public_url(args)
                return _tool_text(req_id, run_full_audit(url))
            if tool_name == "seo_schema":
                schema_json = args.get("schema_json")
                return _tool_text(req_id, validate_schema_json(schema_json))
            if tool_name == "seo_drift":
                url = _require_public_url(args)
                return _tool_text(req_id, compare_drift(url))
            if tool_name == "seo_gsc":
                site_url = args.get("site_url") or args.get("url")
                if not isinstance(site_url, str) or not site_url.strip():
                    raise ValueError("site_url is required")
                filter_val = args.get("filter")
                filter_type = filter_val.strip() if isinstance(filter_val, str) and filter_val.strip() else "striking-distance"
                return _tool_text(req_id, query_gsc(site_url.strip(), filter_type=filter_type))
            if tool_name == "seo_ga4":
                pid = args.get("property_id")
                cleaned_pid = pid.strip() if isinstance(pid, str) and pid.strip() else None
                return _tool_text(req_id, fetch_ga4_organic_report(cleaned_pid))
        except (ValueError, PermissionError) as exc:
            return _tool_error(req_id, str(exc))

        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": "Method not found"}}

    if req_id is None and isinstance(method, str) and method.startswith("notifications/"):
        return None

    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": "Method not found"}}


def _extract_host_without_port(host_header: str) -> str:
    raw = (host_header or "").strip().lower()
    if not raw:
        return ""
    if raw.startswith("["):
        end = raw.find("]")
        return raw[1:end] if end != -1 else raw
    if ":" in raw:
        return raw.rsplit(":", 1)[0]
    return raw


def _is_loopback_host(host: str) -> bool:
    normalized = (host or "").strip().lower().strip("[]")
    return normalized in LOOPBACK_HOSTS


def _allowed_origins() -> set[str]:
    raw = os.environ.get("SEOSKILLS_MCP_ALLOWED_ORIGINS", "").strip()
    if not raw:
        return set()
    return {entry.strip().rstrip("/").lower() for entry in raw.split(",") if entry.strip()}


def _is_allowed_origin(origin: str | None) -> bool:
    if not origin:
        return True
    cleaned = origin.strip().rstrip("/")
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https"):
        return False
    hostname = (parsed.hostname or "").lower()
    if _is_loopback_host(hostname):
        return True
    return cleaned.lower() in _allowed_origins()


class _McpHttpServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(
        self,
        server_address: tuple[str, int],
        handler_cls: type[BaseHTTPRequestHandler],
        *,
        mcp_path: str,
        allow_non_loopback: bool,
    ) -> None:
        self.mcp_path = mcp_path
        self.allow_non_loopback = allow_non_loopback
        self._sessions_lock = threading.Lock()
        self._sessions: OrderedDict[str, bool] = OrderedDict()
        super().__init__(server_address, handler_cls)

    def create_session(self) -> str:
        session_id = uuid.uuid4().hex
        with self._sessions_lock:
            self._sessions[session_id] = True
            while len(self._sessions) > MAX_SESSIONS:
                self._sessions.popitem(last=False)
        return session_id

    def has_session(self, session_id: str) -> bool:
        with self._sessions_lock:
            return session_id in self._sessions

    def delete_session(self, session_id: str) -> bool:
        with self._sessions_lock:
            return self._sessions.pop(session_id, None) is not None


class _McpHttpRequestHandler(BaseHTTPRequestHandler):
    server: _McpHttpServer

    def log_message(self, format: str, *args: Any) -> None:
        if os.environ.get("SEOSKILLS_MCP_LOG", "").strip().lower() in ("1", "true", "yes"):
            sys.stderr.write(f"[mcp-http] {format % args}\n")

    def _route_path(self) -> str:
        parsed = urlparse(self.path)
        p = parsed.path or "/"
        if len(p) > 1:
            p = p.rstrip("/")
        return p

    def _send_json(self, status: int, payload: dict[str, Any], headers: dict[str, str] | None = None) -> None:
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        if headers:
            for k, v in headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(raw)

    def _send_empty(self, status: int, headers: dict[str, str] | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Length", "0")
        self.send_header("Cache-Control", "no-store")
        if headers:
            for k, v in headers.items():
                self.send_header(k, v)
        self.end_headers()

    def _validate_host_and_origin(self) -> bool:
        if not self.server.allow_non_loopback:
            host_header = self.headers.get("Host", "")
            host_only = _extract_host_without_port(host_header)
            if not _is_loopback_host(host_only):
                self._send_json(403, {"error": "Security Alert: Host header must be loopback."})
                return False

        origin = self.headers.get("Origin")
        if not _is_allowed_origin(origin):
            self._send_json(403, {"error": "Security Alert: Origin header is not allowed."})
            return False
        return True

    def do_GET(self) -> None:
        if not self._validate_host_and_origin():
            return
        route = self._route_path()
        if route == "/healthz":
            self._send_json(
                200,
                {
                    "status": "ok",
                    "transport": "streamable-http",
                    "server": SERVER_INFO,
                    "protocolVersion": PROTOCOL_VERSION,
                    "tools": len(TOOLS),
                    "resources": len(_list_skill_resources()),
                    "prompts": len(PROMPTS),
                },
            )
            return
        if route == self.server.mcp_path:
            self._send_json(
                405,
                {"error": "Method Not Allowed: use POST for JSON-RPC requests or DELETE to close a session."},
                headers={"Allow": "POST, DELETE"},
            )
            return
        self._send_json(404, {"error": "Not Found"})

    def do_DELETE(self) -> None:
        if not self._validate_host_and_origin():
            return
        if self._route_path() != self.server.mcp_path:
            self._send_json(404, {"error": "Not Found"})
            return
        session_id = (self.headers.get("Mcp-Session-Id") or "").strip()
        if not session_id:
            self._send_json(400, {"error": "Missing Mcp-Session-Id header."})
            return
        self.server.delete_session(session_id)
        self._send_empty(204)

    def do_POST(self) -> None:
        if not self._validate_host_and_origin():
            return
        if self._route_path() != self.server.mcp_path:
            self._send_json(404, {"error": "Not Found"})
            return

        content_length_raw = self.headers.get("Content-Length")
        if content_length_raw is None:
            self._send_json(411, {"error": "Content-Length header is required."})
            return
        try:
            content_length = int(content_length_raw)
        except ValueError:
            self._send_json(400, {"error": "Invalid Content-Length header."})
            return
        if content_length < 0:
            self._send_json(400, {"error": "Invalid Content-Length header."})
            return
        if content_length > MAX_HTTP_BODY_BYTES:
            self._send_json(413, {"error": f"Request body exceeds {MAX_HTTP_BODY_BYTES} bytes."})
            return

        raw_body = self.rfile.read(content_length)
        try:
            req = json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            self._send_json(
                400,
                {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {exc}"}},
            )
            return

        if not isinstance(req, dict):
            self._send_json(
                400,
                {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}},
            )
            return

        method = req.get("method")
        incoming_session = (self.headers.get("Mcp-Session-Id") or "").strip()
        if method != "initialize" and incoming_session and not self.server.has_session(incoming_session):
            self._send_json(404, {"error": "Unknown or expired Mcp-Session-Id."})
            return

        resp = handle_request(req)
        extra_headers: dict[str, str] = {}
        if method == "initialize" and isinstance(resp, dict) and "result" in resp:
            extra_headers["Mcp-Session-Id"] = self.server.create_session()
        elif incoming_session:
            extra_headers["Mcp-Session-Id"] = incoming_session

        if resp is None:
            self._send_empty(202, headers=extra_headers)
            return
        self._send_json(200, resp, headers=extra_headers)


def create_http_server(
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
    path: str = "/mcp",
    allow_non_loopback: bool = False,
) -> _McpHttpServer:
    """Create a stdlib Streamable HTTP MCP server bound to loopback by default."""
    cleaned_host = (host or "127.0.0.1").strip()
    if not _is_loopback_host(cleaned_host) and not allow_non_loopback:
        raise PermissionError(
            f"Security Alert: Refusing to bind MCP HTTP server to non-loopback host {cleaned_host!r}. "
            "Bind to 127.0.0.1 (default) or pass --allow-non-loopback behind a TLS/auth reverse proxy."
        )
    normalized_path = "/" + (path or "/mcp").strip().strip("/")
    return _McpHttpServer(
        (cleaned_host, int(port)),
        _McpHttpRequestHandler,
        mcp_path=normalized_path,
        allow_non_loopback=allow_non_loopback,
    )


def run_http_server(
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
    path: str = "/mcp",
    allow_non_loopback: bool = False,
) -> None:
    server = create_http_server(
        host=host,
        port=port,
        path=path,
        allow_non_loopback=allow_non_loopback,
    )
    bound_host, bound_port = server.server_address[:2]
    sys.stderr.write(
        f"[seoskillsai MCP] Streamable HTTP listening on http://{bound_host}:{bound_port}{server.mcp_path} "
        f"(health: http://{bound_host}:{bound_port}/healthz)\n"
    )
    sys.stderr.flush()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def run_mcp_server():
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            req = json.loads(line.strip())
            resp = handle_request(req)
            if resp is None:
                continue
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
        except Exception as e:
            err_resp = {"jsonrpc": "2.0", "error": {"code": -32700, "message": str(e)}}
            sys.stdout.write(json.dumps(err_resp) + "\n")
            sys.stdout.flush()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="SEO Skills AI MCP Server (stdio by default, or Streamable HTTP with --http)."
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {SERVER_INFO['version']}")
    parser.add_argument(
        "--http",
        action="store_true",
        help="Run Streamable HTTP MCP transport instead of stdio JSON-RPC.",
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Bind host for --http mode (default: 127.0.0.1).",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8765,
        help="Bind port for --http mode (default: 8765).",
    )
    parser.add_argument(
        "--path",
        default="/mcp",
        help="HTTP endpoint path for --http mode (default: /mcp).",
    )
    parser.add_argument(
        "--allow-non-loopback",
        action="store_true",
        help="Explicitly allow binding --http to a non-loopback address (use behind a TLS/auth proxy).",
    )
    args = parser.parse_args(argv)

    if args.http:
        try:
            run_http_server(
                host=args.host,
                port=args.port,
                path=args.path,
                allow_non_loopback=args.allow_non_loopback,
            )
        except PermissionError as exc:
            sys.stderr.write(f"Error: {exc}\n")
            return 1
        return 0

    run_mcp_server()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
