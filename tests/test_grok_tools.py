import json
from pathlib import Path

import pytest

from scripts.grok_tools import dispatch_grok_tool_call, export_grok_tools, main
from scripts.mcp_server import TOOLS


EXPECTED_TOOL_NAMES = ["seo_audit", "seo_schema", "seo_drift", "seo_gsc", "seo_ga4"]


def test_export_responses_shape_and_non_mutation():
    exported = export_grok_tools(api="responses")
    assert [t["name"] for t in exported] == EXPECTED_TOOL_NAMES
    for tool in exported:
        assert tool["type"] == "function"
        assert isinstance(tool["description"], str) and tool["description"]
        assert tool["parameters"]["type"] == "object"

    # Mutating returned schema must not mutate global mcp_server.TOOLS.
    exported[0]["parameters"]["properties"]["extra"] = {"type": "string"}
    assert "extra" not in TOOLS[0]["inputSchema"]["properties"]


def test_export_chat_shape_and_subsetting():
    exported = export_grok_tools(api="chat", tool_names=["seo_schema", "seo_audit"])
    assert len(exported) == 2
    assert exported[0]["type"] == "function"
    assert exported[0]["function"]["name"] == "seo_schema"
    assert exported[1]["function"]["name"] == "seo_audit"
    assert "name" not in exported[0]


def test_export_rejects_invalid_api_and_unknown_tool():
    with pytest.raises(ValueError, match="Unsupported api"):
        export_grok_tools(api="invalid")
    with pytest.raises(ValueError, match="Unknown tool"):
        export_grok_tools(api="responses", tool_names=["does_not_exist"])


def test_dispatch_seo_schema_valid_and_deprecated():
    valid_ld = json.dumps(
        {
            "@context": "https://schema.org",
            "@type": "TechArticle",
            "headline": "SEO Skills AI Grok Guide",
        }
    )
    ok_res = dispatch_grok_tool_call("seo_schema", json.dumps({"schema_json": valid_ld}))
    assert ok_res["ok"] is True
    assert ok_res["tool"] == "seo_schema"
    assert ok_res["data"]["valid_json"] is True
    assert ok_res["data"]["deprecated_warnings"] == []

    deprecated_ld = json.dumps(
        {
            "@context": "https://schema.org",
            "@type": "SpecialAnnouncement",
            "name": "Deprecated sample",
        }
    )
    dep_res = dispatch_grok_tool_call("seo_schema", {"schema_json": deprecated_ld})
    assert dep_res["ok"] is True
    assert len(dep_res["data"]["deprecated_warnings"]) >= 1


def test_dispatch_rejects_bad_arguments_and_blocks_ssrf():
    with pytest.raises(ValueError, match="valid JSON"):
        dispatch_grok_tool_call("seo_schema", "{not-json")
    with pytest.raises(ValueError, match="object"):
        dispatch_grok_tool_call("seo_schema", "[]")

    blocked = dispatch_grok_tool_call("seo_audit", {"url": "http://127.0.0.1/"})
    assert blocked["ok"] is False
    assert "Security Alert" in json.dumps(blocked["data"])


def test_cli_out_respects_path_safety(tmp_path, monkeypatch, capsys):
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    monkeypatch.setenv("SEOSKILLS_OUT_DIR", str(out_dir))

    code = main(["--api", "responses", "--tools", "seo_schema", "--out", "tools.json"])
    assert code == 0
    written = json.loads((out_dir / "tools.json").read_text(encoding="utf-8"))
    assert len(written) == 1
    assert written[0]["name"] == "seo_schema"

    outside = tmp_path / "escape.json"
    escape_code = main(["--out", str(outside)])
    assert escape_code == 1
    err = capsys.readouterr().err
    assert "Security Alert" in err
    assert not outside.exists()


def test_cli_mjs_wires_grok_tools():
    cli_path = Path(__file__).resolve().parents[1] / "packages" / "cli" / "index.mjs"
    text = cli_path.read_text(encoding="utf-8")
    assert "grok-tools" in text
    assert "grok_tools.py" in text
