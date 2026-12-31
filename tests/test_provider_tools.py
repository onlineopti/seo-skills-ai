import json
from pathlib import Path
import re

import pytest

from scripts.mcp_server import TOOLS
from scripts.provider_tools import (
    dispatch_tool_call,
    export_tools,
    format_tool_result,
    main,
)


EXPECTED_TOOL_NAMES = ["seo_audit", "seo_schema", "seo_drift", "seo_gsc", "seo_ga4"]
TOOL_NAME_RE = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")


def test_mcp_tool_annotations_and_cross_provider_invariants():
    assert [t["name"] for t in TOOLS] == EXPECTED_TOOL_NAMES
    for tool in TOOLS:
        assert TOOL_NAME_RE.match(tool["name"])
        assert isinstance(tool.get("description"), str) and tool["description"].strip()
        ann = tool.get("annotations")
        assert isinstance(ann, dict)
        assert isinstance(ann.get("readOnlyHint"), bool)
        assert ann.get("destructiveHint") is False
        assert isinstance(ann.get("openWorldHint"), bool)
        schema = tool["inputSchema"]
        assert schema["type"] == "object"
        for prop_name, prop_schema in schema.get("properties", {}).items():
            assert isinstance(prop_schema.get("description"), str) and prop_schema["description"].strip(), (
                f"Missing description on {tool['name']}.{prop_name}"
            )


def test_export_claude_messages_shape_and_strict():
    exported = export_tools(provider="claude")
    assert [t["name"] for t in exported] == EXPECTED_TOOL_NAMES
    for tool in exported:
        assert "input_schema" in tool
        assert "parameters" not in tool
        assert "type" not in tool
        assert tool["input_schema"]["type"] == "object"

    # Mutating exported schema must not mutate global mcp_server.TOOLS.
    exported[0]["input_schema"]["properties"]["extra"] = {"type": "string"}
    assert "extra" not in TOOLS[0]["inputSchema"]["properties"]

    strict_exported = export_tools(provider="claude", strict=True, tool_names=["seo_gsc"])
    assert len(strict_exported) == 1
    assert strict_exported[0]["strict"] is True
    assert strict_exported[0]["input_schema"]["additionalProperties"] is False
    assert strict_exported[0]["input_schema"]["required"] == ["site_url"]


def test_export_openai_responses_and_chat_strict_schemas():
    responses_strict = export_tools(provider="openai", api="responses", strict=True)
    assert [t["name"] for t in responses_strict] == EXPECTED_TOOL_NAMES
    by_name = {t["name"]: t for t in responses_strict}

    for tool in responses_strict:
        assert tool["type"] == "function"
        assert tool["strict"] is True
        params = tool["parameters"]
        assert params["additionalProperties"] is False
        assert set(params["required"]) == set(params["properties"].keys())

    # Optional fields become nullable in OpenAI strict mode; required fields remain non-null strings.
    assert by_name["seo_audit"]["parameters"]["properties"]["url"]["type"] == "string"
    assert by_name["seo_gsc"]["parameters"]["properties"]["site_url"]["type"] == "string"
    assert by_name["seo_gsc"]["parameters"]["properties"]["filter"]["type"] == ["string", "null"]
    assert by_name["seo_ga4"]["parameters"]["properties"]["property_id"]["type"] == ["string", "null"]

    chat_strict = export_tools(provider="openai", api="chat", strict=True, tool_names=["seo_schema"])
    assert len(chat_strict) == 1
    assert chat_strict[0]["type"] == "function"
    assert chat_strict[0]["function"]["name"] == "seo_schema"
    assert chat_strict[0]["function"]["strict"] is True
    assert chat_strict[0]["function"]["parameters"]["additionalProperties"] is False


def test_export_xai_responses_and_chat_shapes():
    xai_resp = export_tools(provider="xai", api="responses")
    assert [t["name"] for t in xai_resp] == EXPECTED_TOOL_NAMES
    assert all(t["type"] == "function" and "parameters" in t for t in xai_resp)

    xai_chat = export_tools(provider="xai", api="chat", tool_names=["seo_audit"])
    assert len(xai_chat) == 1
    assert xai_chat[0]["function"]["name"] == "seo_audit"


def test_export_rejects_invalid_provider_api_and_tool():
    with pytest.raises(ValueError, match="Unsupported provider"):
        export_tools(provider="unknown")
    with pytest.raises(ValueError, match="Unsupported api"):
        export_tools(provider="claude", api="chat")
    with pytest.raises(ValueError, match="Unknown tool"):
        export_tools(provider="openai", tool_names=["missing_tool"])


@pytest.mark.parametrize("provider", ["claude", "openai", "xai"])
@pytest.mark.parametrize("tools", ["", "   ", ", ,"])
def test_cli_empty_tools_selection_exports_nothing(provider, tools, capsys):
    assert main(["--provider", provider, "--tools", tools]) == 0
    captured = capsys.readouterr()
    assert json.loads(captured.out) == []
    assert captured.err == ""


