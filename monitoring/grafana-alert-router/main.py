"""
M3 — Grafana Alert Router
Accepts Grafana webhook JSON, classifies severity/team using AI,
and optionally routes to Slack.
"""

import argparse
import json
import logging
import os
import sys
import time
from datetime import datetime
from pathlib import Path

import requests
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

SEVERITY_COLOR = {"P1": RED, "P2": YELLOW, "P3": CYAN, "P4": GREEN}
ESCALATION_TIMEOUT_MINUTES = {"P1": 5, "P2": 15, "P3": 60, "P4": 0}

ALERT_LOG_FILE = "alerts.log"

SYSTEM_PROMPT = """You are a senior SRE alert triage specialist.
Given the Grafana alert data, classify and route it.

Return ONLY valid JSON with these exact fields:
{
  "severity": "P1|P2|P3|P4",
  "team": "infra|app|data|security|on-call",
  "explanation": "Plain English explanation (not technical jargon, max 2 sentences)",
  "first_action": "Specific first response action to take right now",
  "escalate": true|false
}

P1 = service down / data loss / security breach
P2 = degraded performance / elevated error rate
P3 = warning trend / approaching threshold
P4 = informational / minor anomaly

Team assignment:
- infra: kubernetes, ec2, networking, storage
- app: application errors, latency, business logic
- data: database, queues, pipelines
- security: auth failures, unusual access patterns
- on-call: anything unclear or multi-system
"""


def parse_grafana_webhook(data: dict) -> str:
    """Extract relevant fields from Grafana webhook payload."""
    lines = []

    title = data.get("title", data.get("ruleName", "Unknown Alert"))
    state = data.get("state", data.get("status", "alerting"))
    message = data.get("message", "")

    lines.append(f"Alert: {title}")
    lines.append(f"State: {state}")

    if message:
        lines.append(f"Message: {message}")

    for alert in data.get("alerts", []):
        labels = alert.get("labels", {})
        annotations = alert.get("annotations", {})
        values = alert.get("values", {})
        status = alert.get("status", "")

        lines.append(f"\nAlert instance:")
        lines.append(f"  Status: {status}")
        lines.append(f"  Labels: {json.dumps(labels)}")
        lines.append(f"  Annotations: {json.dumps(annotations)}")
        if values:
            lines.append(f"  Values: {json.dumps(values)}")

    for match in data.get("evalMatches", []):
        lines.append(f"  Metric: {match.get('metric')} = {match.get('value')}")

    return "\n".join(lines)


def route_to_slack(routing: dict, webhook_url: str, alert_title: str, dry_run: bool = False):
    """Post formatted alert to Slack."""
    severity_emoji = {"P1": "🚨", "P2": "⚠️", "P3": "📊", "P4": "ℹ️"}
    emoji = severity_emoji.get(routing["severity"], "🔔")
    timeout = ESCALATION_TIMEOUT_MINUTES.get(routing["severity"], 0)

    payload = {
        "blocks": [
            {
                "type": "header",
                "text": {"type": "plain_text",
                         "text": f"{emoji} [{routing['severity']}] {alert_title}"}
            },
            {
                "type": "section",
                "fields": [
                    {"type": "mrkdwn", "text": f"*Team:* {routing['team']}"},
                    {"type": "mrkdwn", "text": f"*Severity:* {routing['severity']}"},
                    {"type": "mrkdwn", "text": f"*Escalate:* {'Yes' if routing['escalate'] else 'No'}"},
                    {"type": "mrkdwn", "text": f"*First Action:* {routing['first_action']}"},
                ]
            },
            {
                "type": "section",
                "text": {"type": "mrkdwn", "text": f"*Summary:* {routing['explanation']}"}
            },
        ]
    }

    if routing.get("escalate") and timeout > 0:
        payload["blocks"].append({
            "type": "context",
            "elements": [{"type": "mrkdwn",
                          "text": f"⏰ Escalate if not resolved in {timeout} minutes"}]
        })

    if dry_run:
        log.info("[DRY RUN] Would post to Slack: %s [%s] → team:%s",
                 alert_title, routing["severity"], routing["team"])
        return

    try:
        resp = requests.post(webhook_url, json=payload, timeout=10)
        if resp.status_code == 200:
            log.info("Alert posted to Slack")
        else:
            log.warning("Slack returned %s: %s", resp.status_code, resp.text)
    except Exception as e:
        log.error("Failed to post to Slack: %s", e)


