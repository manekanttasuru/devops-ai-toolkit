"""
K4 — Kubernetes Network Policy Analyzer
Identifies pods with no NetworkPolicy coverage and overly permissive policies,
then generates suggested NetworkPolicy YAML for unprotected namespaces.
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

SYSTEM_PROMPT = """You are a senior Kubernetes security engineer specializing in network segmentation.
Given the provided pod and NetworkPolicy data:
1. Identify coverage gaps — namespaces and pods with no NetworkPolicy (fully open)
2. Flag overly permissive policies (0.0.0.0/0 CIDR, missing podSelector, missing namespaceSelector)
3. Explain the blast radius of each gap (what can reach what)
4. Generate complete, production-ready NetworkPolicy YAML for each unprotected namespace
   - Default deny all ingress and egress
   - Allow only necessary ports and label selectors
5. Rate each gap: CRITICAL / HIGH / MEDIUM / LOW

Include actual YAML blocks in your response using ```yaml fences.
"""


def run_kubectl(args: list[str]) -> str:
    try:
        r = subprocess.run(["kubectl"] + args, capture_output=True, text=True, timeout=30)
        return r.stdout.strip()
    except Exception as e:
        return f"[kubectl error: {e}]"


def get_all_pods() -> dict:
    """Returns {namespace: [pod_name, ...]}"""
    out = run_kubectl(["get", "pods", "--all-namespaces", "-o", "json"])
    try:
        items = json.loads(out).get("items", [])
    except Exception:
        return {}
    ns_pods: dict[str, list] = {}
    for pod in items:
        ns = pod["metadata"]["namespace"]
        name = pod["metadata"]["name"]
        labels = pod["metadata"].get("labels", {})
        ns_pods.setdefault(ns, []).append({"name": name, "labels": labels})
    return ns_pods


def get_network_policies() -> dict:
    """Returns {namespace: [policy_summary, ...]}"""
    out = run_kubectl(["get", "networkpolicies", "--all-namespaces", "-o", "json"])
    try:
        items = json.loads(out).get("items", [])
    except Exception:
        return {}
    ns_policies: dict[str, list] = {}
    for pol in items:
        ns = pol["metadata"]["namespace"]
        name = pol["metadata"]["name"]
        spec = pol.get("spec", {})
        pod_selector = spec.get("podSelector", {})
        ingress = spec.get("ingress", [])
        egress = spec.get("egress", [])

        # Check for dangerous patterns
        warnings = []
        for rule in ingress + egress:
            for frm in rule.get("from", []) + rule.get("to", []):
                ip_block = frm.get("ipBlock", {})
                if ip_block.get("cidr") in ("0.0.0.0/0", "::/0"):
                    warnings.append(f"OPEN CIDR: {ip_block['cidr']}")
        if not pod_selector:
            warnings.append("Empty podSelector (applies to ALL pods)")

        ns_policies.setdefault(ns, []).append({
            "name": name,
            "pod_selector": pod_selector,
            "ingress_rules": len(ingress),
            "egress_rules": len(egress),
            "warnings": warnings,
        })
    return ns_policies


def build_analysis_input(pods: dict, policies: dict) -> str:
    lines = []
    all_ns = set(pods.keys()) | set(policies.keys())

    for ns in sorted(all_ns):
        if ns in ("kube-system", "kube-public", "kube-node-lease"):
            continue
        pod_list = pods.get(ns, [])
        pol_list = policies.get(ns, [])
        coverage = "COVERED" if pol_list else "NO POLICY (OPEN)"
        lines.append(f"\nNamespace: {ns} — {coverage}")
        lines.append(f"  Pods ({len(pod_list)}): {[p['name'] for p in pod_list[:5]]}")
        if pol_list:
            for p in pol_list:
                lines.append(f"  Policy: {p['name']} | warnings: {p['warnings']}")
        else:
            lines.append("  ** No NetworkPolicies exist — all traffic allowed **")

    return "\n".join(lines)


def build_report(analysis_input: str, analysis: str) -> str:
    lines = [
        "# Kubernetes Network Policy Analysis",
        f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}",
        "",
        "## Coverage Map",
        "```",
        analysis_input,
        "```",
        "",
        "## AI Analysis & Suggested Policies",
        "",
        analysis,
    ]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Kubernetes Network Policy Analyzer")
    parser.add_argument("--output", help="Save report (.md or .html)")
    args = parser.parse_args()

    print("[*] Kubernetes Network Policy Analyzer")
    print("[*] Fetching pods and network policies...\n")

    print("[1/3] Fetching all pods across namespaces...")
    pods = get_all_pods()
    total_pods = sum(len(v) for v in pods.values())
    print(f"      Found {total_pods} pods across {len(pods)} namespaces")

    print("[2/3] Fetching all NetworkPolicies...")
    policies = get_network_policies()
    total_policies = sum(len(v) for v in policies.values())
    print(f"      Found {total_policies} policies across {len(policies)} namespaces")

    uncovered = [ns for ns in pods if ns not in policies
                 and ns not in ("kube-system", "kube-public", "kube-node-lease")]
    print(f"      Uncovered namespaces: {len(uncovered)}")

    print("[3/3] Running AI analysis and generating policy YAML...")
    analysis_input = build_analysis_input(pods, policies)
    analysis = ask_groq(SYSTEM_PROMPT, analysis_input, max_tokens=2048)

    report = build_report(analysis_input, analysis)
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
