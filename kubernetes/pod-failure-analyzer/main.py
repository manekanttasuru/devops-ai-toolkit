"""
K1 — Kubernetes Pod Failure Analyzer
Scans namespaces for failing pods, fetches logs and describe output,
then uses AI to diagnose root causes and suggest exact fix commands.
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

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)

# ANSI color codes
RED = "\033[91m"
YELLOW = "\033[93m"
GREEN = "\033[92m"
CYAN = "\033[96m"
RESET = "\033[0m"
BOLD = "\033[1m"

FAILING_STATES = {
    "CrashLoopBackOff", "Error", "OOMKilled", "Pending", "Evicted",
    "ImagePullBackOff", "ErrImagePull", "CreateContainerConfigError",
    "RunContainerError", "Terminating",
}

# Color mapping per failure reason
REASON_COLORS = {
    "CrashLoopBackOff": RED,
    "OOMKilled": RED,
    "Error": RED,
    "Evicted": RED,
    "ImagePullBackOff": YELLOW,
    "ErrImagePull": YELLOW,
    "Pending": YELLOW,
    "Terminating": YELLOW,
    "CreateContainerConfigError": YELLOW,
}

SYSTEM_PROMPT = """You are a senior Kubernetes SRE with 10+ years of production experience.
You will receive details about a failing pod including its status, describe output, and recent logs.
Your job is to:
1. Diagnose the most likely root cause (OOMKill, CrashLoop, missing config, dependency failure, etc.)
2. Explain the failure in 2-3 clear sentences.
3. Provide exact kubectl commands to fix the issue — be specific, not generic.
4. Rate severity: CRITICAL / HIGH / MEDIUM / LOW.

Format your response as:
ROOT CAUSE: <one line>
SEVERITY: <CRITICAL|HIGH|MEDIUM|LOW>
EXPLANATION: <2-3 sentences>
FIX COMMANDS:
  <exact kubectl commands, one per line>
