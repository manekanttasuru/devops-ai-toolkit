"""
K2 — Kubernetes Cluster Upgrade Advisor
Reads EKS cluster version, scans for deprecated API versions,
checks lifecycle dates, and produces a prioritized upgrade plan.
"""

import argparse
import json
import logging
import subprocess
import sys
import os
import time
from datetime import datetime
from pathlib import Path

import boto3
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

K8S_LIFECYCLE = {
    "1.24": {"eol": "2023-11-01", "deprecated_apis": [
        "flowcontrol.apiserver.k8s.io/v1beta1",
    ]},
    "1.25": {"eol": "2024-05-01", "deprecated_apis": [
        "policy/v1beta1 (PodSecurityPolicy removed)",
    ]},
    "1.26": {"eol": "2024-06-01", "deprecated_apis": [
        "flowcontrol.apiserver.k8s.io/v1beta2",
        "autoscaling/v2beta1",
        "autoscaling/v2beta2",
    ]},
    "1.27": {"eol": "2024-07-01", "deprecated_apis": [
        "storage.k8s.io/v1beta1 (CSIStorageCapacity)",
    ]},
    "1.28": {"eol": "2025-04-01", "deprecated_apis": [
        "flowcontrol.apiserver.k8s.io/v1beta2 (removed — use v1)",
        "networking.k8s.io/v1alpha1 (ClusterCIDR removed)",
    ]},
    "1.29": {"eol": "2025-06-01", "deprecated_apis": [
        "flowcontrol.apiserver.k8s.io/v1beta3 (removed — use v1)",
    ]},
    "1.30": {"eol": "2025-10-01", "deprecated_apis": [
        "node.k8s.io/v1beta1 (RuntimeClass removed)",
    ]},
    "1.31": {"eol": "2026-03-01", "deprecated_apis": [
        "storage.k8s.io/v1beta1 (VolumeAttributesClass deprecated)",
    ]},
    "1.32": {"eol": "2026-09-01", "deprecated_apis": []},
}

DEPRECATED_API_MAP = {
    "extensions/v1beta1": (">=1.22", "CRITICAL", "use apps/v1"),
    "networking.k8s.io/v1beta1": (">=1.22", "CRITICAL", "use networking.k8s.io/v1"),
    "rbac.authorization.k8s.io/v1beta1": (">=1.22", "HIGH", "use rbac.authorization.k8s.io/v1"),
    "apiextensions.k8s.io/v1beta1": (">=1.22", "HIGH", "use apiextensions.k8s.io/v1"),
    "admissionregistration.k8s.io/v1beta1": (">=1.22", "HIGH", "use admissionregistration.k8s.io/v1"),
    "flowcontrol.apiserver.k8s.io/v1beta1": (">=1.26", "HIGH", "use flowcontrol.apiserver.k8s.io/v1beta3"),
    "flowcontrol.apiserver.k8s.io/v1beta2": (">=1.29", "HIGH", "use flowcontrol.apiserver.k8s.io/v1"),
    "flowcontrol.apiserver.k8s.io/v1beta3": (">=1.30", "MEDIUM", "use flowcontrol.apiserver.k8s.io/v1"),
    "autoscaling/v2beta1": (">=1.26", "HIGH", "use autoscaling/v2"),
    "autoscaling/v2beta2": (">=1.26", "HIGH", "use autoscaling/v2"),
    "policy/v1beta1": (">=1.25", "CRITICAL", "use policy/v1 or remove PodSecurityPolicy"),
    "storage.k8s.io/v1beta1": (">=1.27", "MEDIUM", "use storage.k8s.io/v1"),
    "node.k8s.io/v1beta1": (">=1.25", "MEDIUM", "use node.k8s.io/v1"),
}

RATING_COLORS = {"CRITICAL": RED, "CAUTION": YELLOW, "RECOMMENDED": GREEN}

