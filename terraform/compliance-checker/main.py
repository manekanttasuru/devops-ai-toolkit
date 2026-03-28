"""
T4 — Terraform Compliance Checker
Reads all .tf files recursively and checks resources against
CIS, HIPAA, or SOC2 compliance frameworks.
"""

import argparse
import os
import re
import sys
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from shared.llm_client import ask_groq

load_dotenv()

SYSTEM_PROMPT = """You are a senior compliance engineer specializing in cloud infrastructure compliance.
Analyze the provided Terraform code against the specified compliance framework.

For each control:
1. Assess: PASS / FAIL / PARTIAL
2. If FAIL: explain exactly what is missing
3. Provide the specific Terraform resource block or variable addition to remediate

Be thorough and specific. Reference exact resource names from the code.
Group findings by control category.

At the end, provide a compliance score: X/Y controls passing.
"""

# Compliance control definitions per framework
FRAMEWORKS = {
    "cis": {
        "name": "CIS AWS Foundations Benchmark",
        "controls": [
            ("CIS-2.1", "S3 encryption enabled", r'server_side_encryption_configuration'),
            ("CIS-2.2", "S3 versioning enabled", r'versioning.*enabled\s*=\s*true'),
            ("CIS-2.3", "S3 public access blocked", r'block_public_acls\s*=\s*true'),
            ("CIS-3.1", "CloudTrail enabled", r'resource.*aws_cloudtrail'),
            ("CIS-3.2", "CloudTrail log validation", r'enable_log_file_validation\s*=\s*true'),
            ("CIS-4.1", "No SGs with 0.0.0.0/0 SSH", r'from_port.*22.*0\.0\.0\.0/0'),
            ("CIS-4.2", "No SGs with 0.0.0.0/0 RDP", r'from_port.*3389.*0\.0\.0\.0/0'),
            ("CIS-5.1", "VPC flow logs enabled", r'resource.*aws_flow_log'),
            ("CIS-5.2", "Default SG restricts traffic", r'aws_default_security_group'),
        ],
    },
    "hipaa": {
        "name": "HIPAA Security Rule",
        "controls": [
            ("HIPAA-164.312.a", "Access control - MFA on IAM users", r'aws_iam_virtual_mfa_device'),
            ("HIPAA-164.312.b", "Audit controls - CloudTrail", r'resource.*aws_cloudtrail'),
            ("HIPAA-164.312.c", "Integrity - S3 versioning", r'versioning.*enabled\s*=\s*true'),
            ("HIPAA-164.312.e.1", "Transmission security - TLS", r'ssl_policy|https_listener'),
            ("HIPAA-164.312.a.2.iv", "Encryption at rest - RDS", r'storage_encrypted\s*=\s*true'),
            ("HIPAA-164.312.a.2.iv.b", "Encryption at rest - EBS", r'encrypted\s*=\s*true'),
            ("HIPAA-164.312.a.2.iv.c", "Encryption at rest - S3", r'server_side_encryption_configuration'),
            ("HIPAA-164.308.a.5", "Access management - password policy", r'aws_iam_account_password_policy'),
        ],
    },
    "soc2": {
        "name": "SOC 2 Type II",
        "controls": [
            ("CC6.1", "Logical access controls - SG restrictions", r'aws_security_group'),
            ("CC6.2", "Authentication - MFA", r'aws_iam_virtual_mfa_device'),
            ("CC6.3", "Role-based access - IAM roles", r'resource.*aws_iam_role'),
            ("CC7.2", "Monitoring - CloudWatch alarms", r'resource.*aws_cloudwatch_metric_alarm'),
            ("CC7.3", "Incident response - SNS alerts", r'resource.*aws_sns_topic'),
            ("CC8.1", "Change management - versioning", r'versioning.*enabled\s*=\s*true'),
            ("A1.2", "Availability - multi-AZ", r'multi_az\s*=\s*true'),
            ("C1.1", "Confidentiality - encryption", r'storage_encrypted|encrypted\s*=\s*true'),
            ("C1.2", "Confidentiality - backups", r'backup_retention_period'),
        ],
    },
}


def read_tf_files(directory: str) -> str:
    """Read all .tf files recursively and concatenate."""
    tf_files = list(Path(directory).rglob("*.tf"))
    if not tf_files:
        print(f"[ERROR] No .tf files found in {directory}")
        sys.exit(1)

    print(f"      Found {len(tf_files)} .tf file(s):")
    all_content = []
    for f in tf_files:
        print(f"        {f}")
        content = f.read_text(errors="replace")
        all_content.append(f"### FILE: {f} ###\n{content}")

    return "\n\n".join(all_content)


def check_controls(tf_content: str, framework: str) -> list[dict]:
    """Quick pattern-based pre-check before AI analysis."""
    controls = FRAMEWORKS.get(framework, {}).get("controls", [])
    results = []
    for ctrl_id, description, pattern in controls:
        match = bool(re.search(pattern, tf_content, re.IGNORECASE | re.DOTALL))
        status = "LIKELY_PASS" if match else "LIKELY_FAIL"
        results.append({
            "id": ctrl_id,
            "description": description,
            "pattern_result": status,
        })
    return results


def build_report(framework: str, tf_summary: str, pre_checks: list[dict], analysis: str) -> str:
    fw_info = FRAMEWORKS.get(framework, {"name": framework})
    passing = sum(1 for c in pre_checks if c["pattern_result"] == "LIKELY_PASS")

    lines = [
        f"# Terraform Compliance Check — {fw_info['name']}",
        f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}",
        f"Framework: {framework.upper()}",
        "",
        f"## Pattern Pre-Check ({passing}/{len(pre_checks)} controls likely passing)",
        "",
    ]
    for c in pre_checks:
        icon = "✓" if c["pattern_result"] == "LIKELY_PASS" else "✗"
        lines.append(f"{icon} [{c['id']}] {c['description']}")

    lines += ["", "## AI Compliance Analysis", "", analysis]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Terraform Compliance Checker")
    parser.add_argument("--framework", choices=["cis", "hipaa", "soc2"], default="cis",
                        help="Compliance framework (default: cis)")
    parser.add_argument("--dir", default=".", help="Directory with .tf files (default: .)")
    parser.add_argument("--output", help="Save report (.md or .html)")
    args = parser.parse_args()

    framework_name = FRAMEWORKS.get(args.framework, {}).get("name", args.framework)
    print(f"[*] Terraform Compliance Checker — {framework_name}")
    print(f"[*] Scanning directory: {os.path.abspath(args.dir)}\n")

    print("[1/3] Reading Terraform files...")
    tf_content = read_tf_files(args.dir)
    print(f"      Total content: {len(tf_content)} characters")

    print(f"[2/3] Running pattern checks against {args.framework.upper()} controls...")
    pre_checks = check_controls(tf_content, args.framework)

    print("[3/3] Running AI compliance analysis...")
    prompt = (f"Framework: {framework_name}\n\n"
              f"TERRAFORM CODE:\n{tf_content[:8000]}")
    analysis = ask_groq(SYSTEM_PROMPT, prompt, max_tokens=2048)

    report = build_report(args.framework, tf_content, pre_checks, analysis)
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
