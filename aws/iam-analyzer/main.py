"""
A1 — AWS IAM Analyzer
Lists all IAM users, roles, and policies. Identifies overly permissive
configurations and uses AI to produce ranked security findings.
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import boto3
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from shared.llm_client import ask_groq

load_dotenv()

SYSTEM_PROMPT = """You are a senior AWS security engineer specializing in IAM least-privilege analysis.
Analyze the provided IAM data and produce findings ranked CRITICAL / HIGH / MEDIUM / LOW.

For each finding include:
- IAM entity name and type (user/role/policy)
- Exact permission that is dangerous
- Specific risk in plain language
- Exact IAM fix (policy JSON snippet or AWS CLI command)

Flag specifically:
- admin access (*:* or Action: * Resource: *)
- wildcard actions on sensitive services (s3:*, ec2:*, iam:*)
- wildcard resources (* on sensitive actions)
- unused credentials >90 days
- roles with no trust policy restrictions (Principal: *)
- service roles with overly broad permissions
- inline policies that bypass SCPs
"""


def get_iam_client():
    try:
        return boto3.client("iam")
    except Exception as e:
        print(f"[ERROR] Cannot create IAM client: {e}")
        print("  Ensure AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY are set.")
        sys.exit(1)


def get_all_users(iam) -> list[dict]:
    users = []
    paginator = iam.get_paginator("list_users")
    for page in paginator.paginate():
        for user in page["Users"]:
            # Check last used
            days_inactive = None
            if "PasswordLastUsed" in user:
                delta = datetime.now(timezone.utc) - user["PasswordLastUsed"]
                days_inactive = delta.days
            users.append({
                "name": user["UserName"],
                "arn": user["Arn"],
                "created": str(user["CreateDate"]),
                "days_inactive": days_inactive,
            })
    return users


def get_all_roles(iam) -> list[dict]:
    roles = []
    paginator = iam.get_paginator("list_roles")
    for page in paginator.paginate():
        for role in page["Roles"]:
            trust = role.get("AssumeRolePolicyDocument", {})
            roles.append({
                "name": role["RoleName"],
                "arn": role["Arn"],
                "trust_policy": trust,
            })
    return roles[:100]  # cap for token limits


def get_attached_policies(iam, entity_name: str, entity_type: str) -> list[str]:
    """Get policy names attached to a user or role."""
    try:
        if entity_type == "user":
            r = iam.list_attached_user_policies(UserName=entity_name)
        else:
            r = iam.list_attached_role_policies(RoleName=entity_name)
        return [p["PolicyName"] for p in r["AttachedPolicies"]]
    except Exception:
        return []


def get_inline_policies(iam, entity_name: str, entity_type: str) -> list[dict]:
    """Get inline policy documents."""
    try:
        if entity_type == "user":
            names_r = iam.list_user_policies(UserName=entity_name)
            names = names_r["PolicyNames"]
        else:
            names_r = iam.list_role_policies(RoleName=entity_name)
            names = names_r["PolicyNames"]
        policies = []
        for name in names:
            if entity_type == "user":
                doc = iam.get_user_policy(UserName=entity_name, PolicyName=name)
            else:
                doc = iam.get_role_policy(RoleName=entity_name, PolicyName=name)
            policies.append({"name": name, "document": doc.get("PolicyDocument", {})})
        return policies
    except Exception:
        return []


def find_dangerous_policies(policies: list[str], inline: list[dict]) -> list[str]:
    dangerous = []
    if "AdministratorAccess" in policies:
        dangerous.append("AdministratorAccess (ADMIN: *:*)")
    if "PowerUserAccess" in policies:
        dangerous.append("PowerUserAccess (broad access)")
    for pol in inline:
        doc = pol.get("document", {})
        for stmt in doc.get("Statement", []):
            if stmt.get("Effect") != "Allow":
                continue
            actions = stmt.get("Action", [])
            resources = stmt.get("Resource", [])
            if isinstance(actions, str):
                actions = [actions]
            if isinstance(resources, str):
                resources = [resources]
            if "*" in actions or "iam:*" in actions:
                dangerous.append(f"Inline/{pol['name']}: wildcard action {actions}")
            if "*" in resources and any(":" in a for a in actions):
                dangerous.append(f"Inline/{pol['name']}: wildcard resource with {actions[:3]}")
    return dangerous


def build_summary(users: list, roles: list, iam) -> str:
    lines = [f"=== IAM ANALYSIS ===\nUsers: {len(users)} | Roles: {len(roles)}\n"]

    lines.append("--- USERS ---")
    for u in users[:30]:
        attached = get_attached_policies(iam, u["name"], "user")
        inline = get_inline_policies(iam, u["name"], "user")
        dangerous = find_dangerous_policies(attached, inline)
        inactive = f", inactive {u['days_inactive']}d" if u.get("days_inactive") and u["days_inactive"] > 90 else ""
        lines.append(f"User: {u['name']}{inactive}")
        lines.append(f"  Attached: {attached}")
        if dangerous:
            lines.append(f"  DANGEROUS: {dangerous}")

    lines.append("\n--- ROLES (first 40) ---")
    for r in roles[:40]:
        attached = get_attached_policies(iam, r["name"], "role")
        inline = get_inline_policies(iam, r["name"], "role")
        dangerous = find_dangerous_policies(attached, inline)

        # Check trust policy for Principal: *
        trust_stmts = r.get("trust_policy", {}).get("Statement", [])
        open_trust = any(
            stmt.get("Principal") == "*" or stmt.get("Principal", {}).get("AWS") == "*"
            for stmt in trust_stmts
        )
        lines.append(f"Role: {r['name']}")
        if open_trust:
            lines.append("  WARN: Trust policy has Principal: * (assumable by anyone)")
        if dangerous:
            lines.append(f"  DANGEROUS: {dangerous}")

    return "\n".join(lines)


def build_report(summary: str, analysis: str) -> str:
    lines = [
        "# AWS IAM Security Analysis",
        f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}",
        "",
        "## IAM Inventory Summary",
        "```",
        summary[:2000],
        "```",
        "",
        "## AI Security Findings",
        "",
        analysis,
    ]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="AWS IAM Analyzer")
    parser.add_argument("--output", help="Save report (.md or .html)")
    args = parser.parse_args()

    print("[*] AWS IAM Analyzer")
    print("[*] Connecting to IAM...\n")

    iam = get_iam_client()

    print("[1/4] Listing IAM users...")
    users = get_all_users(iam)
    print(f"      Found {len(users)} users")

    print("[2/4] Listing IAM roles...")
    roles = get_all_roles(iam)
    print(f"      Found {len(roles)} roles (analyzing first 100)")

    print("[3/4] Analyzing policies and permissions...")
    summary = build_summary(users, roles, iam)

    print("[4/4] Running AI security analysis...")
    analysis = ask_groq(SYSTEM_PROMPT, summary, max_tokens=2048)

    report = build_report(summary, analysis)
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
