import http.client
import json
import threading

import pytest

from scripts.mcp_server import (
    MAX_HTTP_BODY_BYTES,
    PROTOCOL_VERSION,
    create_http_server,
)


@pytest.fixture()
def mcp_http_endpoint():
    server = create_http_server(host="127.0.0.1", port=0, path="/mcp")
    host, port = server.server_address[:2]
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    try:
        yield host, port
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def _request(host: str, port: int, method: str, path: str, body: bytes | None = None, headers: dict[str, str] | None = None):
    conn = http.client.HTTPConnection(host, port, timeout=5)
    try:
        hdrs = dict(headers or {})
        if body is not None:
            hdrs.setdefault("Content-Type", "application/json")
            hdrs.setdefault("Content-Length", str(len(body)))
        conn.request(method, path, body=body, headers=hdrs)
        resp = conn.getresponse()
        raw = resp.read()
        return resp.status, dict(resp.getheaders()), raw
    finally:
        conn.close()


def _header_ci(headers: dict[str, str], key: str) -> str | None:
    target = key.lower()
    for k, v in headers.items():
        if k.lower() == target:
            return v
    return None


def test_refuses_non_loopback_bind_without_explicit_opt_in():
    with pytest.raises(PermissionError, match="Security Alert"):
        create_http_server(host="0.0.0.0", port=0)


def test_healthz_and_method_not_allowed(mcp_http_endpoint):
    host, port = mcp_http_endpoint
    status, _, raw = _request(host, port, "GET", "/healthz")
    assert status == 200
    data = json.loads(raw.decode("utf-8"))
    assert data["status"] == "ok"
    assert data["transport"] == "streamable-http"
    assert data["protocolVersion"] == PROTOCOL_VERSION
    assert data["tools"] == 5

    status_get_mcp, hdrs_get_mcp, _ = _request(host, port, "GET", "/mcp")
    assert status_get_mcp == 405
    assert "POST" in (_header_ci(hdrs_get_mcp, "Allow") or "")


def test_streamable_http_session_lifecycle_and_ssrf_guard(mcp_http_endpoint):
    host, port = mcp_http_endpoint

    # 1. Initialize creates session and negotiates protocol version.
    init_body = json.dumps(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": PROTOCOL_VERSION, "capabilities": {}},
        }
    ).encode("utf-8")
    status, headers, raw = _request(host, port, "POST", "/mcp", body=init_body)
    assert status == 200
    session_id = _header_ci(headers, "Mcp-Session-Id")
    assert session_id
    init_json = json.loads(raw.decode("utf-8"))
    assert init_json["result"]["protocolVersion"] == PROTOCOL_VERSION
    assert init_json["result"]["serverInfo"]["name"] == "seoskillsai"

    # 2. notifications/initialized returns 202 Accepted.
    notif_body = json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}).encode("utf-8")
    status, _, raw = _request(
        host, port, "POST", "/mcp", body=notif_body, headers={"Mcp-Session-Id": session_id}
    )
    assert status == 202
    assert raw == b""

    # 3. tools/list returns all 5 tools with annotations.
    list_body = json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}).encode("utf-8")
    status, _, raw = _request(
        host, port, "POST", "/mcp", body=list_body, headers={"Mcp-Session-Id": session_id}
    )
    assert status == 200
    tools = json.loads(raw.decode("utf-8"))["result"]["tools"]
    assert len(tools) == 5
    assert all("annotations" in t for t in tools)

    # 4. tools/call seo_schema succeeds cleanly.
    schema_ld = json.dumps({"@context": "https://schema.org", "@type": "TechArticle", "headline": "Test"})
    call_body = json.dumps(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "seo_schema", "arguments": {"schema_json": schema_ld}},
        }
    ).encode("utf-8")
    status, _, raw = _request(
        host, port, "POST", "/mcp", body=call_body, headers={"Mcp-Session-Id": session_id}
    )
    assert status == 200
    call_json = json.loads(raw.decode("utf-8"))
    assert call_json["result"].get("isError") is not True
    payload = json.loads(call_json["result"]["content"][0]["text"])
    assert payload["valid_json"] is True

    # 5. tools/call seo_audit blocks private/loopback URLs over HTTP too.
    ssrf_body = json.dumps(
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "seo_audit", "arguments": {"url": "http://127.0.0.1/"}},
        }
    ).encode("utf-8")
    status, _, raw = _request(
        host, port, "POST", "/mcp", body=ssrf_body, headers={"Mcp-Session-Id": session_id}
    )
    assert status == 200
    ssrf_json = json.loads(raw.decode("utf-8"))
    assert ssrf_json["result"]["isError"] is True
    assert "Security Alert" in ssrf_json["result"]["content"][0]["text"]

    # 6. DELETE tears down the session; reusing it returns 404.
    status, _, _ = _request(host, port, "DELETE", "/mcp", headers={"Mcp-Session-Id": session_id})
    assert status == 204
    status, _, _ = _request(
        host, port, "POST", "/mcp", body=list_body, headers={"Mcp-Session-Id": session_id}
    )
    assert status == 404


def test_http_security_blocks_bad_origin_dns_rebinding_and_oversized_body(mcp_http_endpoint):
    host, port = mcp_http_endpoint
    ping_body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}).encode("utf-8")

    # Cross-origin browser request blocked.
    status, _, raw = _request(
        host, port, "POST", "/mcp", body=ping_body, headers={"Origin": "https://evil.example"}
    )
    assert status == 403
    assert "Origin" in raw.decode("utf-8")

    # Loopback browser origin permitted.
    status, _, _ = _request(
        host, port, "POST", "/mcp", body=ping_body, headers={"Origin": "http://localhost:3000"}
    )
    assert status == 200

    # DNS-rebinding Host header blocked on loopback server.
    status, _, raw = _request(
        host, port, "POST", "/mcp", body=ping_body, headers={"Host": "rebind.example:8765"}
    )
    assert status == 403
    assert "Host" in raw.decode("utf-8")

    # Oversized body rejected before full read.
    status, _, _ = _request(
        host,
        port,
        "POST",
        "/mcp",
        body=b"{}",
        headers={"Content-Length": str(MAX_HTTP_BODY_BYTES + 1)},
    )
    assert status == 413
