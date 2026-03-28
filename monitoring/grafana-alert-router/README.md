# M3 — Grafana Alert Router

Accepts Grafana webhook JSON, classifies alert severity (P1–P4) and owning team (infra/app/data/security), explains the alert in plain English, and routes to Slack if configured.

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│              Grafana Alert Router                        │
│                                                          │
│  Grafana webhook ──► cat alert.json | python main.py     │
│        OR                                                │
│  python main.py --webhook alert.json                     │
│       │                                                  │
│       ▼                                                  │
│  Parse: alert name, labels, annotations, state, values   │
│       │                                                  │
│       ▼                                                  │
│  Groq LLaMA 3.3-70b ──► JSON output:                    │
│    severity: P1|P2|P3|P4                                 │
│    team: infra|app|data|security|on-call                 │
│    explanation: plain English                            │
│    first_action: specific next step                      │
│       │                                                  │
│       ▼               (optional --slack)                 │
│  Slack Webhook ──► formatted alert message               │
└──────────────────────────────────────────────────────────┘
```

## Example Output

```json
{
  "timestamp": "2025-01-15T14:32:00Z",
  "alert_title": "High Error Rate - payment-service",
  "severity": "P1",
  "team": "app",
  "explanation": "The payment service error rate jumped to 8.3%, meaning roughly 1 in 12 payment requests are failing. This is actively impacting customers.",
  "first_action": "Check recent deployments: kubectl rollout history deployment/payment-service -n production",
  "escalate": true
}
```

## Setup

```bash
cp config.example.env .env
pip install -r ../../shared/requirements.txt
```

## Usage

```bash
# From stdin (pipe from Grafana or test)
cat alert.json | python main.py

# From file
python main.py --webhook alert.json

# Route to Slack
python main.py --webhook alert.json --slack

# Save result
python main.py --webhook alert.json --output routing-result.json
```

## Required Environment Variables

| Variable | Description |
|---|---|
| `GROQ_API_KEY` | Groq API key |
| `SLACK_WEBHOOK_URL` | Slack incoming webhook URL (optional) |

## Grafana Webhook Configuration

In Grafana: Alerting → Contact points → Add contact point → Type: Webhook
Set URL to wherever you're running this tool (or use stdin piping in scripts).
