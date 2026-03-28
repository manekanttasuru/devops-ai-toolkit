"""
K3 — Kubernetes RBAC Auditor
Fetches all RBAC resources, maps subjects to effective permissions,
and uses AI to flag dangerous bindings and privilege escalation paths.
"""

import argparse
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from shared.llm_client import ask_groq

load_dotenv()

SYSTEM_PROMPT = """You are a senior Kubernetes security engineer specializing in RBAC auditing.
Analyze the provided RBAC data and:
1. Flag dangerous permissions:
   - Wildcard verbs (*) on any resource
   - Wildcard resources (*) with any verb
   - cluster-admin bindings (especially to non-admin subjects)
   - Privilege escalation paths (bind, escalate, impersonate verbs)
   - Secrets access (get/list/watch on secrets)
   - exec access (pods/exec, pods/attach)
2. Identify unused service accounts (bound to no workload)
3. Rank each finding: CRITICAL / HIGH / MEDIUM / LOW
4. For each finding provide:
   - Subject name and kind
   - Exact permission that is dangerous
   - Risk explanation
   - Exact kubectl or YAML fix

Format: use clear sections per finding with SEVERITY label.
"""


def run_kubectl(args: list[str]) -> str:
    try:
        r = subprocess.run(["kubectl"] + args, capture_output=True, text=True, timeout=30)
        return r.stdout.strip()
    except Exception as e:
        return f"[kubectl error: {e}]"


def fetch_rbac() -> dict:
    resources = {}
    for resource in ["clusterroles", "clusterrolebindings", "roles",
                      "rolebindings", "serviceaccounts"]:
        flag = "--all-namespaces" if resource in ("roles", "rolebindings", "serviceaccounts") else ""
        cmd = ["get", resource, "-o", "json"]
        if flag:
            cmd.insert(1, flag)
        out = run_kubectl(cmd)
        try:
            resources[resource] = json.loads(out).get("items", [])
        except Exception:
            resources[resource] = []
    return resources


def summarize_rbac(data: dict) -> str:
    """Create a concise summary for AI analysis."""
    lines = []

    # ClusterRoles
    lines.append(f"=== ClusterRoles ({len(data['clusterroles'])}) ===")
    for cr in data["clusterroles"]:
        name = cr["metadata"]["name"]
        rules = cr.get("rules", [])
        for rule in rules:
            verbs = rule.get("verbs", [])
            resources = rule.get("resources", [])
            api_groups = rule.get("apiGroups", [])
            lines.append(f"  ClusterRole/{name}: verbs={verbs} resources={resources} groups={api_groups}")

    # ClusterRoleBindings
    lines.append(f"\n=== ClusterRoleBindings ({len(data['clusterrolebindings'])}) ===")
    for crb in data["clusterrolebindings"]:
        name = crb["metadata"]["name"]
        role_ref = crb.get("roleRef", {})
        subjects = crb.get("subjects", [])
        lines.append(f"  CRB/{name} -> {role_ref.get('name')}")
        for s in subjects:
            lines.append(f"    Subject: {s.get('kind')}/{s.get('name')} ns={s.get('namespace','cluster')}")

    # Roles (all namespaces)
    lines.append(f"\n=== Roles ({len(data['roles'])}) ===")
    for r in data["roles"][:50]:  # cap at 50 to avoid token overflow
        name = r["metadata"]["name"]
        ns = r["metadata"].get("namespace", "")
        rules = r.get("rules", [])
        for rule in rules:
            verbs = rule.get("verbs", [])
            resources = rule.get("resources", [])
            lines.append(f"  Role/{name} ({ns}): verbs={verbs} resources={resources}")

    # RoleBindings
    lines.append(f"\n=== RoleBindings ({len(data['rolebindings'])}) ===")
    for rb in data["rolebindings"][:50]:
        name = rb["metadata"]["name"]
        ns = rb["metadata"].get("namespace", "")
        role_ref = rb.get("roleRef", {})
        subjects = rb.get("subjects", [])
        lines.append(f"  RB/{name} ({ns}) -> {role_ref.get('name')}")
        for s in subjects:
            lines.append(f"    Subject: {s.get('kind')}/{s.get('name')}")

    return "\n".join(lines)


def build_report(summary: str, analysis: str) -> str:
    lines = [
        "# Kubernetes RBAC Audit Report",
        f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}",
        "",
        "## RBAC Summary",
        summary[:1000] + ("..." if len(summary) > 1000 else ""),
        "",
        "## AI Security Analysis",
        "",
        analysis,
    ]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Kubernetes RBAC Auditor")
    parser.add_argument("--output", help="Save report (.md or .html)")
    args = parser.parse_args()

    print("[*] Kubernetes RBAC Auditor")
    print("[*] Fetching RBAC resources...\n")

    print("[1/3] Fetching ClusterRoles, Roles, Bindings, ServiceAccounts...")
    data = fetch_rbac()
    print(f"      ClusterRoles: {len(data['clusterroles'])}")
    print(f"      ClusterRoleBindings: {len(data['clusterrolebindings'])}")
    print(f"      Roles: {len(data['roles'])}")
    print(f"      RoleBindings: {len(data['rolebindings'])}")
    print(f"      ServiceAccounts: {len(data['serviceaccounts'])}")

    print("[2/3] Building permissions map...")
    summary = summarize_rbac(data)

    print("[3/3] Running AI security analysis...")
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
