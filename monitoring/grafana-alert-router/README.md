# M3 — Grafana Alert Router

Accepts Grafana webhook JSON, classifies alert severity (P1–P4) and owning team, explains in plain English, and routes to Slack. Supports `--dry-run`, color-coded terminal output, escalation timeout warnings, and alert history logging.

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│           Alert Router                                   │
│                                                          │
│  --webhook file  OR  stdin  OR  demo data                │
│       │                                                  │
│       ▼                                                  │
│  parse_grafana_webhook() ──► labels, values, status      │
│       │                                                  │
│       ▼                                                  │
│  Groq LLaMA 3.3-70b ──► severity, team, action, escalate│
│       │                                                  │
│       ▼                                                  │
│  print_routing_result() ──► color by P1/P2/P3/P4        │
│  escalation timeout warning if escalate=true             │
│       │                                                  │
│       ▼                                                  │
│  append_alert_history() ──► alerts.log (JSONL)           │
│  --slack ──► post to SLACK_WEBHOOK_URL                   │
│  --dry-run ──► classify only, no Slack post              │
└──────────────────────────────────────────────────────────┘
```

## Setup

```bash
cp config.example.env .env
pip install -r ../../shared/requirements.txt
```

## Usage

```bash
# From webhook file
python main.py --webhook alert.json

# From Grafana webhook (stdin)
curl -X POST http://localhost:8080/webhook | python main.py

# Classify and post to Slack
python main.py --webhook alert.json --slack

# Dry-run: classify but don't send Slack
python main.py --webhook alert.json --dry-run --slack

# Save result
python main.py --webhook alert.json --output routing-result.md

# Skip alert history logging
python main.py --webhook alert.json --no-history
```

## Flags

| Flag | Description |
|---|---|
| `--webhook` | Path to Grafana webhook JSON file |
| `--slack` | Post to Slack (requires `SLACK_WEBHOOK_URL`) |
| `--dry-run` | Classify but do not send Slack notification |
| `--no-history` | Skip appending to `alerts.log` |
| `--output` | Save routing result as `.md` or `.html` |

## Severity Levels

| Severity | Meaning | Color | Escalate within |
|---|---|---|---|
| P1 | Service down / data loss / breach | RED | 5 min |
| P2 | Degraded performance / high error rate | YELLOW | 15 min |
| P3 | Warning trend / approaching threshold | CYAN | 60 min |
| P4 | Informational / minor anomaly | GREEN | — |

## Alert History

Every routing result is appended to `alerts.log` as a JSONL line for audit trail. Use `--no-history` to disable.

## What's New

- **`--dry-run` flag**: classify alert without sending to Slack
- **Color-coded terminal output**: RED=P1, YELLOW=P2, CYAN=P3, GREEN=P4
- **Escalation timeout warning**: shows "escalate within X min" for P1/P2
- **`alerts.log` history**: JSONL append per alert for audit trail
- **`--no-history` flag**: skip log file write
- **Execution time** shown at end
