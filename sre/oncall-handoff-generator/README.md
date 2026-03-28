# S2 — On-Call Handoff Generator

Generates a professional on-call handoff document. Optionally auto-fetches CloudWatch alarms in ALARM state. Interactive prompts collect active incidents, recent deployments, and known issues.

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│           On-Call Handoff Generator                      │
│                                                          │
│  (optional) boto3 CloudWatch ──► alarms in ALARM state   │
│       │                                                  │
│       ▼                                                  │
│  Interactive prompts:                                    │
│    - Recent deployments (24h)                            │
│    - Open incidents                                      │
│    - Known issues                                        │
│    - Additional context                                  │
│       │                                                  │
│       ▼                                                  │
│  Groq LLaMA 3.3-70b (senior SRE persona):               │
│    - Current System State                                │
│    - Active Concerns (ranked by urgency)                 │
│    - Recent Changes                                      │
│    - Known Issues                                        │
│    - Things To Watch                                     │
│    - Recommended First Actions                           │
└──────────────────────────────────────────────────────────┘
```

## Example Output

```
# On-Call Handoff Brief
Generated: 2025-01-15 18:00 UTC

## Current System State
All critical services are operational. The payment-service is experiencing
elevated p99 latency (1.8s vs 0.4s baseline) since 16:30 UTC.

## Active Concerns
1. [HIGH] payment-service latency degradation
   What: P99 latency 4.5x above baseline since v2.3.1 deploy at 16:15 UTC
   Being done: Team investigating, potential rollback in 30 minutes if no improvement

## Recommended First Actions
1. Monitor payment-service p99: watch kubectl top pods -n production
2. Be ready to roll back: kubectl rollout undo deployment/payment-service -n production
```

## Setup

```bash
cp config.example.env .env
pip install -r ../../shared/requirements.txt
```

## Usage

```bash
# Interactive mode
python main.py

# With auto-fetched CloudWatch alarms
python main.py --cloudwatch

# Non-interactive with flags
python main.py --deployments "payment-service v2.3.1 at 16:15 UTC" \
               --incidents "payment latency elevated" \
               --known-issues "redis cluster rebalancing"

# Save handoff
python main.py --cloudwatch --output handoff.md
```
