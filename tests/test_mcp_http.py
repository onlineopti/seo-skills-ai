import http.client
import json
import threading

import pytest

from scripts.mcp_server import (
    MAX_HTTP_BODY_BYTES,
    PROTOCOL_VERSION,
    SERVER_INFO,
    create_http_server,
    main,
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


def test_version_flag_prints_version_and_exits(capsys):
    with pytest.raises(SystemExit) as exit_info:
        main(["--version"])
    assert exit_info.value.code == 0
    assert capsys.readouterr().out.split()[-1] == SERVER_INFO["version"]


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


def test_mcp_resources_and_prompts_handle_request_and_http(mcp_http_endpoint):
    from scripts.mcp_server import handle_request

    host, port = mcp_http_endpoint

    # Capabilities expose tools, resources, and prompts.
    init = handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    caps = init["result"]["capabilities"]
    assert "tools" in caps and "resources" in caps and "prompts" in caps

    # resources/list returns all 27 skill resources via handle_request and HTTP.
    res_list = handle_request({"jsonrpc": "2.0", "id": 2, "method": "resources/list"})
    resources = res_list["result"]["resources"]
    assert len(resources) == 27
    assert all(r["uri"].startswith("seoskills://skills/") and r["mimeType"] == "text/markdown" for r in resources)

    list_body = json.dumps({"jsonrpc": "2.0", "id": 20, "method": "resources/list"}).encode("utf-8")
    status, _, raw = _request(host, port, "POST", "/mcp", body=list_body)
    assert status == 200
    assert len(json.loads(raw.decode("utf-8"))["result"]["resources"]) == 27

    # resources/read serves valid skill markdown and blocks traversal/unknown URIs.
    read_body = json.dumps(
        {
            "jsonrpc": "2.0",
            "id": 21,
            "method": "resources/read",
            "params": {"uri": "seoskills://skills/seo-audit"},
        }
    ).encode("utf-8")
    status, _, raw = _request(host, port, "POST", "/mcp", body=read_body)
    assert status == 200
    contents = json.loads(raw.decode("utf-8"))["result"]["contents"]
    assert len(contents) == 1
    assert contents[0]["uri"] == "seoskills://skills/seo-audit"
    assert "name:" in contents[0]["text"]

    for bad_uri in (
        "seoskills://skills/../README.md",
        "seoskills://skills/does-not-exist",
        "file:///etc/passwd",
    ):
        err_resp = handle_request(
            {"jsonrpc": "2.0", "id": 3, "method": "resources/read", "params": {"uri": bad_uri}}
        )
        assert err_resp["error"]["code"] == -32602

    # prompts/list returns 4 prompts; prompts/get validates required args.
    prompts_body = json.dumps({"jsonrpc": "2.0", "id": 30, "method": "prompts/list"}).encode("utf-8")
    status, _, raw = _request(host, port, "POST", "/mcp", body=prompts_body)
    assert status == 200
    prompts = json.loads(raw.decode("utf-8"))["result"]["prompts"]
    assert [p["name"] for p in prompts] == [
        "seo_full_audit",
        "seo_schema_review",
        "seo_geo_citability",
        "seo_llms_txt",
    ]

    get_body = json.dumps(
        {
            "jsonrpc": "2.0",
            "id": 31,
            "method": "prompts/get",
            "params": {"name": "seo_full_audit", "arguments": {"url": "https://example.com"}},
        }
    ).encode("utf-8")
    status, _, raw = _request(host, port, "POST", "/mcp", body=get_body)
    assert status == 200
    prompt_res = json.loads(raw.decode("utf-8"))["result"]
    assert "https://example.com" in prompt_res["messages"][0]["content"]["text"]

    missing_arg = handle_request(
        {"jsonrpc": "2.0", "id": 4, "method": "prompts/get", "params": {"name": "seo_full_audit", "arguments": {}}}
    )
    assert missing_arg["error"]["code"] == -32602

    unknown_prompt = handle_request(
        {"jsonrpc": "2.0", "id": 5, "method": "prompts/get", "params": {"name": "nope", "arguments": {}}}
    )
    assert unknown_prompt["error"]["code"] == -32602

    # /healthz reports resources and prompts counts alongside tools.
    status, _, raw = _request(host, port, "GET", "/healthz")
    assert status == 200
    health = json.loads(raw.decode("utf-8"))
    assert health["tools"] == 5
    assert health["resources"] == 27
    assert health["prompts"] == 4