def test_cli_tools_selection_ignores_blanks_and_keeps_order(capsys):
    assert main(["--tools", " seo_ga4 ,, seo_audit,"]) == 0
    assert [t["name"] for t in json.loads(capsys.readouterr().out)] == ["seo_ga4", "seo_audit"]

    assert main(["--tools", "seo_audit, missing_tool"]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("Error: Unknown tool name(s): missing_tool.")


@pytest.mark.parametrize(
    ("provider", "api", "choices"),
    [
        ("claude", "responses", "messages"),
        ("claude", "chat", "messages"),
        ("openai", "messages", "responses, chat"),
        ("xai", "messages", "responses, chat"),
        ("openai", "completions", "responses, chat"),
    ],
)
def test_invalid_api_is_rejected_everywhere(provider, api, choices, capsys):
    message = f"Unsupported api {api!r} for provider {provider!r}. Choose one of: {choices}."
    with pytest.raises(ValueError, match=re.escape(message)):
        export_tools(provider=provider, api=api)
    with pytest.raises(ValueError, match=re.escape(message)):
        format_tool_result(provider, "call_01", {"ok": True, "data": {}}, api=api)

    assert main(["--provider", provider, "--api", api]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == f"Error: {message}\n"


def test_dispatch_handles_strict_null_optional_args_and_blocks_ssrf(monkeypatch, tmp_path):
    # Ensure no local credentials are read during test.
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))

    # OpenAI strict mode passes explicit null for optional fields.
    ga4_res = dispatch_tool_call("seo_ga4", json.dumps({"property_id": None}))
    assert ga4_res["ok"] is True
    assert ga4_res["tool"] == "seo_ga4"
    assert ga4_res["data"]["status"] == "UNAVAILABLE"

    # SSRF protection must hold across every dispatched tool call.
    blocked = dispatch_tool_call("seo_audit", {"url": "http://169.254.169.254/latest/meta-data/"})
    assert blocked["ok"] is False
    assert "Security Alert" in json.dumps(blocked["data"])


def test_format_tool_result_for_all_three_providers():
    sample_ok = {"ok": True, "tool": "seo_schema", "data": {"valid_json": True}}
    sample_err = {"ok": False, "tool": "seo_audit", "data": {"error": "Security Alert"}}

    claude_ok = format_tool_result("claude", "toolu_01", sample_ok)
    assert claude_ok["type"] == "tool_result"
    assert claude_ok["tool_use_id"] == "toolu_01"
    assert claude_ok["is_error"] is False
    assert json.loads(claude_ok["content"]) == {"valid_json": True}

    claude_err = format_tool_result("claude", "toolu_02", sample_err)
    assert claude_err["is_error"] is True

    openai_resp = format_tool_result("openai", "call_01", sample_ok, api="responses")
    assert openai_resp == {
        "type": "function_call_output",
        "call_id": "call_01",
        "output": json.dumps({"valid_json": True}),
    }

    openai_chat = format_tool_result("openai", "call_02", sample_ok, api="chat")
    assert openai_chat == {
        "role": "tool",
        "tool_call_id": "call_02",
        "content": json.dumps({"valid_json": True}),
    }

    xai_resp = format_tool_result("xai", "call_03", sample_ok, api="responses")
    assert xai_resp["type"] == "function_call_output"
    assert xai_resp["call_id"] == "call_03"


def test_format_tool_result_rejects_bad_input_and_defaults_to_error():
    result = {"ok": True, "data": {"valid_json": True}}
    for provider in ("unknown", "", None):
        with pytest.raises(ValueError, match="Unsupported provider"):
            format_tool_result(provider, "call_01", result)
    for call_id in ("", "   ", None, 7):
        with pytest.raises(ValueError, match="call_id must be a non-empty string"):
            format_tool_result("openai", call_id, result)

    # A result without "ok" counts as an error, and one without "data" stays valid JSON.
    assert format_tool_result(" Claude ", " toolu_03 ", {}) == {
        "type": "tool_result",
        "tool_use_id": "toolu_03",
        "content": "{}",
        "is_error": True,
    }


def test_cli_export_and_path_safety(tmp_path, monkeypatch, capsys):
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    monkeypatch.setenv("SEOSKILLS_OUT_DIR", str(out_dir))

    rc = main(["--provider", "openai", "--api", "responses", "--strict", "--out", "openai.json"])
    assert rc == 0
    written = json.loads((out_dir / "openai.json").read_text(encoding="utf-8"))
    assert len(written) == 5
    assert all(item["strict"] is True for item in written)

    rc_claude = main(["--provider", "claude", "--tools", "seo_schema"])
    assert rc_claude == 0
    printed = json.loads(capsys.readouterr().out)
    assert len(printed) == 1
    assert "input_schema" in printed[0]

    outside = tmp_path / "escape.json"
    rc_escape = main(["--provider", "claude", "--out", str(outside)])
    assert rc_escape == 1
    assert "Security Alert" in capsys.readouterr().err
    assert not outside.exists()


def test_cli_mjs_wires_export_tools_and_mcp():
    cli_path = Path(__file__).resolve().parents[1] / "packages" / "cli" / "index.mjs"
    text = cli_path.read_text(encoding="utf-8")
    assert "export-tools" in text
    assert "provider_tools.py" in text
    assert "'mcp'" in text
    assert "mcp_server.py" in text
