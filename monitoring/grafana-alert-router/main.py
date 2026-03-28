"""
M3 — Grafana Alert Router
Accepts Grafana webhook JSON, classifies severity/team using AI,
and optionally routes to Slack.
"""

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

import requests
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from shared.llm_client import ask_groq

load_dotenv()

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

    # Grafana unified alerting format
    title = data.get("title", data.get("ruleName", "Unknown Alert"))
    state = data.get("state", data.get("status", "alerting"))
    message = data.get("message", "")

    lines.append(f"Alert: {title}")
    lines.append(f"State: {state}")

    if message:
        lines.append(f"Message: {message}")

    # Alerts list (unified alerting)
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

    # Legacy format
    eval_matches = data.get("evalMatches", [])
    for match in eval_matches:
        lines.append(f"  Metric: {match.get('metric')} = {match.get('value')}")

    return "\n".join(lines)


def route_to_slack(routing: dict, webhook_url: str, alert_title: str):
    """Post formatted alert to Slack."""
    severity_emoji = {"P1": "🚨", "P2": "⚠️", "P3": "📊", "P4": "ℹ️"}
    emoji = severity_emoji.get(routing["severity"], "🔔")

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
            }
        ]
    }

    try:
        resp = requests.post(webhook_url, json=payload, timeout=10)
        if resp.status_code == 200:
            print(f"[+] Alert posted to Slack")
        else:
            print(f"[WARN] Slack returned {resp.status_code}: {resp.text}")
    except Exception as e:
        print(f"[ERROR] Failed to post to Slack: {e}")


def main():
    parser = argparse.ArgumentParser(description="Grafana Alert Router")
    parser.add_argument("--webhook", help="Path to Grafana webhook JSON file")
    parser.add_argument("--slack", action="store_true",
                        help="Post to Slack (requires SLACK_WEBHOOK_URL)")
    parser.add_argument("--output", help="Save routing result (.md or .html)")
    args = parser.parse_args()

    print("[*] Grafana Alert Router\n")

    # Read webhook data from file or stdin
    if args.webhook:
        webhook_file = Path(args.webhook)
        if not webhook_file.exists():
            print(f"[ERROR] Webhook file not found: {args.webhook}")
            sys.exit(1)
        webhook_data = json.loads(webhook_file.read_text())
        print(f"[+] Loaded webhook from {args.webhook}")
    elif not sys.stdin.isatty():
        print("[+] Reading webhook from stdin...")
        webhook_data = json.loads(sys.stdin.read())
    else:
        # Demo data for testing
        print("[*] No input provided, using demo alert data")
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

    print("[1/2] Parsing alert payload...")
    alert_text = parse_grafana_webhook(webhook_data)
    alert_title = webhook_data.get("title", webhook_data.get("ruleName", "Alert"))

    print("[2/2] Classifying alert with AI...")
    raw_routing = ask_groq(SYSTEM_PROMPT, alert_text, max_tokens=512)

    # Parse AI JSON response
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

    print("\n" + "=" * 60)
    print(json.dumps(result, indent=2))

    if args.slack:
        slack_url = os.getenv("SLACK_WEBHOOK_URL")
        if not slack_url:
            print("\n[ERROR] SLACK_WEBHOOK_URL not set in environment.")
        else:
            route_to_slack(routing, slack_url, alert_title)

    if args.output:
        content = json.dumps(result, indent=2)
        if args.output.endswith(".html"):
            Path(args.output).write_text(f"<html><body><pre>{content}</pre></body></html>")
        else:
            Path(args.output).write_text(content)
        print(f"\n[+] Result saved to {args.output}")


if __name__ == "__main__":
    main()
