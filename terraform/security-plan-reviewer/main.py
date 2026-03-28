"""
T1 — Terraform Security Plan Reviewer
Parses terraform plan output for security misconfigurations and
uses AI to rate each finding with exact HCL fixes.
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

SYSTEM_PROMPT = """You are a senior cloud security engineer specializing in Terraform IaC security.
Analyze the provided Terraform plan output and find security issues:

For each finding:
1. Rate CRITICAL / HIGH / MEDIUM / LOW
2. Name the exact resource and attribute
3. Explain the risk in plain language
4. Provide the exact corrected Terraform HCL block

Look specifically for:
- Security groups with 0.0.0.0/0 ingress on any port
- S3 buckets without encryption, versioning, or with public ACLs
- RDS instances without encryption (storage_encrypted = false)
- IAM policies with wildcard actions or resources
- Missing encryption for EBS volumes, S3, RDS
- Public subnets with direct internet access for sensitive resources
- Security group rules with from_port=0, to_port=0, protocol="-1" (all traffic)
- Lambda functions with overly permissive execution roles

Format each finding clearly with SEVERITY, RESOURCE, RISK, and HCL FIX sections.
"""

# Patterns that indicate security issues in plan text
SECURITY_PATTERNS = [
    (r'cidr_blocks\s*=\s*\["0\.0\.0\.0/0"\]', "OPEN_CIDR", "HIGH"),
    (r'ipv6_cidr_blocks\s*=\s*\["::/0"\]', "OPEN_IPV6_CIDR", "HIGH"),
    (r'acl\s*=\s*"public-read"', "S3_PUBLIC_ACL", "CRITICAL"),
    (r'acl\s*=\s*"public-read-write"', "S3_PUBLIC_WRITE", "CRITICAL"),
    (r'storage_encrypted\s*=\s*false', "RDS_NO_ENCRYPT", "HIGH"),
    (r'encrypted\s*=\s*false', "EBS_NO_ENCRYPT", "MEDIUM"),
    (r'"Action":\s*"\*"', "IAM_WILDCARD_ACTION", "CRITICAL"),
    (r'"Resource":\s*"\*"', "IAM_WILDCARD_RESOURCE", "HIGH"),
    (r'from_port\s*=\s*0.*to_port\s*=\s*0', "ALL_PORTS_OPEN", "HIGH"),
    (r'protocol\s*=\s*"-1"', "ALL_PROTOCOL", "MEDIUM"),
    (r'deletion_protection\s*=\s*false', "NO_DELETION_PROTECTION", "MEDIUM"),
    (r'publicly_accessible\s*=\s*true', "RDS_PUBLIC", "CRITICAL"),
    (r'skip_final_snapshot\s*=\s*true', "NO_FINAL_SNAPSHOT", "MEDIUM"),
    (r'versioning.*enabled.*false', "S3_NO_VERSIONING", "LOW"),
]


def run_terraform_plan() -> str:
    print("[*] Running terraform plan...")
    try:
        result = subprocess.run(
            ["terraform", "plan", "-no-color"],
            capture_output=True, text=True, timeout=300
        )
        return result.stdout + result.stderr
    except FileNotFoundError:
        print("[ERROR] terraform not found in PATH.")
        print("  Install from https://developer.hashicorp.com/terraform/downloads")
        sys.exit(1)
    except subprocess.TimeoutExpired:
        print("[ERROR] terraform plan timed out after 5 minutes.")
        sys.exit(1)


def parse_plan(plan_text: str) -> list[dict]:
    findings = []
    lines = plan_text.split("\n")

    for i, line in enumerate(lines):
        for pattern, issue_type, default_severity in SECURITY_PATTERNS:
            if re.search(pattern, line, re.IGNORECASE):
                # Get context (resource block above this line)
                context_start = max(0, i - 10)
                context = "\n".join(lines[context_start:i + 3])
                resource_match = re.search(r'resource "(\w+)" "(\w+)"', context)
                resource_name = (f"{resource_match.group(1)}.{resource_match.group(2)}"
                                 if resource_match else "unknown")
                findings.append({
                    "type": issue_type,
                    "severity": default_severity,
                    "resource": resource_name,
                    "line": line.strip(),
                    "context": context[:500],
                })
    return findings


def build_report(plan_text: str, findings: list[dict], analysis: str) -> str:
    finding_summary = "\n".join(
        f"- [{f['severity']}] {f['type']} in {f['resource']}"
        for f in findings
    )
    return "\n".join([
        "# Terraform Security Plan Review",
        f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}",
        "",
        f"## Detected Issues ({len(findings)} patterns matched)",
        finding_summary or "No patterns matched",
        "",
        "## AI Security Analysis",
        "",
        analysis,
    ])


def main():
    parser = argparse.ArgumentParser(description="Terraform Security Plan Reviewer")
    parser.add_argument("--plan", help="Path to terraform plan output file (text)")
    parser.add_argument("--output", help="Save report (.md or .html)")
    args = parser.parse_args()

    print("[*] Terraform Security Plan Reviewer\n")

    if args.plan:
        plan_file = Path(args.plan)
        if not plan_file.exists():
            print(f"[ERROR] Plan file not found: {args.plan}")
            sys.exit(1)
        plan_text = plan_file.read_text()
        print(f"[+] Loaded plan from {args.plan} ({len(plan_text)} chars)")
    else:
        plan_text = run_terraform_plan()

    print("[1/2] Parsing plan for security patterns...")
    findings = parse_plan(plan_text)
    print(f"      Found {len(findings)} potential security issues")

    print("[2/2] Running AI security analysis...")
    # Send plan text (truncated) to AI
    analysis = ask_groq(SYSTEM_PROMPT, plan_text[:8000], max_tokens=2048)

    report = build_report(plan_text, findings, analysis)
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
