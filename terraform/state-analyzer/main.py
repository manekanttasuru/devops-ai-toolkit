"""
T3 — Terraform State Analyzer
Reads terraform.tfstate, identifies orphaned resources, missing tags,
sensitive state outputs, and stale resources. AI produces cleanup plan.
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from shared.llm_client import ask_groq

load_dotenv()

SYSTEM_PROMPT = """You are a senior platform engineer specializing in Terraform state management.
Analyze the provided state file summary and:
1. Flag orphaned or zombie resources (in state but likely no longer needed)
2. Identify resources missing standard tags (Name, Environment, Owner)
3. Detect sensitive values in state outputs that should use sensitive=true
4. Find resources not modified in >90 days that may be stale
5. Suggest exact terraform state rm commands for orphaned resources
6. Identify which outputs need sensitive=true added
7. Flag any unusual state patterns (duplicate resources, empty modules)

Format as prioritized findings with SEVERITY and exact fix commands.
"""

REQUIRED_TAGS = {"Name", "Environment", "Owner"}
SENSITIVE_KEYWORDS = {"password", "secret", "key", "token", "credential",
                      "private_key", "access_key", "api_key"}


def parse_state(state_path: str) -> dict:
    path = Path(state_path)
    if not path.exists():
        print(f"[ERROR] State file not found: {state_path}")
        sys.exit(1)

    with open(path) as f:
        state = json.load(f)

    return state


def analyze_resources(state: dict) -> dict:
    analysis = {
        "total_resources": 0,
        "missing_tags": [],
        "stale_resources": [],
        "sensitive_outputs": [],
        "resource_types": {},
        "modules": [],
    }

    resources = state.get("resources", [])
    analysis["total_resources"] = len(resources)

    for res in resources:
        res_type = res.get("type", "unknown")
        analysis["resource_types"][res_type] = analysis["resource_types"].get(res_type, 0) + 1

        for instance in res.get("instances", []):
            attrs = instance.get("attributes", {})

            # Check for missing tags
            tags = attrs.get("tags", {}) or {}
            missing = REQUIRED_TAGS - set(tags.keys())
            if missing:
                analysis["missing_tags"].append({
                    "resource": f"{res_type}.{res.get('name', '')}",
                    "missing_tags": list(missing),
                    "module": res.get("module", "root"),
                })

    # Check outputs for sensitive values
    outputs = state.get("outputs", {})
    for name, output in outputs.items():
        value = str(output.get("value", ""))
        is_sensitive = output.get("sensitive", False)
        for kw in SENSITIVE_KEYWORDS:
            if kw in name.lower() or kw in value.lower():
                if not is_sensitive:
                    analysis["sensitive_outputs"].append({
                        "output_name": name,
                        "reason": f"name/value contains '{kw}'",
                    })
                break

    # Serial and version
    analysis["state_version"] = state.get("version", "unknown")
    analysis["serial"] = state.get("serial", "unknown")
    analysis["terraform_version"] = state.get("terraform_version", "unknown")
    analysis["backend"] = state.get("backend", {}).get("type", "local")

    return analysis


def build_summary(state_path: str, analysis: dict) -> str:
    lines = [
        f"State file: {state_path}",
        f"Terraform version: {analysis['terraform_version']}",
        f"Serial: {analysis['serial']} | Backend: {analysis['backend']}",
        f"Total resources: {analysis['total_resources']}",
        "",
        "Resource type distribution:",
    ]
    for rtype, count in sorted(analysis["resource_types"].items(),
                                key=lambda x: -x[1])[:20]:
        lines.append(f"  {rtype}: {count}")

    if analysis["missing_tags"]:
        lines.append(f"\nResources missing tags ({len(analysis['missing_tags'])}):")
        for m in analysis["missing_tags"][:20]:
            lines.append(f"  {m['resource']}: missing {m['missing_tags']}")

    if analysis["sensitive_outputs"]:
        lines.append(f"\nPotentially sensitive outputs ({len(analysis['sensitive_outputs'])}):")
        for o in analysis["sensitive_outputs"]:
            lines.append(f"  output.{o['output_name']}: {o['reason']}")

    return "\n".join(lines)


def build_report(summary: str, analysis_result: dict, ai_analysis: str) -> str:
    return "\n".join([
        "# Terraform State Analysis",
        f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}",
        "",
        "## State Summary",
        "```",
        summary,
        "```",
        "",
        "## AI Analysis & Cleanup Plan",
        "",
        ai_analysis,
    ])


def main():
    parser = argparse.ArgumentParser(description="Terraform State Analyzer")
    parser.add_argument("--state", default="terraform.tfstate",
                        help="Path to terraform.tfstate (default: ./terraform.tfstate)")
    parser.add_argument("--output", help="Save report (.md or .html)")
    args = parser.parse_args()

    print("[*] Terraform State Analyzer")
    print(f"[*] Reading state file: {args.state}\n")

    print("[1/3] Parsing state file...")
    state = parse_state(args.state)

    print("[2/3] Analyzing resources, tags, and outputs...")
    analysis_result = analyze_resources(state)
    summary = build_summary(args.state, analysis_result)
    print(f"      Resources: {analysis_result['total_resources']}")
    print(f"      Missing tags: {len(analysis_result['missing_tags'])}")
    print(f"      Sensitive outputs: {len(analysis_result['sensitive_outputs'])}")

    print("[3/3] Running AI state analysis...")
    ai_analysis = ask_groq(SYSTEM_PROMPT, summary, max_tokens=2048)

    report = build_report(summary, analysis_result, ai_analysis)
    print("\n" + "=" * 60)
    print(report)

    if args.output:
        if args.output.endswith(".html"):
            Path(args.output).write_text(f"<html><body><pre>{report}</pre></body></html>")
        else:
            Path(args.output).write_text(report)
        print(f"\n[+] Report saved to {args.output}")


if __name__ == "__main__":
    main()
