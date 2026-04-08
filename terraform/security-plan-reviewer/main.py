"""
T1 — Terraform Security Plan Reviewer
Parses terraform plan output for security misconfigurations,
hardcoded secrets, encryption gaps, and deletion protection issues.
"""

import argparse
import json
import logging
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from shared.llm_client import ask_groq

load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s",
                    datefmt="%H:%M:%S")
log = logging.getLogger(__name__)

BOLD = "\033[1m"; RED = "\033[91m"; YELLOW = "\033[93m"; GREEN = "\033[92m"
CYAN = "\033[96m"; RESET = "\033[0m"

SEVERITY_ORDER = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}
SEVERITY_COLORS = {"CRITICAL": RED, "HIGH": RED, "MEDIUM": YELLOW, "LOW": GREEN}

SYSTEM_PROMPT = """You are a senior cloud security engineer specializing in Terraform IaC security.
Analyze the provided Terraform plan and findings. For each issue:
1. Rate CRITICAL / HIGH / MEDIUM / LOW
2. Name the exact resource and attribute
3. Explain the risk in plain language
4. Provide the exact corrected Terraform HCL block

Use the pre-detected findings as input but add your own analysis too.
Format each finding with SEVERITY, RESOURCE, RISK, and HCL FIX sections.
"""

SECRET_PATTERNS = [
    (r'password\s*=\s*"[^"]{4,}"', "HARDCODED_PASSWORD", "CRITICAL"),
    (r'secret\s*=\s*"[^"]{4,}"', "HARDCODED_SECRET", "CRITICAL"),
    (r'api_key\s*=\s*"[^"]{4,}"', "HARDCODED_API_KEY", "CRITICAL"),
    (r'private_key\s*=\s*"-----BEGIN', "HARDCODED_PRIVATE_KEY", "CRITICAL"),
    (r'access_key\s*=\s*"AKIA[A-Z0-9]{16}"', "HARDCODED_AWS_KEY", "CRITICAL"),
    (r'token\s*=\s*"[^"]{8,}"', "HARDCODED_TOKEN", "HIGH"),
]

SECURITY_PATTERNS = [
    (r'cidr_blocks\s*=\s*\["0\.0\.0\.0/0"\]', "OPEN_CIDR_INGRESS", "HIGH"),
    (r'ipv6_cidr_blocks\s*=\s*\["::/0"\]', "OPEN_IPV6_CIDR", "HIGH"),
    (r'acl\s*=\s*"public-read[^"]*"', "S3_PUBLIC_ACL", "CRITICAL"),
    (r'storage_encrypted\s*=\s*false', "RDS_NO_ENCRYPT", "HIGH"),
    (r'\bencrypted\s*=\s*false', "EBS_NO_ENCRYPT", "MEDIUM"),
    (r'"Action":\s*"\*"', "IAM_WILDCARD_ACTION", "CRITICAL"),
    (r'"Resource":\s*"\*"', "IAM_WILDCARD_RESOURCE", "HIGH"),
    (r'publicly_accessible\s*=\s*true', "RDS_PUBLIC", "CRITICAL"),
    (r'skip_final_snapshot\s*=\s*true', "NO_FINAL_SNAPSHOT", "MEDIUM"),
    (r'deletion_protection\s*=\s*false', "DELETION_PROTECTION_OFF", "MEDIUM"),
    (r'enable_deletion_protection\s*=\s*false', "LB_DELETION_PROTECTION_OFF", "MEDIUM"),
    (r'multi_az\s*=\s*false', "RDS_NO_MULTI_AZ", "LOW"),
    (r'protocol\s*=\s*"-1"', "ALL_PROTOCOL_SG", "MEDIUM"),
    (r'from_port\s*=\s*0[^-9].*to_port\s*=\s*0', "ALL_PORTS_OPEN", "HIGH"),
    (r'versioning\s*\{[^}]*enabled\s*=\s*false', "S3_NO_VERSIONING", "LOW"),
    (r'server_side_encryption_configuration', None, None),  # absence check handled separately
]

TOTAL_CHECKS = len(SECRET_PATTERNS) + len([p for p in SECURITY_PATTERNS if p[1]])


def check_terraform_binary() -> bool:
    try:
        subprocess.run(["terraform", "version"], capture_output=True, timeout=10)
        return True
    except FileNotFoundError:
        print(f"\n{RED}[ERROR] terraform not found in PATH.{RESET}")
        print("  Install: https://developer.hashicorp.com/terraform/downloads")
        print("  Or: brew install terraform")
        return False


def run_terraform_plan() -> str:
    log.info("Running terraform plan...")
    try:
        r = subprocess.run(["terraform", "plan", "-no-color"],
                           capture_output=True, text=True, timeout=300)
        return r.stdout + r.stderr
    except subprocess.TimeoutExpired:
        log.error("terraform plan timed out")
        sys.exit(1)


