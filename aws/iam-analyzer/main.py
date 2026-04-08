"""
A1 — AWS IAM Analyzer
Lists all IAM users, roles, and policies. Identifies overly permissive
configurations, missing MFA, old access keys, and produces risk-scored findings.
"""

import argparse
import csv
import json
import logging
import sys
import os
import itertools
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import boto3
from botocore.exceptions import ClientError, NoCredentialsError
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from shared.llm_client import ask_groq

load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s",
                    datefmt="%H:%M:%S")
log = logging.getLogger(__name__)

BOLD = "\033[1m"; RED = "\033[91m"; YELLOW = "\033[93m"; GREEN = "\033[92m"
CYAN = "\033[96m"; RESET = "\033[0m"

SYSTEM_PROMPT = """You are a senior AWS security engineer specializing in IAM least-privilege.
Analyze the IAM findings and produce ranked security recommendations.
Each finding has a risk_score (1-10). Focus on the highest scores first.

For each finding:
- SEVERITY: CRITICAL(9-10) / HIGH(7-8) / MEDIUM(4-6) / LOW(1-3)
- Entity name and type
- Exact risk in plain language
- Specific IAM fix (policy JSON or AWS CLI command)

Flag: admin access (*:*), wildcard actions, NotAction/NotResource patterns,
unused credentials >90 days, no MFA on console users, old access keys >90 days.
"""

# --- Spinner ---
class Spinner:
    def __init__(self, msg):
        self.msg = msg; self._stop = threading.Event()
    def _spin(self):
        for c in itertools.cycle("⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"):
            if self._stop.is_set(): break
            print(f"\r  {CYAN}{c}{RESET}  {self.msg}", end="", flush=True)
            time.sleep(0.1)
        print(f"\r  {GREEN}✓{RESET}  {self.msg}    ")
    def __enter__(self): threading.Thread(target=self._spin, daemon=True).start(); return self
    def __exit__(self, *_): self._stop.set(); time.sleep(0.15)


def validate_credentials(profile: str | None = None):
    try:
        session = boto3.Session(profile_name=profile) if profile else boto3.Session()
        sts = session.client("sts")
        identity = sts.get_caller_identity()
        log.info("Authenticated as: %s", identity.get("Arn"))
        return session
    except NoCredentialsError:
        print(f"\n{RED}[ERROR] No AWS credentials found.{RESET}")
        print("  Options:")
        print("  1. Set AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY in .env")
        print("  2. Run: aws configure")
        print("  3. Use --profile <name> for a named profile")
        sys.exit(1)
    except ClientError as e:
        print(f"\n{RED}[ERROR] AWS authentication failed: {e}{RESET}")
        sys.exit(1)


def get_all_users(iam) -> list[dict]:
    users = []
    paginator = iam.get_paginator("list_users")
    for page in paginator.paginate():
        for u in page["Users"]:
            delta = None
            if "PasswordLastUsed" in u:
                delta = (datetime.now(timezone.utc) - u["PasswordLastUsed"]).days
            users.append({
                "name": u["UserName"], "arn": u["Arn"],
                "created": u["CreateDate"],
                "days_since_login": delta,
            })
    return users


def check_mfa(iam, username: str) -> bool:
    try:
        r = iam.list_mfa_devices(UserName=username)
        return len(r["MFADevices"]) > 0
    except Exception:
        return True  # assume enabled on error


def get_access_keys(iam, username: str) -> list[dict]:
    try:
        r = iam.list_access_keys(UserName=username)
        keys = []
        for k in r["AccessKeyMetadata"]:
            age = (datetime.now(timezone.utc) - k["CreateDate"]).days
            keys.append({"id": k["AccessKeyId"], "status": k["Status"], "age_days": age})
        return keys
    except Exception:
        return []


def get_attached_policies(iam, name: str, kind: str) -> list[str]:
    try:
        fn = iam.list_attached_user_policies if kind == "user" else iam.list_attached_role_policies
        kw = "UserName" if kind == "user" else "RoleName"
        return [p["PolicyName"] for p in fn(**{kw: name})["AttachedPolicies"]]
    except Exception:
        return []


def get_inline_policies(iam, name: str, kind: str) -> list[dict]:
    try:
        if kind == "user":
            names = iam.list_user_policies(UserName=name)["PolicyNames"]
        else:
            names = iam.list_role_policies(RoleName=name)["PolicyNames"]
        docs = []
        for pname in names:
            if kind == "user":
                doc = iam.get_user_policy(UserName=name, PolicyName=pname)["PolicyDocument"]
            else:
                doc = iam.get_role_policy(RoleName=name, PolicyName=pname)["PolicyDocument"]
            docs.append({"name": pname, "document": doc})
        return docs
    except Exception:
        return []


