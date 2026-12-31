#!/usr/bin/env python3
"""
SEO Skills AI — Enterprise Parallel Multi-Agent Audit Runner
"""
import argparse
import os
import sys
import json

# Ensure parent directory is on sys.path for direct CLI execution
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from scripts.fetch_page import fetch_page
from scripts.parse_html import parse_html_content
from scripts.path_safety import prepare_output_file
from scripts.schema_validator import validate_schema_json

TOOL_VERSION = "1.5.0"
SARIF_SCHEMA_URI = "https://json.schemastore.org/sarif-2.1.0.json"

def run_full_audit(url: str) -> dict:
    page = fetch_page(url)
    if page.get("error") or page["status_code"] != 200:
        return {
            "url": url,
            "status": "FAILED",
            "error": page.get("error", f"HTTP {page['status_code']}"),
            "health_score": 0,
            "critical_issues": [f"Site unreachable or returned error: {page.get('error', page['status_code'])}"],
            "action_plan": ["Verify server configuration, DNS resolution, and SSL certificate."]
        }

    parsed = parse_html_content(page["html"], base_url=url)
    schema_results = [validate_schema_json(s) for s in parsed["schemas"]]

    # Enterprise Scoring Formula (0-100)
    tech_score = 100
    if not parsed["canonical"]:
        tech_score -= 15
    if page["is_redirected"]:
        tech_score -= 5
    if not page["security_headers"].get("csp"):
        tech_score -= 10
    if not page["security_headers"].get("hsts"):
        tech_score -= 5

    content_score = 100
    if parsed["word_count"] < 800:
        content_score -= 30
    if not parsed["h1"]:
        content_score -= 25
    if parsed["heading_hierarchy_errors"]:
        content_score -= 15
    if parsed["over_optimized_anchors"]:
        content_score -= 10

    schema_score = 100
    if not parsed["schemas"]:
        schema_score = 40
    else:
        has_deprecated = any(r["deprecated_warnings"] for r in schema_results)
        if has_deprecated:
            schema_score -= 30
        has_missing = any(r["missing_property_warnings"] for r in schema_results)
        if has_missing:
            schema_score -= 15

    geo_score = 70
    if parsed["citable_passages_count"] >= 2:
        geo_score += 20
    if parsed["has_large_image_preview"]:
        geo_score += 10

    overall_score = max(0, min(100, round(
        (tech_score * 0.30) + (content_score * 0.30) + (schema_score * 0.20) + (geo_score * 0.20)
    )))

    critical_issues = []
    if not parsed["h1"]:
        critical_issues.append("Missing primary H1 heading tag.")
    if parsed["word_count"] < 800:
        critical_issues.append(f"Thin body content ({parsed['word_count']} words). Minimum 800 words required.")
    if not parsed["canonical"]:
        critical_issues.append("Missing self-referencing canonical URL tag.")
    if not parsed["schemas"]:
        critical_issues.append("Zero JSON-LD structured data detected.")

    action_plan = []
    if not parsed["has_large_image_preview"]:
        action_plan.append("Add '<meta name=\"robots\" content=\"max-image-preview:large\">' to unlock Google Discover traffic.")
    if not parsed["schemas"]:
        action_plan.append("Embed unified 2026 Schema.org @graph with TechArticle, SoftwareApplication, and BreadcrumbList.")
    if parsed["heading_hierarchy_errors"]:
        action_plan.append(f"Fix heading sequence skips: {', '.join(parsed['heading_hierarchy_errors'])}.")
    if parsed["citable_passages_count"] < 2:
        action_plan.append("Structure core sections with 130–170 word self-contained answer passages for GEO AI citation.")

    return {
        "url": url,
        "final_url": page["final_url"],
        "status": "SUCCESS",
        "health_score": overall_score,
        "discipline_scores": {
            "technical": max(0, tech_score),
            "content_eeat": max(0, content_score),
            "schema_markup": max(0, schema_score),
            "geo_ai_search": max(0, geo_score)
        },
        "metrics": {
            "status_code": page["status_code"],
            "title": parsed.get("title") or "",
            "latency_ms": page["latency_ms"],
            "word_count": parsed["word_count"],
            "h1_count": len(parsed["h1"]),
            "h2_count": len(parsed["h2"]),
            "images_count": parsed["images_count"],
            "images_missing_alt": len(parsed["images_missing_alt"]),
            "schemas_detected": len(parsed["schemas"]),
            "citable_passages_detected": parsed["citable_passages_count"],
            "internal_links_count": parsed["internal_links_count"],
            "external_links_count": parsed["external_links_count"]
        },
        "critical_issues": critical_issues,
        "action_plan": action_plan
    }

