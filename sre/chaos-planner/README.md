# S4 — Chaos Engineering Planner

Generates a complete chaos experiment plan with hypotheses, steady-state definitions, ordered experiments (lowest blast radius first), outcomes tracking table, and rollback procedures. Uses exact tooling commands (toxiproxy, chaos-mesh, AWS FIS).

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│              Chaos Engineering Planner                   │
│                                                          │
│  --service, --dependencies, --env, --focus               │
│        OR interactive prompts                            │
│       │                                                  │
│       ▼                                                  │
│  Production guard:                                       │
│    --env production requires --confirm-production        │
│       │                                                  │
│       ▼                                                  │
│  Groq LLaMA 3.3-70b (chaos engineering specialist):     │
│    1. Hypothesis statement                               │
│    2. Steady state definition + metrics                  │
│    3. Experiment steps (ordered: low → high blast)       │
│    4. Outcomes tracking table                            │
│    5. Blast radius assessment                            │
│    6. Rollback procedure per experiment                  │
│    7. Safety constraints and abort criteria              │
└──────────────────────────────────────────────────────────┘
```

## Example Output

```
# Chaos Experiment Plan: payment-service

## 1. Hypothesis Statement
We believe payment-service can tolerate the loss of its Redis cache
because it has a fallback to direct database queries, and we expect
error_rate to remain below 1% and p99 latency below 500ms.

## 3. Experiment Steps

Experiment 1: Redis Latency Injection (LOW blast radius)
Objective: Verify payment-service degrades gracefully with slow cache
Command:
  toxiproxy-cli toxic add redis --type latency --attribute latency=200
Duration: 5 minutes
Abort if: error_rate > 1% or p99 > 2s

Experiment 2: Redis Connection Failure
Command:
  toxiproxy-cli toxic add redis --type timeout --attribute timeout=0
```

## Setup

```bash
cp config.example.env .env
pip install -r ../../shared/requirements.txt
```

## Usage

```bash
# Staging experiment
python main.py --service payment-service \
               --dependencies postgres,redis,stripe-api \
               --env staging

# Focus on network failures
python main.py --service api-gateway --dependencies auth-service,user-db \
               --focus network

# Production (requires explicit confirmation)
python main.py --service payment-service --dependencies postgres \
               --env production --confirm-production

# Save plan
python main.py --service my-svc --dependencies db,cache --output chaos-plan.md
```

## Prerequisites

- toxiproxy for network fault injection
- chaos-mesh for Kubernetes-level failures
- AWS FIS for cloud resource failures
- All experiments should be run in staging before production