"""


def run_kubectl(args: list[str], retries: int = 3, delay: float = 2.0) -> str:
    """Run a kubectl command with retry logic. Returns empty string on all failures."""
    for attempt in range(1, retries + 1):
        try:
            result = subprocess.run(
                ["kubectl"] + args,
                capture_output=True, text=True, timeout=30,
            )
            if result.returncode == 0:
                return result.stdout.strip()
            if attempt < retries:
                log.debug("kubectl returned %d, retrying (%d/%d)...",
                          result.returncode, attempt, retries)
                time.sleep(delay)
        except FileNotFoundError:
            log.error(
                "kubectl not found. Install it: https://kubernetes.io/docs/tasks/tools/"
            )
            sys.exit(1)
        except subprocess.TimeoutExpired:
            log.warning("kubectl timed out (attempt %d/%d)", attempt, retries)
            if attempt < retries:
                time.sleep(delay)
    return ""


def colorize(text: str, reason: str) -> str:
    color = REASON_COLORS.get(reason, RESET)
    return f"{color}{text}{RESET}"


def get_namespaces(namespace: str | None) -> list[str]:
    if namespace:
        return [namespace]
    out = run_kubectl(["get", "namespaces", "-o", "jsonpath={.items[*].metadata.name}"])
    if not out:
        log.error(
            "No namespaces returned. Verify kubectl is configured:\n"
            "  kubectl config current-context\n"
            "  kubectl get nodes"
        )
        sys.exit(1)
    return out.split()


def get_failing_pods(namespace: str) -> list[dict]:
    out = run_kubectl(["get", "pods", "-n", namespace, "-o", "json"])
    if not out:
        return []
    try:
        data = json.loads(out)
    except json.JSONDecodeError:
        return []

    failing = []
    for pod in data.get("items", []):
        name = pod["metadata"]["name"]
        phase = pod.get("status", {}).get("phase", "Unknown")

        container_statuses = pod.get("status", {}).get("containerStatuses", [])
        init_statuses = pod.get("status", {}).get("initContainerStatuses", [])

        reason = None
        for cs in container_statuses + init_statuses:
            state = cs.get("state", {})
            waiting_reason = state.get("waiting", {}).get("reason")
            terminated_reason = state.get("terminated", {}).get("reason")
            if waiting_reason and waiting_reason not in ("Completed", "Running"):
                reason = waiting_reason
                break
            if terminated_reason == "OOMKilled":
                reason = "OOMKilled"
                break

        if phase in ("Failed", "Pending", "Unknown") or reason:
            failing.append({
                "name": name,
                "namespace": namespace,
                "phase": phase,
                "reason": reason or phase,
            })
    return failing


def get_pod_details(name: str, namespace: str) -> dict:
    describe = run_kubectl(["describe", "pod", name, "-n", namespace])
    logs = run_kubectl(["logs", name, "-n", namespace, "--previous",
                        "--tail=100", "--all-containers"])
    if not logs:
        logs = run_kubectl(["logs", name, "-n", namespace,
                            "--tail=100", "--all-containers"])
    return {"describe": describe or "(no describe output)", "logs": logs or "(no logs)"}


def analyze_pod(pod: dict, details: dict) -> str:
    user_msg = (
        f"FAILING POD: {pod['name']} in namespace {pod['namespace']}\n"
        f"STATUS: {pod['reason']}\n\n"
        f"--- KUBECTL DESCRIBE ---\n{details['describe'][:3000]}\n\n"
        f"--- RECENT LOGS ---\n{details['logs'][:2000]}\n"
    )
    return ask_groq(SYSTEM_PROMPT, user_msg, max_tokens=1024)


def build_report(findings: list[dict], ns_count: int) -> str:
    lines = [
        "# Kubernetes Pod Failure Analysis",
        f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}",
        f"Found **{len(findings)} failing pod(s)** across **{ns_count} namespace(s)**",
        "",
    ]
    for f in findings:
        lines.append(f"## Pod: {f['pod']} (namespace: {f['namespace']})")
        lines.append(f"**Status:** {f['status']}")
        lines.append("")
        lines.append(f["analysis"])
        lines.append("\n---\n")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Kubernetes Pod Failure Analyzer")
    parser.add_argument("--namespace", "-n", help="Scope to a single namespace")
    parser.add_argument("--all-namespaces", "-A", action="store_true",
                        help="Scan all namespaces (default behavior)")
    parser.add_argument("--dry-run", action="store_true",
                        help="Show what would be analyzed without running AI")
    parser.add_argument("--output", "-o", help="Save report (.md or .html)")
    args = parser.parse_args()

    print(f"\n{BOLD}[*] Kubernetes Pod Failure Analyzer{RESET}")

    if args.dry_run:
        print(f"{CYAN}[DRY RUN] Would scan namespaces for failing pods.{RESET}")
        namespaces = get_namespaces(args.namespace)
        print(f"[DRY RUN] Namespaces to scan: {namespaces}")
        return

    print("[*] Scanning for failing pods...\n")

    namespaces = get_namespaces(args.namespace)
    log.info("Scanning %d namespace(s): %s", len(namespaces), ", ".join(namespaces))

    findings = []
    scanned_ns = 0

    for ns in namespaces:
        failing = get_failing_pods(ns)
        if not failing:
            continue
        scanned_ns += 1
        print(f"[+] Namespace '{ns}': {len(failing)} failing pod(s)")

        for pod in failing:
            colored_reason = colorize(pod["reason"], pod["reason"])
            print(f"    {BOLD}Analyzing:{RESET} {pod['name']} [{colored_reason}]...")

            details = get_pod_details(pod["name"], ns)
            analysis = analyze_pod(pod, details)

            findings.append({
                "pod": pod["name"],
                "namespace": ns,
                "status": pod["reason"],
                "analysis": analysis,
            })
            print(f"    {GREEN}Done.{RESET}\n")

    # Summary line
    if not findings:
        print(f"{GREEN}[OK] No failing pods found across all namespaces.{RESET}")
        return

    print(f"\n{BOLD}{'=' * 60}{RESET}")
    print(f"{RED if findings else GREEN}"
          f"  SUMMARY: Found {len(findings)} failing pod(s) across "
          f"{scanned_ns} namespace(s){RESET}")
    print(f"{BOLD}{'=' * 60}{RESET}\n")

    report = build_report(findings, scanned_ns)
    print(report)

    if args.output:
        if args.output.endswith(".html"):
            Path(args.output).write_text(
                f"<html><body><pre>{report}</pre></body></html>"
            )
        else:
            Path(args.output).write_text(report)
        log.info("Report saved to %s", args.output)


if __name__ == "__main__":
    main()
