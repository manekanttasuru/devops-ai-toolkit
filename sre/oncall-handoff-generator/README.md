# S2 — On-Call Handoff Generator

Generates a professional on-call handoff document. Optionally auto-fetches CloudWatch alarms in ALARM state with color-coded output. Supports `--team` and `--shift-start` for structured handoffs.

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│           On-Call Handoff Generator                      │
│                                                          │
│  --cloudwatch ──► fetch ALARM-state alarms (color-coded) │
│  --team + --shift-start ──► structured handoff header    │
│    OR interactive prompts if no flags                    │
│       │                                                  │
│       ▼                                                  │
│  build_handoff_context() ──► alarms, deployments,        │
│    incidents, known issues, context                      │
│       │                                                  │
│       ▼                                                  │
│  Groq LLaMA 3.3-70b ──► 6-section handoff:              │
│    - Current System State                                │
│    - Active Concerns (ranked by urgency)                 │
│    - Recent Changes                                      │
│    - Known Issues                                        │
│    - Things To Watch                                     │
│    - Recommended First Actions (30 min)                  │
└──────────────────────────────────────────────────────────┘
```

## Setup

```bash
cp config.example.env .env
pip install -r ../../shared/requirements.txt
```

## Usage

```bash
# Full handoff with CloudWatch alarms + context
python main.py --cloudwatch \
  --team "Alice (EU oncall)" \
  --shift-start "18:00 UTC" \
  --deployments "payment-service v2.3.1 at 16:30 UTC" \
  --incidents "INCIDENT-1234 — elevated DB latency, PagerDuty open" \
  --known-issues "Redis cache hit rate at 60%, investigating"

# Interactive mode (no flags)
python main.py

# Auto-fetch alarms + save
python main.py --cloudwatch --output handoff.md
```

## Flags

| Flag | Description |
|---|---|
| `--cloudwatch` | Auto-fetch CloudWatch alarms in ALARM state |
| `--team` | Incoming engineer or team name |
| `--shift-start` | Shift start time (e.g. `18:00 UTC`) |
| `--deployments` | Recent deployments in last 24h |
| `--incidents` | Open incidents or active pages |
| `--known-issues` | Known degraded services |
| `--context` | Additional context |
| `--output` | Save handoff as `.md` or `.html` |

## CloudWatch Alarm Colors

| State | Color |
|---|---|
| ALARM | RED |
| INSUFFICIENT_DATA | YELLOW |
| OK | GREEN |

## What's New

- **`--team` flag**: record incoming engineer/team in handoff header
- **`--shift-start` flag**: record shift start time
- **Color-coded alarm states**: RED=ALARM, YELLOW=INSUFFICIENT_DATA, GREEN=OK
- **`logging` module** replacing bare print statements
- **Execution time** shown at end
