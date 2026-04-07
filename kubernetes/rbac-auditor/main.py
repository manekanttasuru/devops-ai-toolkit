"""
K3 — Kubernetes RBAC Auditor
Fetches all RBAC resources, maps subjects to effective permissions,
and uses AI to flag dangerous bindings and privilege escalation paths.
"""

import argparse
import json
import logging
import subprocess
import sys
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from shared.llm_client import ask_groq

load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s",
                    datefmt="%H:%M:%S")
log = logging.getLogger(__name__)

BOLD = "\033[1m"
RED = "\033[91m"
YELLOW = "\033[93m"
GREEN = "\033[92m"
CYAN = "\033[96m"
RESET = "\033[0m"

SYSTEM_PROMPT = """You are a senior Kubernetes security engineer specializing in RBAC auditing.
Analyze the provided RBAC data and produce findings ranked CRITICAL / HIGH / MEDIUM / LOW.

Flag specifically:
1. Wildcard verbs (*) on any resource
2. Wildcard resources (*) with any verb
3. cluster-admin bindings (especially to non-admin subjects)
4. Privilege escalation: bind, escalate, impersonate verbs
5. Secrets access (get/list/watch on secrets)
6. exec access (pods/exec, pods/attach)
7. Unused service accounts (bound to roles but no pod uses them)

For EACH finding include:
- SEVERITY: CRITICAL|HIGH|MEDIUM|LOW
- Subject name, kind, namespace
- The exact dangerous permission
- Risk in plain language
- Exact kubectl or YAML fix

End your response with a SUMMARY TABLE:
| Severity | Count |
|----------|-------|
| CRITICAL | N     |
...
"""


def run_kubectl(args: list[str], retries: int = 3) -> str:
    for attempt in range(1, retries + 1):
        try:
            r = subprocess.run(["kubectl"] + args, capture_output=True, text=True, timeout=30)
            if r.returncode == 0:
                return r.stdout.strip()
            if attempt < retries:
                time.sleep(2)
        except FileNotFoundError:
            log.error("kubectl not found.")
            sys.exit(1)
        except subprocess.TimeoutExpired:
            log.warning("kubectl timed out (attempt %d/%d)", attempt, retries)
    return ""


def fetch_rbac(namespace: str | None = None) -> dict:
    """Fetch RBAC resources. If namespace given, skip cluster-scoped types."""
    resources = {}
    cluster_resources = ["clusterroles", "clusterrolebindings"]
    namespaced_resources = ["roles", "rolebindings", "serviceaccounts"]

    for resource in cluster_resources:
        if namespace:
            resources[resource] = []
            continue
        out = run_kubectl(["get", resource, "-o", "json"])
        try:
            resources[resource] = json.loads(out).get("items", [])
        except Exception:
            resources[resource] = []

    for resource in namespaced_resources:
        cmd = ["get", resource, "-o", "json"]
        if namespace:
            cmd += ["-n", namespace]
        else:
            cmd.insert(1, "--all-namespaces")
        out = run_kubectl(cmd)
        try:
            resources[resource] = json.loads(out).get("items", [])
        except Exception:
            resources[resource] = []

    return resources


def get_pods_by_service_account(namespace: str | None) -> dict[str, list[str]]:
    """Return {sa_key: [pod_name, ...]} where sa_key = 'namespace/sa-name'."""
    cmd = ["get", "pods", "-o", "json"]
    if namespace:
        cmd += ["-n", namespace]
    else:
        cmd.insert(1, "--all-namespaces")
    out = run_kubectl(cmd)
    mapping: dict[str, list[str]] = defaultdict(list)
    try:
        items = json.loads(out).get("items", [])
        for pod in items:
            ns = pod["metadata"].get("namespace", "")
            name = pod["metadata"]["name"]
            sa = pod.get("spec", {}).get("serviceAccountName", "default")
            mapping[f"{ns}/{sa}"].append(name)
    except Exception:
        pass
    return mapping


