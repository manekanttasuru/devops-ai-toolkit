"""
K4 — Kubernetes Network Policy Analyzer
Identifies pods with no NetworkPolicy coverage and overly permissive policies.
Generates suggested NetworkPolicy YAML for the top unprotected namespaces.
"""

import argparse
import json
import logging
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

BOLD = "\033[1m"
RED = "\033[91m"
YELLOW = "\033[93m"
GREEN = "\033[92m"
CYAN = "\033[96m"
RESET = "\033[0m"

SYSTEM_KUBE_NAMESPACES = {"kube-system", "kube-public", "kube-node-lease"}

SYSTEM_PROMPT = """You are a senior Kubernetes security engineer specializing in network segmentation.
Given the provided pod and NetworkPolicy coverage data:
1. Identify coverage gaps — namespaces with no NetworkPolicy (fully open traffic)
2. Flag overly permissive policies (0.0.0.0/0, missing podSelector/namespaceSelector)
3. Explain the blast radius of each gap
4. Generate complete, production-ready NetworkPolicy YAML for the TOP 3 unprotected namespaces:
   - Default deny-all ingress and egress
   - Appropriate allow rules based on namespace name/purpose
5. Rate each gap: CRITICAL / HIGH / MEDIUM / LOW

Include actual YAML blocks using ```yaml fences.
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


def get_all_pods() -> dict[str, list[dict]]:
    out = run_kubectl(["get", "pods", "--all-namespaces", "-o", "json"])
    ns_pods: dict[str, list] = {}
    try:
        for pod in json.loads(out).get("items", []):
            ns = pod["metadata"]["namespace"]
            ns_pods.setdefault(ns, []).append({
                "name": pod["metadata"]["name"],
                "labels": pod["metadata"].get("labels", {}),
            })
    except Exception:
        pass
    return ns_pods


def get_network_policies() -> dict[str, list[dict]]:
    out = run_kubectl(["get", "networkpolicies", "--all-namespaces", "-o", "json"])
    ns_policies: dict[str, list] = {}
    try:
        for pol in json.loads(out).get("items", []):
            ns = pol["metadata"]["namespace"]
            spec = pol.get("spec", {})
            warnings = []

            for rule in spec.get("ingress", []) + spec.get("egress", []):
                for entry in rule.get("from", []) + rule.get("to", []):
                    cidr = entry.get("ipBlock", {}).get("cidr", "")
                    if cidr in ("0.0.0.0/0", "::/0"):
                        warnings.append(f"OPEN CIDR: {cidr}")

            if not spec.get("podSelector"):
                warnings.append("Empty podSelector (applies to ALL pods)")

            ns_policies.setdefault(ns, []).append({
                "name": pol["metadata"]["name"],
                "pod_selector": spec.get("podSelector", {}),
                "ingress_rules": len(spec.get("ingress", [])),
                "egress_rules": len(spec.get("egress", [])),
                "warnings": warnings,
            })
    except Exception:
        pass
    return ns_policies


def compute_coverage(pods: dict, policies: dict) -> tuple[int, int, float]:
    """Returns (covered_pod_count, total_pod_count, coverage_pct)."""
    total = 0
    covered = 0
    for ns, pod_list in pods.items():
        if ns in SYSTEM_KUBE_NAMESPACES:
            continue
        total += len(pod_list)
        if ns in policies:
            covered += len(pod_list)
    pct = (covered / total * 100) if total > 0 else 0.0
    return covered, total, pct


def build_analysis_input(pods: dict, policies: dict) -> str:
    lines = []
    uncovered = []
    for ns in sorted(set(pods) | set(policies)):
        if ns in SYSTEM_KUBE_NAMESPACES:
            continue
        pod_list = pods.get(ns, [])
        pol_list = policies.get(ns, [])
        coverage = f"{GREEN}COVERED{RESET}" if pol_list else f"{RED}NO POLICY (OPEN){RESET}"
        lines.append(f"\nNamespace: {ns} — {coverage}")
        lines.append(f"  Pods ({len(pod_list)}): {[p['name'] for p in pod_list[:5]]}")
        if pol_list:
            for p in pol_list:
                warning_str = f" ⚠ {p['warnings']}" if p["warnings"] else ""
                lines.append(f"  Policy: {p['name']}{warning_str}")
        else:
            lines.append("  ** No NetworkPolicies — all ingress/egress traffic allowed **")
            uncovered.append(ns)
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Kubernetes Network Policy Analyzer")
    parser.add_argument("--dry-run", action="store_true",
                        help="Show what would be analyzed without running AI")
    parser.add_argument("--output", help="Save report (.md or .html)")
    args = parser.parse_args()

    print(f"\n{BOLD}[*] Kubernetes Network Policy Analyzer{RESET}\n")

    if args.dry_run:
        print(f"{CYAN}[DRY RUN] Would fetch pods and NetworkPolicies across all namespaces.{RESET}")
        return

    print("[1/3] Fetching all pods across namespaces...")
    pods = get_all_pods()
    total_pods = sum(len(v) for v in pods.values())
    log.info("Found %d pods across %d namespaces", total_pods, len(pods))

    print("[2/3] Fetching all NetworkPolicies...")
    policies = get_network_policies()
    total_policies = sum(len(v) for v in policies.values())
    log.info("Found %d policies across %d namespaces", total_policies, len(policies))

    covered, total, coverage_pct = compute_coverage(pods, policies)
    uncovered_ns = [
        ns for ns in pods
        if ns not in policies and ns not in SYSTEM_KUBE_NAMESPACES
    ]

    # Coverage summary
    color = GREEN if coverage_pct >= 80 else YELLOW if coverage_pct >= 50 else RED
    print(f"\n  {BOLD}Coverage:{RESET} {color}{coverage_pct:.1f}%{RESET} "
          f"({covered}/{total} non-system pods have NetworkPolicy coverage)")
    print(f"  Uncovered namespaces: {len(uncovered_ns)}")
    if uncovered_ns:
        for ns in uncovered_ns:
            print(f"    {RED}✗{RESET} {ns}")

    print("\n[3/3] Running AI analysis and generating policy YAML...")
    analysis_input = build_analysis_input(pods, policies)
    analysis = ask_groq(SYSTEM_PROMPT, analysis_input, max_tokens=2048)

    report = "\n".join([
        "# Kubernetes Network Policy Analysis",
        f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}",
        f"**Coverage: {coverage_pct:.1f}%** ({covered}/{total} pods covered)",
        f"Uncovered namespaces: {len(uncovered_ns)}",
        "",
        "## Coverage Map",
        "```",
        analysis_input,
        "```",
        "",
        "## AI Analysis & Suggested Policies",
        "",
        analysis,
    ])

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