def append_alert_history(result: dict):
    """Append routing result to alerts.log for audit trail."""
    line = json.dumps(result) + "\n"
    with open(ALERT_LOG_FILE, "a") as f:
        f.write(line)


def print_routing_result(result: dict):
    """Color-coded terminal output based on severity."""
    severity = result.get("severity", "P4")
    color = SEVERITY_COLOR.get(severity, RESET)
    timeout = ESCALATION_TIMEOUT_MINUTES.get(severity, 0)

    print("\n" + "=" * 60)
    print(f"{color}  [{severity}] {result['alert_title']}{RESET}")
    print(f"  Team:     {result.get('team', 'on-call')}")
    print(f"  Escalate: {'Yes' if result.get('escalate') else 'No'}", end="")
    if result.get("escalate") and timeout > 0:
        print(f"  {YELLOW}(within {timeout} min){RESET}", end="")
    print()
    print(f"  Summary:  {result.get('explanation', '')}")
    print(f"  Action:   {result.get('first_action', '')}")
    print(f"  Time:     {result.get('timestamp', '')}")
    print("=" * 60)


def main():
    t0 = time.time()
    parser = argparse.ArgumentParser(description="Grafana Alert Router")
    parser.add_argument("--webhook", help="Path to Grafana webhook JSON file")
    parser.add_argument("--slack", action="store_true",
                        help="Post to Slack (requires SLACK_WEBHOOK_URL)")
    parser.add_argument("--dry-run", action="store_true",
                        help="Classify but do not send Slack notification")
    parser.add_argument("--no-history", action="store_true",
                        help="Skip appending to alerts.log")
    parser.add_argument("--output", help="Save routing result (.md or .html)")
    args = parser.parse_args()

    print("[*] Grafana Alert Router\n")

    if args.webhook:
        webhook_file = Path(args.webhook)
        if not webhook_file.exists():
            log.error("Webhook file not found: %s", args.webhook)
            sys.exit(1)
        webhook_data = json.loads(webhook_file.read_text())
        log.info("Loaded webhook from %s", args.webhook)
    elif not sys.stdin.isatty():
        log.info("Reading webhook from stdin...")
        webhook_data = json.loads(sys.stdin.read())
    else:
        log.info("No input provided, using demo alert data")
        webhook_data = {
            "title": "High Error Rate - payment-service",
            "state": "alerting",
            "message": "Error rate exceeded 5% for 5 minutes",
            "alerts": [{
                "status": "firing",
                "labels": {"service": "payment-service", "env": "production",
                           "alertname": "HighErrorRate"},
                "annotations": {"summary": "payment-service error rate is 8.3%",
                                "description": "P99 latency also elevated at 2.1s"},
                "values": {"error_rate": 0.083, "p99_latency_ms": 2100},
            }]
        }

    log.info("Parsing alert payload...")
    alert_text = parse_grafana_webhook(webhook_data)
    alert_title = webhook_data.get("title", webhook_data.get("ruleName", "Alert"))

    log.info("Classifying alert with AI...")
    raw_routing = ask_groq(SYSTEM_PROMPT, alert_text, max_tokens=512)

    routing = {}
    try:
        start = raw_routing.find("{")
        end = raw_routing.rfind("}") + 1
        routing = json.loads(raw_routing[start:end])
    except Exception:
        routing = {
            "severity": "P2",
            "team": "on-call",
            "explanation": raw_routing[:200],
            "first_action": "Check service dashboards and recent deployments.",
            "escalate": False,
        }

    result = {
        "timestamp": datetime.utcnow().isoformat() + "Z",
        "alert_title": alert_title,
        **routing,
    }

    print_routing_result(result)

    if not args.no_history:
        append_alert_history(result)
        log.info("Appended to %s", ALERT_LOG_FILE)

    if args.slack or args.dry_run:
        slack_url = os.getenv("SLACK_WEBHOOK_URL")
        if not slack_url and not args.dry_run:
            log.error("SLACK_WEBHOOK_URL not set in environment.")
        else:
            route_to_slack(routing, slack_url or "", alert_title, dry_run=args.dry_run)

    if args.output:
        content = json.dumps(result, indent=2)
        if args.output.endswith(".html"):
            Path(args.output).write_text(f"<html><body><pre>{content}</pre></body></html>")
        else:
            Path(args.output).write_text(content)
        log.info("Result saved to %s", args.output)

    elapsed = time.time() - t0
    print(f"\n    Execution time: {elapsed:.1f}s")


if __name__ == "__main__":
    main()