def summarize_rbac(data: dict, sa_pod_map: dict) -> str:
    lines = []

    lines.append(f"=== ClusterRoles ({len(data['clusterroles'])}) ===")
    for cr in data["clusterroles"]:
        name = cr["metadata"]["name"]
        rules = cr.get("rules", [])
        for rule in rules:
            lines.append(
                f"  ClusterRole/{name}: verbs={rule.get('verbs',[])} "
                f"resources={rule.get('resources',[])} groups={rule.get('apiGroups',[])}"
            )

    lines.append(f"\n=== ClusterRoleBindings ({len(data['clusterrolebindings'])}) ===")
    for crb in data["clusterrolebindings"]:
        role_ref = crb.get("roleRef", {})
        for s in crb.get("subjects", []):
            lines.append(
                f"  CRB/{crb['metadata']['name']} → {role_ref.get('name')} | "
                f"Subject: {s.get('kind')}/{s.get('name')} ns={s.get('namespace','cluster')}"
            )

    lines.append(f"\n=== Roles ({len(data['roles'])}) ===")
    for r in data["roles"][:60]:
        name = r["metadata"]["name"]
        ns = r["metadata"].get("namespace", "")
        for rule in r.get("rules", []):
            lines.append(
                f"  Role/{name} ({ns}): verbs={rule.get('verbs',[])} "
                f"resources={rule.get('resources',[])}"
            )

    lines.append(f"\n=== RoleBindings ({len(data['rolebindings'])}) ===")
    for rb in data["rolebindings"][:60]:
        role_ref = rb.get("roleRef", {})
        ns = rb["metadata"].get("namespace", "")
        for s in rb.get("subjects", []):
            lines.append(
                f"  RB/{rb['metadata']['name']} ({ns}) → {role_ref.get('name')} | "
                f"Subject: {s.get('kind')}/{s.get('name')}"
            )

    lines.append(f"\n=== ServiceAccount Usage ({len(data['serviceaccounts'])}) ===")
    for sa in data["serviceaccounts"][:40]:
        name = sa["metadata"]["name"]
        ns = sa["metadata"].get("namespace", "")
        key = f"{ns}/{name}"
        pods = sa_pod_map.get(key, [])
        status = f"used by {len(pods)} pod(s)" if pods else "UNUSED — no pods reference this SA"
        lines.append(f"  SA/{name} ({ns}): {status}")

    return "\n".join(lines)


def print_severity_summary(analysis: str):
    """Parse AI response for summary table and print with colors."""
    severity_counts = {"CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0}
    for line in analysis.split("\n"):
        for sev in severity_counts:
            if f"SEVERITY: {sev}" in line or f"| {sev}" in line:
                severity_counts[sev] += 1

    colors = {"CRITICAL": RED, "HIGH": RED, "MEDIUM": YELLOW, "LOW": GREEN}
    print(f"\n{BOLD}  FINDING SUMMARY{RESET}")
    print(f"  {'─' * 25}")
    for sev, count in severity_counts.items():
        bar = "█" * count
        print(f"  {colors[sev]}{sev:<10}{RESET}  {bar} {count}")
    print()


def build_report(summary: str, analysis: str) -> str:
    return "\n".join([
        "# Kubernetes RBAC Audit Report",
        f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}",
        "",
        "## RBAC Summary",
        "```",
        summary[:2000] + ("..." if len(summary) > 2000 else ""),
        "```",
        "",
        "## AI Security Analysis",
        "",
        analysis,
    ])


def main():
    parser = argparse.ArgumentParser(description="Kubernetes RBAC Auditor")
    parser.add_argument("--namespace", "-n", help="Scope audit to a specific namespace")
    parser.add_argument("--dry-run", action="store_true",
                        help="Show what would be analyzed without running AI")
    parser.add_argument("--output", help="Save report (.md or .html)")
    args = parser.parse_args()

    print(f"\n{BOLD}[*] Kubernetes RBAC Auditor{RESET}")
    if args.namespace:
        print(f"    Scope: namespace '{args.namespace}'")

    if args.dry_run:
        print(f"{CYAN}[DRY RUN] Would fetch RBAC resources and run AI analysis.{RESET}")
        return

    print("\n[1/4] Fetching RBAC resources...")
    data = fetch_rbac(args.namespace)
    log.info("ClusterRoles: %d | CRBs: %d | Roles: %d | RBs: %d | SAs: %d",
             len(data["clusterroles"]), len(data["clusterrolebindings"]),
             len(data["roles"]), len(data["rolebindings"]), len(data["serviceaccounts"]))

    print("[2/4] Checking service account pod usage...")
    sa_pod_map = get_pods_by_service_account(args.namespace)

    print("[3/4] Building permissions map...")
    summary = summarize_rbac(data, sa_pod_map)

    print("[4/4] Running AI security analysis...")
    analysis = ask_groq(SYSTEM_PROMPT, summary, max_tokens=2048)

    report = build_report(summary, analysis)

    print("\n" + "=" * 60)
    print(report)
    print_severity_summary(analysis)

    if args.output:
        if args.output.endswith(".html"):
            Path(args.output).write_text(f"<html><body><pre>{report}</pre></body></html>")
        else:
            Path(args.output).write_text(report)
        log.info("Report saved to %s", args.output)


if __name__ == "__main__":
    main()
