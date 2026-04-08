# S4 — Chaos Engineering Planner

Generates a complete chaos experiment plan with hypotheses, steady-state definitions, ordered experiments (lowest blast radius first), blast radius scoring, outcomes tracking table, and rollback procedures. Prints a safety checklist before generating. Uses exact tooling commands (toxiproxy, chaos-mesh, AWS FIS).

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│           Chaos Engineering Planner                      │
│                                                          │
│  --service + --dependencies + --env                      │
│    OR interactive mode if no flags                       │
│       │                                                  │
│       ▼                                                  │
│  --env production + no --confirm-production ──► exit     │
│  print_safety_checklist() ──► 6-item pre-experiment list │
│       │                                                  │
│       ▼                                                  │
│  Groq LLaMA 3.3-70b ──► N-experiment chaos plan:        │
│    1. Hypothesis Statement                               │
│    2. Steady State Definition                            │
│    3. N Experiment Steps (low → high blast radius)       │
│    4. Outcomes Tracking Table                            │
│    5. Blast Radius Assessment                            │
│    6. Rollback Procedure                                 │
│    7. Safety Constraints                                 │
└──────────────────────────────────────────────────────────┘
```

## Setup

```bash
cp config.example.env .env
pip install -r ../../shared/requirements.txt
```

## Usage

```bash
# 3-experiment staging plan (default)
python main.py --service payment-service \
  --dependencies "postgres,redis,stripe-api"

# Network-focused experiments
python main.py --service api-gateway \
  --dependencies "auth-service,user-service" \
  --focus network \
  --experiments 5

# Production (requires flag)
python main.py --service worker \
  --dependencies "sqs,dynamodb" \
  --env production \
  --confirm-production

# Interactive mode
python main.py

# Save plan
python main.py --service api --dependencies "db" --output chaos-plan.md
```

## Flags

| Flag | Description |
|---|---|
| `--service` | Service to test |
| `--dependencies` | Comma-separated dependency list |
| `--env` | Target environment (default: `staging`) |
| `--focus` | `network`, `compute`, or `data` |
| `--experiments` | Number of experiments to generate (default: `3`) |
| `--confirm-production` | Required to run with `--env production` |
| `--output` | Save plan as `.md` or `.html` |

## Safety Checklist (shown before every plan)

1. Incident response team is on standby
2. Rollback procedure reviewed and tested
3. Monitoring dashboards open and baselines recorded
4. Feature flags set to limit blast radius
5. Customer communication plan ready if needed
6. Experiment approved by service owner

## Blast Radius Levels (per experiment)

| Level | Color | Meaning |
|---|---|---|
| LOW | GREEN | Single service, recoverable |
| MEDIUM | CYAN | Multiple services, limited customer impact |
| HIGH | YELLOW | Significant customer impact possible |
| CRITICAL | RED | Potential full outage — production only with approval |

## What's New

- **`--experiments N` flag**: specify number of experiments (default: 3)
- **Safety checklist**: printed before every plan generation
- **Production gate**: `--confirm-production` required for production env
- **Blast radius per experiment**: each step includes LOW/MEDIUM/HIGH/CRITICAL rating
- **`logging` module** replacing bare print statements
- **Execution time** shown at end