def score_findings(entity: str, kind: str, attached: list, inline: list,
                   mfa: bool = True, key_age: int = 0,
                   days_inactive: int = 0) -> list[dict]:
    findings = []

    if "AdministratorAccess" in attached:
        findings.append({"entity": entity, "kind": kind,
                         "issue": "AdministratorAccess policy attached (*:*)",
                         "risk_score": 10})

    for pol in inline:
        for stmt in pol.get("document", {}).get("Statement", []):
            if stmt.get("Effect") != "Allow": continue
            actions = stmt.get("Action", [])
            resources = stmt.get("Resource", [])
            not_action = stmt.get("NotAction")
            not_resource = stmt.get("NotResource")
            if isinstance(actions, str): actions = [actions]
            if isinstance(resources, str): resources = [resources]

            if "*" in actions:
                findings.append({"entity": entity, "kind": kind,
                                  "issue": f"Inline/{pol['name']}: wildcard Action: *",
                                  "risk_score": 9})
            if not_action:
                findings.append({"entity": entity, "kind": kind,
                                  "issue": f"Inline/{pol['name']}: uses NotAction — grants all actions EXCEPT listed (often broader than wildcard)",
                                  "risk_score": 9})
            if not_resource:
                findings.append({"entity": entity, "kind": kind,
                                  "issue": f"Inline/{pol['name']}: uses NotResource — grants access to ALL resources EXCEPT listed",
                                  "risk_score": 8})
            if "*" in resources and any(":" in a for a in actions):
                findings.append({"entity": entity, "kind": kind,
                                  "issue": f"Inline/{pol['name']}: wildcard Resource with sensitive actions {actions[:3]}",
                                  "risk_score": 7})

    if kind == "user" and not mfa:
        findings.append({"entity": entity, "kind": kind,
                          "issue": "No MFA device enabled for console user",
                          "risk_score": 8})

    if key_age > 90:
        findings.append({"entity": entity, "kind": kind,
                          "issue": f"Access key is {key_age} days old (>90 day rotation policy)",
                          "risk_score": 6})

    if days_inactive and days_inactive > 90:
        findings.append({"entity": entity, "kind": kind,
                          "issue": f"Credentials unused for {days_inactive} days",
                          "risk_score": 5})

    return findings


def build_summary(findings: list[dict]) -> str:
    findings_sorted = sorted(findings, key=lambda x: -x["risk_score"])
    lines = [f"Total findings: {len(findings_sorted)} (sorted by risk score)\n"]
    for f in findings_sorted:
        lines.append(f"[score={f['risk_score']}/10] {f['kind'].upper()}: {f['entity']}")
        lines.append(f"  Issue: {f['issue']}")
    return "\n".join(lines)


def build_report(summary: str, analysis: str) -> str:
    return "\n".join([
        "# AWS IAM Security Analysis",
        f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}",
        "", "## Findings (sorted by risk score)", "```", summary, "```",
        "", "## AI Security Analysis", "", analysis,
    ])


def main():
    parser = argparse.ArgumentParser(description="AWS IAM Analyzer")
    parser.add_argument("--user", help="Analyze only this IAM user")
    parser.add_argument("--role", help="Analyze only this IAM role")
    parser.add_argument("--profile", help="AWS named profile")
    parser.add_argument("--region", default=os.getenv("AWS_REGION", "us-east-1"))
    parser.add_argument("--output", help="Save report (.md or .html)")
    args = parser.parse_args()

    print(f"\n{BOLD}[*] AWS IAM Analyzer{RESET}")
    session = validate_credentials(args.profile)
    iam = session.client("iam", region_name=args.region)

    all_findings = []

    # Users
    if not args.role:
        with Spinner("Fetching IAM users..."):
            users = get_all_users(iam)
            if args.user:
                users = [u for u in users if u["name"] == args.user]

        print(f"  Analyzing {len(users)} user(s)...")
        for u in users:
            mfa = check_mfa(iam, u["name"])
            keys = get_access_keys(iam, u["name"])
            max_key_age = max((k["age_days"] for k in keys if k["status"] == "Active"), default=0)
            attached = get_attached_policies(iam, u["name"], "user")
            inline = get_inline_policies(iam, u["name"], "user")
            findings = score_findings(u["name"], "user", attached, inline,
                                      mfa=mfa, key_age=max_key_age,
                                      days_inactive=u.get("days_since_login") or 0)
            all_findings.extend(findings)

    # Roles
    if not args.user:
        with Spinner("Fetching IAM roles..."):
            paginator = iam.get_paginator("list_roles")
            roles = []
            for page in paginator.paginate():
                roles.extend(page["Roles"])
            if args.role:
                roles = [r for r in roles if r["RoleName"] == args.role]
            roles = roles[:80]  # cap for token limits

        print(f"  Analyzing {len(roles)} role(s)...")
        for r in roles:
            attached = get_attached_policies(iam, r["RoleName"], "role")
            inline = get_inline_policies(iam, r["RoleName"], "role")
            trust = r.get("AssumeRolePolicyDocument", {})
            open_trust = any(
                s.get("Principal") == "*" or s.get("Principal", {}).get("AWS") == "*"
                for s in trust.get("Statement", [])
            )
            findings = score_findings(r["RoleName"], "role", attached, inline)
            if open_trust:
                findings.append({"entity": r["RoleName"], "kind": "role",
                                   "issue": "Trust policy has Principal: * (assumable by anyone)",
                                   "risk_score": 9})
            all_findings.extend(findings)

    if not all_findings:
        print(f"{GREEN}[OK] No IAM security findings.{RESET}")
        return

    all_findings.sort(key=lambda x: -x["risk_score"])
    summary = build_summary(all_findings)

    print(f"\n[*] Running AI analysis on {len(all_findings)} finding(s)...")
    analysis = ask_groq(SYSTEM_PROMPT, summary, max_tokens=2048)

    report = build_report(summary, analysis)
    print("\n" + "=" * 60)
    print(report)

    if args.output:
        if args.output.endswith(".html"):
            Path(args.output).write_text(f"<html><body><pre>{report}</pre></body></html>")
        else:
            Path(args.output).write_text(report)
        log.info("Report saved to %s", args.output)


if __name__ == "__main__":
    main()
