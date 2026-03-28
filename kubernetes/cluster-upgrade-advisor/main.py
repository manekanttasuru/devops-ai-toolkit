"""
K2 — Kubernetes Cluster Upgrade Advisor
Reads EKS cluster version, scans for deprecated API versions,
checks lifecycle dates, and produces a prioritized upgrade plan.
"""

import argparse
import json
import subprocess
import sys
import os
from datetime import datetime
from pathlib import Path

import boto3
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from shared.llm_client import ask_groq

load_dotenv()

# Known EKS/K8s deprecation and EOL dates (hardcoded per spec)
K8S_LIFECYCLE = {
    "1.24": {"eol": "2023-11-01", "deprecated_apis": ["flowcontrol.apiserver.k8s.io/v1beta1"]},
    "1.25": {"eol": "2024-05-01", "deprecated_apis": ["PodSecurityPolicy"]},
    "1.26": {"eol": "2024-06-01", "deprecated_apis": ["flowcontrol.apiserver.k8s.io/v1beta2"]},
    "1.27": {"eol": "2024-07-01", "deprecated_apis": []},
    "1.28": {"eol": "2025-04-01", "deprecated_apis": []},
    "1.29": {"eol": "2025-06-01", "deprecated_apis": []},
    "1.30": {"eol": "2025-10-01", "deprecated_apis": []},
    "1.31": {"eol": "2026-03-01", "deprecated_apis": []},
    "1.32": {"eol": "2026-09-01", "deprecated_apis": []},
}

DEPRECATED_API_MAP = {
    "extensions/v1beta1": ">=1.22 — use apps/v1",
    "networking.k8s.io/v1beta1": ">=1.22 — use networking.k8s.io/v1",
    "rbac.authorization.k8s.io/v1beta1": ">=1.22 — use rbac.authorization.k8s.io/v1",
    "apiextensions.k8s.io/v1beta1": ">=1.22 — use apiextensions.k8s.io/v1",
    "admissionregistration.k8s.io/v1beta1": ">=1.22 — use admissionregistration.k8s.io/v1",
    "flowcontrol.apiserver.k8s.io/v1beta1": ">=1.26 — use flowcontrol.apiserver.k8s.io/v1beta3",
    "flowcontrol.apiserver.k8s.io/v1beta2": ">=1.29 — use flowcontrol.apiserver.k8s.io/v1",
    "autoscaling/v2beta1": ">=1.26 — use autoscaling/v2",
    "autoscaling/v2beta2": ">=1.26 — use autoscaling/v2",
    "policy/v1beta1": ">=1.25 — use policy/v1 (PDB) or remove PodSecurityPolicy",
}

SYSTEM_PROMPT = """You are a senior EKS platform engineer with deep expertise in Kubernetes upgrade paths.
Given the current cluster version, deprecated APIs found, and version lifecycle data, produce:
1. A prioritized upgrade plan with exact steps
2. Risk level per step (LOW/MEDIUM/HIGH/CRITICAL)
3. Which workloads need to be updated before upgrading
4. Recommended upgrade sequence (never skip minor versions)
5. Pre-upgrade checklist
6. Post-upgrade validation commands

Be specific. Include exact aws eks update-cluster-version and kubectl commands.
"""


def run_kubectl(args: list[str]) -> str:
    try:
        r = subprocess.run(["kubectl"] + args, capture_output=True, text=True, timeout=30)
        return r.stdout.strip()
    except Exception as e:
        return f"[kubectl error: {e}]"


def get_eks_version(cluster_name: str, region: str) -> str:
    try:
        client = boto3.client("eks", region_name=region)
        r = client.describe_cluster(name=cluster_name)
        return r["cluster"]["version"]
    except Exception as e:
        print(f"[WARN] Could not fetch EKS version via boto3: {e}")
        return run_kubectl(["version", "-o", "json"])


def scan_deprecated_apis() -> list[dict]:
    """Scan all resource types for deprecated apiVersions."""
    found = []
    resource_types = [
        "deployments", "daemonsets", "statefulsets", "replicasets",
        "ingresses", "networkpolicies", "clusterroles", "clusterrolebindings",
        "roles", "rolebindings", "horizontalpodautoscalers",
        "poddisruptionbudgets", "validatingwebhookconfigurations",
        "mutatingwebhookconfigurations", "customresourcedefinitions",
    ]
    for rt in resource_types:
        out = run_kubectl(["get", rt, "--all-namespaces", "-o",
                           "jsonpath={range .items[*]}{.apiVersion} {.metadata.name} {.metadata.namespace}\\n{end}"])
        if not out or "[kubectl error" in out:
            continue
        for line in out.strip().split("\n"):
            parts = line.strip().split()
            if not parts:
                continue
            api_version = parts[0]
            name = parts[1] if len(parts) > 1 else "unknown"
            ns = parts[2] if len(parts) > 2 else "cluster-scoped"
            for deprecated, note in DEPRECATED_API_MAP.items():
                if deprecated in api_version:
                    found.append({
                        "resource_type": rt,
                        "api_version": api_version,
                        "name": name,
                        "namespace": ns,
                        "migration": note,
                    })
    return found


def build_report(cluster_name: str, current_version: str,
                 deprecated: list[dict], analysis: str) -> str:
    lines = [
        "# EKS Cluster Upgrade Advisor",
        f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}",
        f"Cluster: {cluster_name}",
        f"Current Version: {current_version}",
        "",
        "## Deprecated APIs Found",
    ]
    if deprecated:
        for d in deprecated:
            lines.append(f"- **{d['resource_type']}/{d['name']}** ({d['namespace']}): "
                         f"`{d['api_version']}` → {d['migration']}")
    else:
        lines.append("No deprecated APIs detected.")
    lines += ["", "## AI Upgrade Plan", "", analysis]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="EKS Cluster Upgrade Advisor")
    parser.add_argument("--cluster-name", required=True, help="EKS cluster name")
    parser.add_argument("--region", default=os.getenv("AWS_REGION", "us-east-1"))
    parser.add_argument("--output", help="Save report (.md or .html)")
    args = parser.parse_args()

    print(f"[*] EKS Cluster Upgrade Advisor")
    print(f"[*] Cluster: {args.cluster_name} | Region: {args.region}\n")

    print("[1/3] Fetching cluster version from EKS API...")
    current_version = get_eks_version(args.cluster_name, args.region)
    print(f"      Current version: {current_version}")

    print("[2/3] Scanning for deprecated API versions in cluster...")
    deprecated = scan_deprecated_apis()
    print(f"      Found {len(deprecated)} deprecated API usage(s)")

    lifecycle = K8S_LIFECYCLE.get(current_version[:4], {})

    print("[3/3] Generating AI upgrade plan...")
    user_msg = f"""Cluster: {args.cluster_name}
Current Version: {current_version}
EOL Date: {lifecycle.get('eol', 'unknown')}
Deprecated APIs Found ({len(deprecated)}):
{json.dumps(deprecated, indent=2)}

Version lifecycle reference:
{json.dumps(K8S_LIFECYCLE, indent=2)}
"""
    analysis = ask_groq(SYSTEM_PROMPT, user_msg, max_tokens=2048)

    report = build_report(args.cluster_name, current_version, deprecated, analysis)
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
