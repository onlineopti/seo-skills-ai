import json

from scripts.full_audit import (
    format_audit_markdown,
    format_audit_sarif,
    main,
)


SAMPLE_RESULT = {
    "url": "https://example.com",
    "final_url": "https://example.com/",
    "status": "SUCCESS",
    "health_score": 68,
    "discipline_scores": {
        "technical": 85,
        "content_eeat": 70,
        "schema_markup": 40,
        "geo_ai_search": 70,
    },
    "metrics": {
        "status_code": 200,
        "title": "Example",
        "latency_ms": 120,
        "word_count": 400,
        "h1_count": 1,
        "h2_count": 2,
        "images_count": 1,
        "images_missing_alt": 0,
        "schemas_detected": 0,
        "citable_passages_detected": 0,
        "internal_links_count": 1,
        "external_links_count": 1,
    },
    "critical_issues": ["Zero JSON-LD structured data detected."],
    "action_plan": ["Add max-image-preview:large meta robots directive."],
}


def test_format_audit_markdown():
    md = format_audit_markdown(SAMPLE_RESULT)
    assert "# SEO Audit: https://example.com" in md
    assert "**68/100**" in md
    assert "| Technical | 85/100 |" in md
    assert "Zero JSON-LD structured data detected." in md
    assert "Add max-image-preview:large meta robots directive." in md


def test_format_audit_markdown_metrics_table():
    md = format_audit_markdown(SAMPLE_RESULT)
    assert (
        "| GEO / AI Search | 70/100 |\n\n"
        "## Page Metrics\n\n"
        "| Metric | Value |\n"
        "| :--- | :---: |\n"
        "| HTTP Status | 200 |\n"
        "| Word Count | 400 |\n"
        "| Schemas Detected | 0 |\n"
        "| Citable Passages | 0 |\n\n"
        "## Critical Issues\n"
    ) in md

    # A failed audit has no metrics, and a missing value has no row.
    for metrics in (None, {}, "n/a", {"title": "Example", "word_count": None}):
        assert "## Page Metrics" not in format_audit_markdown({**SAMPLE_RESULT, "metrics": metrics})
    without = {key: value for key, value in SAMPLE_RESULT.items() if key != "metrics"}
    assert "## Page Metrics" not in format_audit_markdown(without)
    partial = format_audit_markdown({**SAMPLE_RESULT, "metrics": {"status_code": 404}})
    assert "| HTTP Status | 404 |\n\n## Critical Issues" in partial
    assert "Word Count" not in partial


def test_format_audit_sarif_v210():
    sarif = format_audit_sarif(SAMPLE_RESULT)
    assert sarif["version"] == "2.1.0"
    assert sarif["$schema"].endswith("sarif-2.1.0.json")
    run = sarif["runs"][0]
    assert run["tool"]["driver"]["name"] == "seoskillsai"
    assert run["tool"]["driver"]["version"] == "1.5.0"
    results = run["results"]
    assert len(results) == 2
    assert results[0]["ruleId"] == "seo/critical-issue"
    assert results[0]["level"] == "error"
    assert results[1]["ruleId"] == "seo/action-plan"
    assert results[1]["level"] == "warning"
    assert results[0]["locations"][0]["physicalLocation"]["artifactLocation"]["uri"] == "https://example.com/"


def test_cli_formats_fail_below_and_path_safety(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr("scripts.full_audit.run_full_audit", lambda url: SAMPLE_RESULT)

    # Default JSON output exits 0 when --fail-below is omitted.
    assert main(["https://example.com"]) == 0
    assert json.loads(capsys.readouterr().out)["health_score"] == 68

    # --fail-below returns exit 2 when score is lower, 0 when met.
    assert main(["https://example.com", "--format", "markdown", "--fail-below", "70"]) == 2
    assert "Health Score:" in capsys.readouterr().out
    assert main(["https://example.com", "--format", "json", "--fail-below", "68"]) == 0
    capsys.readouterr()

    # --out writes valid SARIF inside SEOSKILLS_OUT_DIR.
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    monkeypatch.setenv("SEOSKILLS_OUT_DIR", str(out_dir))
    assert main(["https://example.com", "--format", "sarif", "--out", "audit.sarif"]) == 0
    written = json.loads((out_dir / "audit.sarif").read_text(encoding="utf-8"))
    assert written["version"] == "2.1.0"

    # --out blocks path escape outside SEOSKILLS_OUT_DIR.
    outside = tmp_path / "escape.sarif"
    assert main(["https://example.com", "--format", "sarif", "--out", str(outside)]) == 1
    assert "Security Alert" in capsys.readouterr().err
    assert not outside.exists()
