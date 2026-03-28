"""
K1 — Kubernetes Pod Failure Analyzer
Scans namespaces for failing pods, fetches logs and describe output,
then uses AI to diagnose root causes and suggest exact fix commands.
"""

import argparse
import json
import subprocess
import sys
import os
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from shared.llm_client import ask_groq

load_dotenv()

FAILING_STATES = {"CrashLoopBackOff", "Error", "OOMKilled", "Pending", "Evicted",
                  "ImagePullBackOff", "ErrImagePull", "CreateContainerConfigError",
                  "RunContainerError", "Terminating"}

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


def run_kubectl(args: list[str]) -> str:
    """Run a kubectl command and return stdout. Returns empty string on failure."""
    try:
        result = subprocess.run(
            ["kubectl"] + args,
            capture_output=True, text=True, timeout=30
        )
        return result.stdout.strip()
    except (subprocess.TimeoutExpired, FileNotFoundError) as e:
        return f"[kubectl error: {e}]"


def get_namespaces(namespace: str | None) -> list[str]:
    if namespace:
        return [namespace]
    out = run_kubectl(["get", "namespaces", "-o", "jsonpath={.items[*].metadata.name}"])
    return out.split() if out else []


def get_failing_pods(namespace: str) -> list[dict]:
    out = run_kubectl([
        "get", "pods", "-n", namespace,
        "-o", "json"
    ])
    if not out or out.startswith("[kubectl"):
        return []
    try:
        data = json.loads(out)
    except json.JSONDecodeError:
        return []

    failing = []
    for pod in data.get("items", []):
        name = pod["metadata"]["name"]
        phase = pod.get("status", {}).get("phase", "Unknown")

        # Check container statuses
        container_statuses = pod.get("status", {}).get("containerStatuses", [])
        init_statuses = pod.get("status", {}).get("initContainerStatuses", [])
        all_statuses = container_statuses + init_statuses

        reason = None
        for cs in all_statuses:
            state = cs.get("state", {})
            waiting = state.get("waiting", {})
            terminated = state.get("terminated", {})
            if waiting.get("reason") in FAILING_STATES or waiting.get("reason"):
                if waiting.get("reason") not in ("Completed", "Running", None):
                    reason = waiting.get("reason")
                    break
            if terminated.get("reason") == "OOMKilled":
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
    if not logs or logs.startswith("[kubectl"):
        logs = run_kubectl(["logs", name, "-n", namespace,
                            "--tail=100", "--all-containers"])
    return {"describe": describe, "logs": logs}


def analyze_pod(pod: dict, details: dict) -> str:
    user_msg = f"""FAILING POD: {pod['name']} in namespace {pod['namespace']}
STATUS: {pod['reason']}

--- KUBECTL DESCRIBE ---
{details['describe'][:3000]}

--- RECENT LOGS ---
{details['logs'][:2000]}
"""
    return ask_groq(SYSTEM_PROMPT, user_msg, max_tokens=1024)


def build_report(findings: list[dict]) -> str:
    lines = [
        "# Kubernetes Pod Failure Analysis",
        f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}",
        f"Total failing pods: {len(findings)}",
        "",
    ]
    for f in findings:
        lines.append(f"## Pod: {f['pod']} (namespace: {f['namespace']})")
        lines.append(f"**Status:** {f['status']}")
        lines.append("")
        lines.append(f['analysis'])
        lines.append("\n---\n")
    return "\n".join(lines)


def save_output(content: str, path: str):
    if path.endswith(".html"):
        html = f"<html><body><pre>{content}</pre></body></html>"
        Path(path).write_text(html)
    else:
        Path(path).write_text(content)
    print(f"\n[+] Report saved to {path}")


def main():
    parser = argparse.ArgumentParser(description="Kubernetes Pod Failure Analyzer")
    parser.add_argument("--namespace", "-n", help="Scope to a single namespace")
    parser.add_argument("--output", "-o", help="Save report to file (.md or .html)")
    args = parser.parse_args()

    print("[*] Kubernetes Pod Failure Analyzer")
    print("[*] Scanning for failing pods...\n")

    namespaces = get_namespaces(args.namespace)
    if not namespaces:
        print("[ERROR] No namespaces found. Is kubectl configured?")
        sys.exit(1)

    findings = []
    for ns in namespaces:
        failing = get_failing_pods(ns)
        if not failing:
            continue
        print(f"[+] Namespace '{ns}': {len(failing)} failing pod(s)")
        for pod in failing:
            print(f"    Analyzing pod: {pod['name']} ({pod['reason']})...")
            details = get_pod_details(pod["name"], ns)
            analysis = analyze_pod(pod, details)
            findings.append({
                "pod": pod["name"],
                "namespace": ns,
                "status": pod["reason"],
                "analysis": analysis,
            })
            print(f"    Done.\n")

    if not findings:
        print("[OK] No failing pods found across all namespaces.")
        return

    report = build_report(findings)
    print("\n" + "=" * 60)
    print(report)

    if args.output:
        save_output(report, args.output)


if __name__ == "__main__":
    main()
