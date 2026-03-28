# S1 — Incident Runbook Generator

Generates a complete, actionable incident runbook for any service and symptom set. Covers first 5 minutes, root cause investigation with exact commands, escalation criteria, rollback procedure, and post-incident checklist.

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│           Incident Runbook Generator                     │
│                                                          │
│  --service name --symptoms "what you're seeing"          │
│        OR                                                │
│  Interactive prompts                                     │
│       │                                                  │
│       ▼                                                  │
│  Groq LLaMA 3.3-70b (senior SRE persona):               │
│    1. Incident Summary                                   │
│    2. Immediate Actions (first 5 min)                    │
│    3. Root Cause Investigation Steps                     │
│    4. Escalation Criteria and contacts                   │
│    5. Rollback Procedure                                 │
│    6. Post-Incident Checklist                            │
│       │                                                  │
│       ▼                                                  │
│  Structured markdown runbook                             │
└──────────────────────────────────────────────────────────┘
```

## Example Output

```
# Incident Runbook: payment-service
Environment: production
Symptoms: HTTP 503 errors, 80% of checkout requests failing

## 2. Immediate Actions (First 5 Minutes)
1. Acknowledge the page in PagerDuty
2. Check pod health:
   kubectl get pods -n production -l app=payment-service
3. Check recent deployments:
   kubectl rollout history deployment/payment-service -n production
4. Tail live logs:
   kubectl logs -n production -l app=payment-service --tail=100 -f
5. Check downstream dependency health:
   kubectl get pods -n production -l app=stripe-webhook-processor
```

## Setup

```bash
cp config.example.env .env
pip install -r ../../shared/requirements.txt
```

## Usage

```bash
# With flags
python main.py --service payment-service --symptoms "HTTP 503 errors on checkout"

# With environment
python main.py --service api-gateway --symptoms "elevated latency p99 > 5s" --env staging

# Interactive mode
python main.py

# Save runbook
python main.py --service my-svc --symptoms "crashing" --output runbook.md
```

## Required Environment Variables

| Variable | Description |
|---|---|
| `GROQ_API_KEY` | Groq API key |