def format_audit_markdown(result: dict) -> str:
    """Format a run_full_audit() dict as concise Markdown for CI summaries and PR comments."""
    url = result.get("url", "")
    status = result.get("status", "UNKNOWN")
    score = result.get("health_score", 0)
    lines = [
        f"# SEO Audit: {url}",
        "",
        f"- **Status:** `{status}`",
        f"- **Health Score:** **{score}/100**",
    ]
    if result.get("error"):
        lines.append(f"- **Error:** {result['error']}")

    scores = result.get("discipline_scores")
    if isinstance(scores, dict) and scores:
        lines.extend(
            [
                "",
                "## Discipline Scores",
                "",
                "| Discipline | Score |",
                "| :--- | :---: |",
                f"| Technical | {scores.get('technical', 0)}/100 |",
                f"| Content / E-E-A-T | {scores.get('content_eeat', 0)}/100 |",
                f"| Schema Markup | {scores.get('schema_markup', 0)}/100 |",
                f"| GEO / AI Search | {scores.get('geo_ai_search', 0)}/100 |",
            ]
        )

    metrics = result.get("metrics")
    if isinstance(metrics, dict):
        rows = [
            f"| {label} | {metrics[key]} |"
            for key, label in (
                ("status_code", "HTTP Status"),
                ("word_count", "Word Count"),
                ("schemas_detected", "Schemas Detected"),
                ("citable_passages_detected", "Citable Passages"),
            )
            if metrics.get(key) is not None
        ]
        if rows:
            lines.extend(["", "## Page Metrics", "", "| Metric | Value |", "| :--- | :---: |", *rows])

    critical = result.get("critical_issues") or []
    lines.extend(["", "## Critical Issues", ""])
    if critical:
        for issue in critical:
            lines.append(f"- {issue}")
    else:
        lines.append("- None")

    actions = result.get("action_plan") or []
    lines.extend(["", "## Action Plan", ""])
    if actions:
        for item in actions:
            lines.append(f"- {item}")
    else:
        lines.append("- None")

    return "\n".join(lines) + "\n"


def format_audit_sarif(result: dict) -> dict:
    """Format a run_full_audit() dict as SARIF v2.1.0 for GitHub Code Scanning."""
    target_uri = str(result.get("final_url") or result.get("url") or "https://example.com")
    rules = [
        {
            "id": "seo/critical-issue",
            "name": "SeoCriticalIssue",
            "shortDescription": {"text": "Critical SEO or indexability issue detected."},
            "defaultConfiguration": {"level": "error"},
        },
        {
            "id": "seo/action-plan",
            "name": "SeoActionPlan",
            "shortDescription": {"text": "Recommended SEO or GEO optimization."},
            "defaultConfiguration": {"level": "warning"},
        },
    ]

    sarif_results = []
    for issue in result.get("critical_issues") or []:
        sarif_results.append(
            {
                "ruleId": "seo/critical-issue",
                "level": "error",
                "message": {"text": str(issue)},
                "locations": [
                    {
                        "physicalLocation": {
                            "artifactLocation": {"uri": target_uri},
                        }
                    }
                ],
            }
        )
    for item in result.get("action_plan") or []:
        sarif_results.append(
            {
                "ruleId": "seo/action-plan",
                "level": "warning",
                "message": {"text": str(item)},
                "locations": [
                    {
                        "physicalLocation": {
                            "artifactLocation": {"uri": target_uri},
                        }
                    }
                ],
            }
        )

    return {
        "$schema": SARIF_SCHEMA_URI,
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "seoskillsai",
                        "version": TOOL_VERSION,
                        "informationUri": "https://github.com/onlineopti/seo-skills-ai",
                        "rules": rules,
                    }
                },
                "results": sarif_results,
            }
        ],
    }


def _validate_fail_below(raw: str) -> int:
    try:
        value = int(raw)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be an integer between 0 and 100") from exc
    if value < 0 or value > 100:
        raise argparse.ArgumentTypeError("must be between 0 and 100")
    return value


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run a deterministic SEO audit with JSON, Markdown, or SARIF output."
    )
    parser.add_argument("url", help="Public http(s) website URL to audit.")
    parser.add_argument(
        "--format",
        dest="output_format",
        choices=("json", "markdown", "sarif"),
        default="json",
        help="Output format: json (default), markdown, or sarif.",
    )
    parser.add_argument(
        "--fail-below",
        type=_validate_fail_below,
        default=None,
        help="Exit with code 2 if status != SUCCESS or health_score is below this threshold (0-100).",
    )
    parser.add_argument(
        "--out",
        default=None,
        help="Optional output file path (restricted to SEOSKILLS_OUT_DIR / cwd).",
    )
    args = parser.parse_args(argv)

    res = run_full_audit(args.url)
    if args.output_format == "markdown":
        rendered = format_audit_markdown(res)
    elif args.output_format == "sarif":
        rendered = json.dumps(format_audit_sarif(res), indent=2) + "\n"
    else:
        rendered = json.dumps(res, indent=2) + "\n"

    if args.out:
        try:
            out_path = prepare_output_file(args.out)
            out_path.write_text(rendered, encoding="utf-8")
        except PermissionError as exc:
            sys.stderr.write(f"Error: {exc}\n")
            return 1
    else:
        sys.stdout.write(rendered)

    if args.fail_below is not None:
        score = res.get("health_score", 0)
        if res.get("status") != "SUCCESS" or score < args.fail_below:
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
