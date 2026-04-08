"""
T4 — Terraform Compliance Checker
Checks .tf files against CIS, HIPAA, or SOC2 with full control references,
compliance score, and remediation HCL.
"""

import argparse
import logging
import os
import re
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

SYSTEM_PROMPT = """You are a senior compliance engineer specializing in cloud infrastructure.
Analyze the Terraform code against the specified compliance framework.

For each control:
1. Status: PASS / FAIL / PARTIAL
2. Control ID and title (already provided in findings)
3. What is missing for FAILs
4. Exact Terraform resource block or variable to remediate

Group by control category. At the end provide:
COMPLIANCE SCORE: X/Y controls passing (Z%)
"""

FRAMEWORKS = {
    "cis": {
        "name": "CIS AWS Foundations Benchmark v1.4",
        "controls": [
            # id, title, pattern, category
            ("CIS-2.1.1", "S3 versioning enabled", r'versioning\s*\{[^}]*enabled\s*=\s*true', "Storage"),
            ("CIS-2.1.2", "S3 server-side encryption", r'server_side_encryption_configuration', "Storage"),
            ("CIS-2.1.3", "S3 public access blocked", r'block_public_acls\s*=\s*true', "Storage"),
            ("CIS-2.2.1", "EBS volume encryption", r'encrypted\s*=\s*true', "Storage"),
            ("CIS-3.1", "CloudTrail enabled in all regions", r'resource.*aws_cloudtrail', "Logging"),
            ("CIS-3.2", "CloudTrail log file validation", r'enable_log_file_validation\s*=\s*true', "Logging"),
            ("CIS-3.3", "CloudTrail logs to S3 with access logging", r'aws_s3_bucket_logging', "Logging"),
            ("CIS-3.7", "CloudTrail logs to CloudWatch", r'cloud_watch_logs_group_arn', "Logging"),
            ("CIS-4.1", "No unrestricted SSH (port 22)", r'from_port.*22.*cidr.*0\.0\.0\.0/0', "Networking"),
            ("CIS-4.2", "No unrestricted RDP (port 3389)", r'from_port.*3389.*cidr.*0\.0\.0\.0/0', "Networking"),
            ("CIS-5.1", "VPC flow logs enabled", r'resource.*aws_flow_log', "Networking"),
            ("CIS-5.2", "Default security group restricts all", r'aws_default_security_group', "Networking"),
            ("CIS-1.5", "IAM password policy minimum length", r'minimum_password_length', "IAM"),
            ("CIS-1.8", "IAM password requires uppercase", r'require_uppercase_characters.*true', "IAM"),
            ("CIS-1.14", "MFA enabled for root account", r'aws_iam_virtual_mfa_device', "IAM"),
        ],
    },
    "hipaa": {
        "name": "HIPAA Security Rule (45 CFR Part 164)",
        "controls": [
            ("HIPAA-164.308.a.1", "Risk analysis implemented — CloudTrail", r'resource.*aws_cloudtrail', "Administrative"),
            ("HIPAA-164.308.a.5", "Password policy enforced", r'aws_iam_account_password_policy', "Administrative"),
            ("HIPAA-164.310.d.1", "Audit controls — CloudWatch log group", r'resource.*aws_cloudwatch_log_group', "Physical"),
            ("HIPAA-164.312.a.1", "Access control — IAM roles", r'resource.*aws_iam_role', "Technical"),
            ("HIPAA-164.312.a.2.iv", "Encryption at rest — RDS", r'storage_encrypted\s*=\s*true', "Technical"),
            ("HIPAA-164.312.a.2.iv.b", "Encryption at rest — EBS", r'encrypted\s*=\s*true', "Technical"),
            ("HIPAA-164.312.a.2.iv.c", "Encryption at rest — S3", r'server_side_encryption_configuration', "Technical"),
            ("HIPAA-164.312.b", "Audit controls — log retention", r'retention_in_days', "Technical"),
            ("HIPAA-164.312.c.1", "Integrity — S3 versioning", r'versioning\s*\{[^}]*enabled\s*=\s*true', "Technical"),
            ("HIPAA-164.312.e.1", "Transmission security — TLS listener", r'ssl_policy|protocol.*HTTPS', "Technical"),
            ("HIPAA-164.312.e.2", "Encryption in transit — RDS SSL", r'aws_db_parameter_group', "Technical"),
        ],
    },
    "soc2": {
        "name": "SOC 2 Type II (Trust Service Criteria)",
        "controls": [
            ("CC6.1", "Logical access — security group restrictions", r'resource.*aws_security_group', "CC6 Logical Access"),
            ("CC6.2", "Multi-factor authentication", r'aws_iam_virtual_mfa_device', "CC6 Logical Access"),
            ("CC6.3", "Role-based access controls", r'resource.*aws_iam_role', "CC6 Logical Access"),
            ("CC6.6", "Encryption at rest", r'encrypted\s*=\s*true|storage_encrypted\s*=\s*true', "CC6 Logical Access"),
            ("CC6.7", "Encryption in transit", r'ssl_policy|protocol.*HTTPS', "CC6 Logical Access"),
            ("CC7.1", "Configuration monitoring — Config", r'resource.*aws_config', "CC7 System Operations"),
            ("CC7.2", "Anomaly detection — CloudWatch alarms", r'resource.*aws_cloudwatch_metric_alarm', "CC7 System Operations"),
            ("CC7.3", "Incident response — SNS", r'resource.*aws_sns_topic', "CC7 System Operations"),
            ("A1.2", "Availability — Multi-AZ", r'multi_az\s*=\s*true', "A1 Availability"),
            ("A1.3", "Backup and recovery", r'backup_retention_period', "A1 Availability"),
            ("C1.1", "Confidentiality — output sensitivity", r'sensitive\s*=\s*true', "C1 Confidentiality"),
        ],
    },
}