def parse_plan(plan_text: str) -> list[dict]:
    findings = []
    lines = plan_text.split("\n")

    for i, line in enumerate(lines):
        # Secret patterns
        for pattern, issue_type, severity in SECRET_PATTERNS:
            if re.search(pattern, line, re.IGNORECASE):
                ctx_start = max(0, i - 5)
                ctx = "\n".join(lines[ctx_start:i + 2])
                res_m = re.search(r'resource "(\w+)" "(\w+)"', ctx)
                resource = f"{res_m.group(1)}.{res_m.group(2)}" if res_m else "unknown"
                findings.append({
                    "type": issue_type, "severity": severity,
                    "resource": resource, "line": line.strip()[:120],
                })

        # Security patterns
        for pattern, issue_type, severity in SECURITY_PATTERNS:
            if issue_type is None:
                continue
            if re.search(pattern, line, re.IGNORECASE):
                ctx_start = max(0, i - 10)
                ctx = "\n".join(lines[ctx_start:i + 3])
                res_m = re.search(r'resource "(\w+)" "(\w+)"', ctx)
                resource = f"{res_m.group(1)}.{res_m.group(2)}" if res_m else "unknown"
                findings.append({
                    "type": issue_type, "severity": severity,
                    "resource": resource, "line": line.strip()[:120],
                })

    # Absence check: S3 without encryption block
    if "aws_s3_bucket" in plan_text and "server_side_encryption_configuration" not in plan_text:
        findings.append({
            "type": "S3_NO_ENCRYPTION", "severity": "HIGH",
            "resource": "aws_s3_bucket (one or more)",
            "line": "No server_side_encryption_configuration block found",
        })

    return findings


def filter_by_severity(findings: list[dict], min_severity: str | None) -> list[dict]:
    if not min_severity:
        return findings
    threshold = SEVERITY_ORDER.get(min_severity.upper(), 3)
    return [f for f in findings if SEVERITY_ORDER.get(f["severity"], 3) <= threshold]


def print_pass_fail_table(findings: list[dict], total_checks: int):
    counts = {"CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0}
    for f in findings:
        counts[f["severity"]] = counts.get(f["severity"], 0) + 1

    issues = len(findings)
    passed = total_checks - issues
    pct = max(0, int((passed / total_checks) * 100)) if total_checks else 0

    color = GREEN if pct >= 80 else YELLOW if pct >= 50 else RED
    print(f"\n{BOLD}  SECURITY SCAN RESULTS{RESET}")
    print(f"  {'─' * 40}")
    print(f"  Total checks run:  {total_checks}")
    print(f"  Issues found:      {issues}")
    print(f"  Clean checks:      {passed}")
    print(f"  Score:             {color}{pct}%{RESET}")
    print(f"  {'─' * 40}")
    for sev, count in counts.items():
        if count:
            c = SEVERITY_COLORS[sev]
            print(f"  {c}{sev:<10}{RESET}  {'█' * count} {count}")
    print()


def main():
    start = time.time()
    parser = argparse.ArgumentParser(description="Terraform Security Plan Reviewer")
    parser.add_argument("--plan", help="Path to terraform plan output (text)")
    parser.add_argument("--severity", choices=["CRITICAL", "HIGH", "MEDIUM", "LOW"],
                        help="Filter output to this severity and above")
    parser.add_argument("--format", choices=["text", "json"], default="text")
    parser.add_argument("--output", help="Save report (.md or .html)")
    args = parser.parse_args()

    print(f"\n{BOLD}[*] Terraform Security Plan Reviewer{RESET}\n")

    if not check_terraform_binary() and not args.plan:
        sys.exit(1)

    if args.plan:
        p = Path(args.plan)
        if not p.exists():
            log.error("Plan file not found: %s", args.plan)
            sys.exit(1)
        plan_text = p.read_text()
        log.info("Loaded plan from %s (%d chars)", args.plan, len(plan_text))
    else:
        plan_text = run_terraform_plan()

    log.info("Parsing plan for security issues...")
    findings = parse_plan(plan_text)
    findings = filter_by_severity(findings, args.severity)
    findings.sort(key=lambda x: SEVERITY_ORDER.get(x["severity"], 3))

    if args.format == "json":
        print(json.dumps({"findings": findings, "total": len(findings)}, indent=2))
        return

    log.info("Running AI security analysis on %d finding(s)...", len(findings))
    finding_text = "\n".join(
        f"[{f['severity']}] {f['type']} in {f['resource']}: {f['line']}"
        for f in findings
    )
    analysis = ask_groq(SYSTEM_PROMPT, f"PLAN EXCERPT:\n{plan_text[:5000]}\n\nPRE-DETECTED:\n{finding_text}",
                        max_tokens=2048)

    elapsed = time.time() - start
    report = "\n".join([
        "# Terraform Security Plan Review",
        f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}",
        f"Analysis time: {elapsed:.1f}s",
        "", f"## Pre-Detected Issues ({len(findings)})",
        *[f"- [{f['severity']}] {f['type']} in `{f['resource']}`" for f in findings],
        "", "## AI Security Analysis", "", analysis,
    ])

    print("\n" + "=" * 60)
    print(report)
    print_pass_fail_table(findings, TOTAL_CHECKS)
    log.info("Analysis completed in %.1fs", elapsed)

    if args.output:
        if args.output.endswith(".html"):
            Path(args.output).write_text(f"<html><body><pre>{report}</pre></body></html>")
        else:
            Path(args.output).write_text(report)
        log.info("Report saved to %s", args.output)


if __name__ == "__main__":
    main()
