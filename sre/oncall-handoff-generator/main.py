"""
S2 — On-Call Handoff Generator
Generates a professional on-call handoff document with current system state,
active concerns, and recommended first actions for the incoming engineer.
"""

import argparse
import os
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

import boto3
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from shared.llm_client import ask_groq

load_dotenv()

SYSTEM_PROMPT = """You are a senior SRE writing a thorough, professional on-call handoff brief.
Given the provided information, produce a clean handoff document with these sections:

## Current System State
One-paragraph health assessment.

## Active Concerns
Ranked by urgency (most urgent first). For each concern: what it is, why it matters, what's being done.

## Recent Changes
Timeline of recent changes and their potential impact.

## Known Issues
Existing known issues with workarounds or status.

## Things To Watch
Specific metrics, logs, or behaviors the incoming engineer should monitor.

## Recommended First Actions
Prioritized list of what the incoming engineer should do in their first 30 minutes.

Be specific and actionable. Avoid vague statements.
"""


def fetch_cloudwatch_alarms(region: str) -> list[dict]:
    """Fetch all CloudWatch alarms currently in ALARM state."""
    try:
        cw = boto3.client("cloudwatch", region_name=region)
        r = cw.describe_alarms(StateValue="ALARM")
        alarms = []
        for alarm in r.get("MetricAlarms", []):
            alarms.append({
                "name": alarm["AlarmName"],
                "reason": alarm.get("StateReason", ""),
                "metric": alarm.get("MetricName", ""),
                "threshold": alarm.get("Threshold", ""),
                "updated": str(alarm.get("StateUpdatedTimestamp", "")),
            })
        return alarms
    except Exception as e:
        print(f"[WARN] Could not fetch CloudWatch alarms: {e}")
        return []


def get_inputs_interactive(active_alarms: list[dict]) -> dict:
    print("\n[*] On-Call Handoff Generator — Interactive Mode")
    print("[*] Fill in what you know. Press Enter to skip.\n")

    deployments = input(
        "Recent deployments in last 24h (service/version/time): "
    ).strip()

    open_incidents = input(
        "Open incidents or active pages: "
    ).strip()

    known_issues = input(
        "Known issues or degraded services: "
    ).strip()

    context = input(
        "Other context the incoming engineer needs: "
    ).strip()

    if active_alarms:
        print(f"\n[*] Auto-fetched {len(active_alarms)} active CloudWatch alarm(s):")
        for a in active_alarms:
            print(f"    [{a['name']}] {a['reason'][:80]}")

    return {
        "deployments": deployments,
        "open_incidents": open_incidents,
        "known_issues": known_issues,
        "context": context,
        "active_alarms": active_alarms,
    }


def build_handoff_context(inputs: dict) -> str:
    lines = [
        f"Handoff time: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}",
        "",
    ]

    if inputs.get("active_alarms"):
        lines.append(f"ACTIVE ALARMS ({len(inputs['active_alarms'])}):")
        for a in inputs["active_alarms"]:
            lines.append(f"  [{a['name']}] {a['reason'][:100]}")
        lines.append("")

    if inputs.get("deployments"):
        lines.append(f"RECENT DEPLOYMENTS:\n{inputs['deployments']}\n")

    if inputs.get("open_incidents"):
        lines.append(f"OPEN INCIDENTS:\n{inputs['open_incidents']}\n")

    if inputs.get("known_issues"):
        lines.append(f"KNOWN ISSUES:\n{inputs['known_issues']}\n")

    if inputs.get("context"):
        lines.append(f"ADDITIONAL CONTEXT:\n{inputs['context']}\n")

    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="On-Call Handoff Generator")
    parser.add_argument("--cloudwatch", action="store_true",
                        help="Auto-fetch active CloudWatch alarms")
    parser.add_argument("--deployments", help="Recent deployments")
    parser.add_argument("--incidents", help="Open incidents")
    parser.add_argument("--known-issues", help="Known issues")
    parser.add_argument("--context", help="Additional context")
    parser.add_argument("--output", help="Save handoff (.md or .html)")
    args = parser.parse_args()

    print("[*] On-Call Handoff Generator\n")

    active_alarms = []
    if args.cloudwatch:
        region = os.getenv("AWS_REGION", "us-east-1")
        print(f"[*] Fetching active CloudWatch alarms from {region}...")
        active_alarms = fetch_cloudwatch_alarms(region)
        print(f"    Found {len(active_alarms)} alarm(s) in ALARM state")

    if args.deployments or args.incidents or args.known_issues or args.context:
        inputs = {
            "deployments": args.deployments or "",
            "open_incidents": args.incidents or "",
            "known_issues": args.known_issues or "",
            "context": args.context or "",
            "active_alarms": active_alarms,
        }
    else:
        inputs = get_inputs_interactive(active_alarms)

    print("\n[*] Generating handoff document...")
    context_text = build_handoff_context(inputs)
    handoff = ask_groq(SYSTEM_PROMPT, context_text, max_tokens=2048)

    header = "\n".join([
        "# On-Call Handoff Brief",
        f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}",
        "",
        "---",
        "",
    ])

    full_doc = header + handoff

    print("\n" + "=" * 60)
    print(full_doc)

    if args.output:
        if args.output.endswith(".html"):
            Path(args.output).write_text(
                f"<html><body><pre>{full_doc}</pre></body></html>"
            )
        else:
            Path(args.output).write_text(full_doc)
        print(f"\n[+] Handoff saved to {args.output}")


if __name__ == "__main__":
    main()
