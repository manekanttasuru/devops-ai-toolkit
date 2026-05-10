"""
S2 — On-Call Handoff Generator
Generates a professional on-call handoff document with current system state,
active concerns, and recommended first actions for the incoming engineer.
"""

import argparse
import logging
import os
import sys
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path

import boto3
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from shared.llm_client import ask_groq

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s",
                    datefmt="%H:%M:%S")
log = logging.getLogger(__name__)

RED = "\033[91m"
YELLOW = "\033[93m"
GREEN = "\033[92m"
CYAN = "\033[96m"
RESET = "\033[0m"

ALARM_STATE_COLOR = {"ALARM": RED, "INSUFFICIENT_DATA": YELLOW, "OK": GREEN}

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


def fetch_cloudwatch_alarms(region: str) -> list:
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
                "state": alarm.get("StateValue", "ALARM"),
            })
        return alarms
    except Exception as e:
        log.warning("Could not fetch CloudWatch alarms: %s", e)
        return []


def print_alarms(active_alarms: list):
    """Print color-coded alarm list."""
    if not active_alarms:
        print(f"  {GREEN}No active alarms{RESET}")
        return
    for a in active_alarms:
        color = ALARM_STATE_COLOR.get(a.get("state", "ALARM"), RED)
        print(f"  {color}[{a['state']}]{RESET} {a['name']}")
        if a.get("reason"):
            print(f"           {a['reason'][:90]}")


def get_inputs_interactive(active_alarms: list) -> dict:
    print("\n[*] On-Call Handoff Generator — Interactive Mode")
    print("[*] Fill in what you know. Press Enter to skip.\n")

    team = input("Incoming team/engineer name: ").strip()
    shift_start = input("Shift start time (e.g. 18:00 UTC) [now]: ").strip()
    deployments = input("Recent deployments in last 24h (service/version/time): ").strip()
    open_incidents = input("Open incidents or active pages: ").strip()
    known_issues = input("Known issues or degraded services: ").strip()
    context = input("Other context the incoming engineer needs: ").strip()

    if active_alarms:
        print(f"\n[*] Auto-fetched {len(active_alarms)} active CloudWatch alarm(s):")
        print_alarms(active_alarms)

    return {
        "team": team,
        "shift_start": shift_start or datetime.utcnow().strftime("%H:%M UTC"),
        "deployments": deployments,
        "open_incidents": open_incidents,
        "known_issues": known_issues,
        "context": context,
        "active_alarms": active_alarms,
    }


def build_handoff_context(inputs: dict) -> str:
    lines = [
        f"Handoff time: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}",
    ]

    if inputs.get("team"):
        lines.append(f"Incoming engineer/team: {inputs['team']}")
    if inputs.get("shift_start"):
        lines.append(f"Shift start: {inputs['shift_start']}")

    lines.append("")

    if inputs.get("active_alarms"):
        lines.append(f"ACTIVE ALARMS ({len(inputs['active_alarms'])}):")
        for a in inputs["active_alarms"]:
            lines.append(f"  [{a.get('state', 'ALARM')}] {a['name']}: {a['reason'][:100]}")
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
    t0 = time.time()
    parser = argparse.ArgumentParser(description="On-Call Handoff Generator")
    parser.add_argument("--cloudwatch", action="store_true",
                        help="Auto-fetch active CloudWatch alarms")
    parser.add_argument("--team", help="Incoming engineer or team name")
    parser.add_argument("--shift-start", help="Shift start time (e.g. '18:00 UTC')")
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
        log.info("Fetching active CloudWatch alarms from %s...", region)
        active_alarms = fetch_cloudwatch_alarms(region)
        log.info("Found %d alarm(s) in ALARM state", len(active_alarms))
        print_alarms(active_alarms)
        print()

    if args.deployments or args.incidents or args.known_issues or args.context or args.team:
        inputs = {
            "team": args.team or "",
            "shift_start": args.shift_start or datetime.utcnow().strftime("%H:%M UTC"),
            "deployments": args.deployments or "",
            "open_incidents": args.incidents or "",
            "known_issues": args.known_issues or "",
            "context": args.context or "",
            "active_alarms": active_alarms,
        }
    else:
        inputs = get_inputs_interactive(active_alarms)

    log.info("Generating handoff document...")
    context_text = build_handoff_context(inputs)
    handoff = ask_groq(SYSTEM_PROMPT, context_text, max_tokens=2048)

    team_line = f"To: {inputs['team']}" if inputs.get("team") else ""
    header = "\n".join(filter(None, [
        "# On-Call Handoff Brief",
        f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}",
        team_line,
        f"Shift start: {inputs.get('shift_start', '')}",
        "",
        "---",
        "",
    ]))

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
        log.info("Handoff saved to %s", args.output)

    elapsed = time.time() - t0
    print(f"\n    Execution time: {elapsed:.1f}s")


if __name__ == "__main__":
    main()