SYSTEM_PROMPT = """You are a senior EKS platform engineer with deep expertise in Kubernetes upgrade paths.
Given the current cluster version, deprecated APIs found, and version lifecycle data, produce:
1. A prioritized upgrade plan with exact steps
2. Rate each step: RECOMMENDED / CAUTION / CRITICAL (not risk level — this is the action urgency)
3. Which workloads need to be updated before upgrading
4. Recommended upgrade sequence (never skip minor versions)
5. Pre-upgrade checklist
6. Post-upgrade validation commands

Use CRITICAL for steps that block upgrading, CAUTION for steps needing care, RECOMMENDED for standard steps.
Include exact aws eks update-cluster-version and kubectl commands.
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
            log.error("kubectl not found. Install: https://kubernetes.io/docs/tasks/tools/")
            sys.exit(1)
        except subprocess.TimeoutExpired:
            log.warning("kubectl timed out (attempt %d/%d)", attempt, retries)
    return ""


def progress(msg: str):
    print(f"  {CYAN}⟳{RESET}  {msg}", flush=True)


def done(msg: str):
    print(f"  {GREEN}✓{RESET}  {msg}")


def get_eks_version(cluster_name: str, region: str) -> str:
    progress(f"Fetching EKS cluster version for '{cluster_name}'...")
    try:
        client = boto3.client("eks", region_name=region)
        r = client.describe_cluster(name=cluster_name)
        version = r["cluster"]["version"]
        done(f"Cluster version: {BOLD}{version}{RESET}")
        return version
    except Exception as e:
        log.warning("boto3 EKS lookup failed (%s), falling back to kubectl...", e)
        out = run_kubectl(["version", "--short"])
        return out.split("\n")[0].replace("Server Version: v", "").strip()[:4] if out else "unknown"


def scan_deprecated_apis(dry_run: bool = False) -> list[dict]:
    if dry_run:
        log.info("[DRY RUN] Would scan cluster for deprecated API versions")
        return []

    found = []
    resource_types = [
        "deployments", "daemonsets", "statefulsets", "replicasets", "ingresses",
        "networkpolicies", "clusterroles", "clusterrolebindings", "roles",
        "rolebindings", "horizontalpodautoscalers", "poddisruptionbudgets",
        "validatingwebhookconfigurations", "mutatingwebhookconfigurations",
    ]

    for rt in resource_types:
        out = run_kubectl([
            "get", rt, "--all-namespaces", "-o",
            "jsonpath={range .items[*]}{.apiVersion} {.metadata.name} {.metadata.namespace}\\n{end}",
        ])
        if not out:
            continue
        for line in out.strip().split("\n"):
            parts = line.strip().split()
            if not parts:
                continue
            api_version = parts[0]
            name = parts[1] if len(parts) > 1 else "unknown"
            ns = parts[2] if len(parts) > 2 else "cluster-scoped"
            for deprecated, (removed_in, severity, migration) in DEPRECATED_API_MAP.items():
                if deprecated in api_version:
                    found.append({
                        "resource_type": rt,
                        "api_version": api_version,
                        "name": name,
                        "namespace": ns,
                        "removed_in": removed_in,
                        "severity": severity,
                        "migration": migration,
                    })
    return found


def format_deprecated_table(deprecated: list[dict]) -> str:
    if not deprecated:
        return "No deprecated API usages found.\n"
    lines = [f"{'SEVERITY':<10} {'RESOURCE':<40} {'API VERSION':<45} {'FIX'}"]
    lines.append("-" * 120)
    for d in sorted(deprecated, key=lambda x: x["severity"]):
        color = RED if d["severity"] == "CRITICAL" else YELLOW if d["severity"] == "HIGH" else RESET
        lines.append(
            f"{color}{d['severity']:<10}{RESET} "
            f"{d['resource_type']}/{d['name']} ({d['namespace']})".ljust(40) +
            f" {d['api_version']:<45} → {d['migration']}"
        )
    return "\n".join(lines)


def build_report(cluster_name: str, current_version: str,
                 deprecated: list[dict], analysis: str) -> str:
    lines = [
        "# EKS Cluster Upgrade Advisor",
        f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}",
        f"Cluster: **{cluster_name}** | Current Version: **{current_version}**",
        "",
        f"## Deprecated APIs Found ({len(deprecated)})",
    ]
    if deprecated:
        for d in deprecated:
            severity_tag = f"[{d['severity']}]"
            lines.append(
                f"- {severity_tag} `{d['resource_type']}/{d['name']}` ({d['namespace']}): "
                f"`{d['api_version']}` removed {d['removed_in']} → {d['migration']}"
            )
    else:
        lines.append("No deprecated APIs detected.")
    lines += ["", "## AI Upgrade Plan", "", analysis]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="EKS Cluster Upgrade Advisor")
    parser.add_argument("--cluster-name", required=True, help="EKS cluster name")
    parser.add_argument("--region", default=os.getenv("AWS_REGION", "us-east-1"))
    parser.add_argument("--dry-run", action="store_true",
                        help="Show what would run without executing")
    parser.add_argument("--output", help="Save report (.md or .html)")
    args = parser.parse_args()

    print(f"\n{BOLD}[*] EKS Cluster Upgrade Advisor{RESET}")
    print(f"    Cluster: {args.cluster_name} | Region: {args.region}\n")

    if args.dry_run:
        print(f"{CYAN}[DRY RUN] Would fetch cluster version and scan deprecated APIs.{RESET}")
        print(f"[DRY RUN] Cluster: {args.cluster_name} | Region: {args.region}")
        return

    print("[1/3] Connecting to EKS API...")
    current_version = get_eks_version(args.cluster_name, args.region)

    print("\n[2/3] Scanning for deprecated API versions in cluster...")
    deprecated = scan_deprecated_apis()
    done(f"Found {len(deprecated)} deprecated API usage(s)")

    if deprecated:
        print("\n" + format_deprecated_table(deprecated))

    lifecycle = K8S_LIFECYCLE.get(current_version[:4], {})

    print("\n[3/3] Generating AI upgrade plan...")
    user_msg = (
        f"Cluster: {args.cluster_name}\n"
        f"Current Version: {current_version}\n"
        f"EOL Date: {lifecycle.get('eol', 'unknown')}\n"
        f"Known deprecated APIs for this version: {lifecycle.get('deprecated_apis', [])}\n\n"
        f"Deprecated APIs Found In Cluster ({len(deprecated)}):\n"
        f"{json.dumps(deprecated, indent=2)}\n\n"
        f"Version lifecycle reference:\n{json.dumps(K8S_LIFECYCLE, indent=2)}\n"
    )
    analysis = ask_groq(SYSTEM_PROMPT, user_msg, max_tokens=2048)

    report = build_report(args.cluster_name, current_version, deprecated, analysis)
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
