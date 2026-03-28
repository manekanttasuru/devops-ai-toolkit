"""
T2 — Terraform Drift Detector
Runs terraform plan in the current directory, parses output to identify
unexpected changes, classifies drift type, and uses AI to explain risk.
"""

import argparse
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from shared.llm_client import ask_groq

load_dotenv()

SYSTEM_PROMPT = """You are a senior platform engineer specializing in infrastructure drift analysis.
Given the Terraform plan output showing unexpected changes:
1. Explain what drifted and the likely cause
2. Classify each change as:
   - INTENTIONAL: safe to import or apply (someone changed it manually for a reason)
   - ACCIDENTAL: should be reverted (unintended manual change, possible incident)
   - CONCERNING: investigate before touching (could be a security incident or unauthorized access)
3. For each drifted resource provide:
   - What changed (old vs new value)
   - Risk level: LOW / MEDIUM / HIGH / CRITICAL
   - Exact terraform import command (if applicable) or revert steps
   - Investigation steps if concerning

Pay special attention to:
- Security group rule changes (port openings = CRITICAL)
- IAM policy changes (CRITICAL)
- Encryption setting changes (HIGH)
- Tag changes (usually LOW)
- Instance type changes (MEDIUM)
"""

DRIFT_PATTERNS = {
    "configuration": [
        r'instance_type\s*:', r'ami\s*:', r'instance_class\s*:',
        r'engine_version\s*:', r'allocated_storage\s*:',
    ],
    "tag": [r'tags\s*:', r'"Name"\s*:', r'"Environment"\s*:'],
    "security": [
        r'cidr_blocks\s*:', r'from_port\s*:', r'to_port\s*:',
        r'encrypted\s*:', r'storage_encrypted\s*:', r'policy\s*:',
        r'iam_instance_profile\s*:',
    ],
    "deletion": [r'# .* will be destroyed', r'# .* must be replaced'],
}


def run_terraform_plan() -> str:
    try:
        result = subprocess.run(
            ["terraform", "plan", "-no-color", "-refresh=true"],
            capture_output=True, text=True, timeout=300
        )
        return result.stdout + result.stderr
    except FileNotFoundError:
        print("[ERROR] terraform not found in PATH. Install from hashicorp.com/terraform")
        sys.exit(1)
    except subprocess.TimeoutExpired:
        print("[ERROR] terraform plan timed out.")
        sys.exit(1)


def classify_changes(plan_text: str) -> list[dict]:
    changes = []
    current_resource = None

    lines = plan_text.split("\n")
    for i, line in enumerate(lines):
        # Detect resource blocks with changes
        resource_match = re.search(
            r'# ([\w."\[\]0-9-]+) (will be|must be|has been) (updated|replaced|created|destroyed)',
            line
        )
        if resource_match:
            current_resource = resource_match.group(1)
            change_type = resource_match.group(3)
            drift_type = "deletion" if change_type in ("destroyed",) else "unknown"

            # Classify by content
            context = "\n".join(lines[i:min(i + 20, len(lines))])
            detected_type = "configuration"
            for dtype, patterns in DRIFT_PATTERNS.items():
                for pat in patterns:
                    if re.search(pat, context, re.IGNORECASE):
                        detected_type = dtype
                        break

            changes.append({
                "resource": current_resource,
                "change_action": change_type,
                "drift_type": detected_type,
                "context": context[:400],
            })

    return changes


def build_report(changes: list[dict], analysis: str, plan_text: str) -> str:
    has_changes = bool(changes) or "No changes" not in plan_text

    lines = [
        "# Terraform Drift Detection Report",
        f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}",
        "",
    ]

    if not changes and "No changes" in plan_text:
        lines.append("## Result: NO DRIFT DETECTED")
        lines.append("Infrastructure matches Terraform state perfectly.")
        return "\n".join(lines)

    lines.append(f"## Drifted Resources ({len(changes)} found)")
    for c in changes:
        lines.append(f"- `{c['resource']}` — {c['change_action']} [{c['drift_type']} drift]")

    lines += ["", "## AI Drift Analysis", "", analysis]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Terraform Drift Detector")
    parser.add_argument("--output", help="Save report (.md or .html)")
    args = parser.parse_args()

    print("[*] Terraform Drift Detector")
    print("[*] Running terraform plan to detect drift...\n")

    plan_text = run_terraform_plan()

    print("[1/2] Parsing plan output for drifted resources...")
    changes = classify_changes(plan_text)

    if not changes and "No changes" in plan_text:
        print("[OK] No drift detected. Infrastructure matches Terraform state.")
        return

    print(f"      Found {len(changes)} resource(s) with changes")

    print("[2/2] Running AI drift analysis...")
    analysis = ask_groq(SYSTEM_PROMPT, plan_text[:8000], max_tokens=2048)

    report = build_report(changes, analysis, plan_text)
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