def check_terraform_binary() -> bool:
    import subprocess
    try:
        subprocess.run(["terraform", "version"], capture_output=True, timeout=10)
        return True
    except FileNotFoundError:
        log.warning("terraform binary not found — analysis still works on .tf files")
        return False


def validate_hcl_syntax(tf_files: list[Path]) -> list[str]:
    """Basic syntax checks without running terraform validate."""
    issues = []
    for f in tf_files:
        content = f.read_text(errors="replace")
        opens = content.count("{")
        closes = content.count("}")
        if abs(opens - closes) > 5:
            issues.append(f"{f.name}: possible unclosed block ({opens} {{ vs {closes} }})")
    return issues


def read_tf_files(directory: str) -> tuple[str, list[Path]]:
    tf_files = list(Path(directory).rglob("*.tf"))
    if not tf_files:
        log.error("No .tf files found in %s", directory)
        sys.exit(1)
    log.info("Found %d .tf file(s)", len(tf_files))
    content = "\n\n".join(
        f"### {f} ###\n{f.read_text(errors='replace')}" for f in tf_files
    )
    return content, tf_files


def check_controls(tf_content: str, framework: str) -> list[dict]:
    controls = FRAMEWORKS.get(framework, {}).get("controls", [])
    results = []
    for ctrl_id, title, pattern, category in controls:
        # Invert patterns for CIS-4.1 / CIS-4.2 (these are BAD if found)
        if ctrl_id in ("CIS-4.1", "CIS-4.2"):
            match = bool(re.search(pattern, tf_content, re.IGNORECASE | re.DOTALL))
            status = "FAIL" if match else "PASS"
        else:
            match = bool(re.search(pattern, tf_content, re.IGNORECASE | re.DOTALL))
            status = "PASS" if match else "FAIL"
        results.append({
            "id": ctrl_id, "title": title,
            "category": category, "status": status,
        })
    return results


def print_compliance_score(controls: list[dict], framework: str):
    passed = sum(1 for c in controls if c["status"] == "PASS")
    total = len(controls)
    pct = int(passed / total * 100) if total else 0
    color = GREEN if pct >= 80 else YELLOW if pct >= 50 else RED
    fw_name = FRAMEWORKS.get(framework, {}).get("name", framework)

    print(f"\n{BOLD}  {fw_name}{RESET}")
    print(f"  {'─' * 50}")
    print(f"  Compliance Score: {color}{BOLD}{pct}%{RESET} ({passed}/{total} controls passing)")
    print(f"  {'─' * 50}")

    by_category: dict[str, list] = {}
    for c in controls:
        by_category.setdefault(c["category"], []).append(c)

    for cat, items in by_category.items():
        cat_passed = sum(1 for c in items if c["status"] == "PASS")
        print(f"\n  {BOLD}{cat}{RESET} ({cat_passed}/{len(items)})")
        for c in items:
            icon = f"{GREEN}✓{RESET}" if c["status"] == "PASS" else f"{RED}✗{RESET}"
            print(f"    {icon} [{c['id']}] {c['title']}")
    print()


def main():
    start = time.time()
    parser = argparse.ArgumentParser(description="Terraform Compliance Checker")
    parser.add_argument("--framework", choices=["cis", "hipaa", "soc2"], default="cis")
    parser.add_argument("--dir", default=".", help="Directory with .tf files")
    parser.add_argument("--output", help="Save report (.md or .html)")
    args = parser.parse_args()

    fw_name = FRAMEWORKS.get(args.framework, {}).get("name", args.framework)
    print(f"\n{BOLD}[*] Terraform Compliance Checker — {fw_name}{RESET}")
    print(f"    Directory: {os.path.abspath(args.dir)}\n")

    check_terraform_binary()  # advisory

    log.info("Reading Terraform files...")
    tf_content, tf_files = read_tf_files(args.dir)

    syntax_issues = validate_hcl_syntax(tf_files)
    if syntax_issues:
        print(f"{YELLOW}[WARN] HCL syntax issues:{RESET}")
        for issue in syntax_issues:
            print(f"  {issue}")

    log.info("Running control checks...")
    controls = check_controls(tf_content, args.framework)
    print_compliance_score(controls, args.framework)

    log.info("Running AI compliance analysis...")
    prompt = (f"Framework: {fw_name}\n"
              f"Pre-check results:\n" +
              "\n".join(f"  [{c['status']}] {c['id']} — {c['title']}" for c in controls) +
              f"\n\nTERRAFORM CODE:\n{tf_content[:7000]}")
    analysis = ask_groq(SYSTEM_PROMPT, prompt, max_tokens=2048)

    elapsed = time.time() - start
    passed = sum(1 for c in controls if c["status"] == "PASS")
    pct = int(passed / len(controls) * 100) if controls else 0

    report = "\n".join([
        f"# Terraform Compliance Report — {fw_name}",
        f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}",
        f"Analysis time: {elapsed:.1f}s",
        f"**Compliance Score: {pct}% ({passed}/{len(controls)} controls passing)**",
        "", "## Control Pre-Check",
        *[f"- [{c['status']}] `{c['id']}` — {c['title']}" for c in controls],
        "", "## AI Compliance Analysis", "", analysis,
    ])

    print("\n" + "=" * 60)
    print(report)
    log.info("Analysis completed in %.1fs", elapsed)

    if args.output:
        if args.output.endswith(".html"):
            Path(args.output).write_text(f"<html><body><pre>{report}</pre></body></html>")
        else:
            Path(args.output).write_text(report)
        log.info("Report saved to %s", args.output)


if __name__ == "__main__":
    main()
