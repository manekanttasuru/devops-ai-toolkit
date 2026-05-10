# Example Output — Chaos Engineering Planner

```
[*] Chaos Engineering Planner

12:30:00 [INFO] Generating 3-experiment chaos plan for payment-service (staging)...

PRE-EXPERIMENT SAFETY CHECKLIST:
  [ ] 1. Incident response team is on standby
  [ ] 2. Rollback procedure reviewed and tested
  [ ] 3. Monitoring dashboards open and baselines recorded
  [ ] 4. Feature flags set to limit blast radius
  [ ] 5. Customer communication plan ready if needed
  [ ] 6. Experiment approved by service owner

============================================================

# Chaos Experiment Plan: payment-service
Environment: staging
Dependencies: postgres,redis,stripe-api
Experiments: 3
Focus: network
Generated: 2025-01-15 12:30 UTC

> **SAFETY NOTE**: Always run chaos experiments in staging first.
> Have rollback procedures ready before starting any experiment.
> Monitor steady-state metrics throughout.

---

## 1. Hypothesis Statement
"We believe payment-service can tolerate 500ms of additional network latency to postgres
because we have connection timeouts set to 2s and retry logic in place,
and we expect p99 latency to remain below 1000ms."

## 2. Steady State Definition

Record these metrics before starting (5-minute baseline):

| Metric | Acceptable Range | PromQL |
|---|---|---|
| payment-service error rate | < 0.5% | `rate(http_requests_total{status=~"5.."}[5m])` |
| P99 latency | < 300ms | `histogram_quantile(0.99, rate(http_duration_seconds_bucket[5m]))` |
| DB connection pool utilization | < 80% | `db_pool_active / db_pool_size` |
| Redis hit rate | > 80% | `redis_hit_rate` |

## 3. Experiment Steps

### Experiment 1 — Redis Latency Injection
**Blast Radius: LOW**
- Objective: Verify payment-service degrades gracefully when Redis is slow
- Tool: toxiproxy
- Command:
  ```bash
  toxiproxy-cli toxic add payment-redis --type latency --attribute latency=200
  ```
- Duration: 5 minutes
- Magnitude: 200ms additional latency
- Expected: Cache misses increase, p99 latency rises ~200ms, error rate stays <0.5%
- Abort condition: Error rate >1% or p99 >800ms

### Experiment 2 — Postgres Network Latency
**Blast Radius: MEDIUM**
- Objective: Verify payment-service handles slow DB queries
- Tool: toxiproxy
- Command:
  ```bash
  toxiproxy-cli toxic add payment-postgres --type latency --attribute latency=500
  ```
- Duration: 5 minutes
- Magnitude: 500ms additional latency to postgres
- Expected: P99 latency increases, DB pool may fill temporarily; errors < 1%
- Abort condition: Error rate >2% or any transaction failures

### Experiment 3 — Stripe API Timeout Simulation
**Blast Radius: MEDIUM**
- Objective: Verify timeout handling and circuit breaker for Stripe API
- Tool: toxiproxy
- Command:
  ```bash
  toxiproxy-cli toxic add stripe-proxy --type timeout --attribute timeout=3000
  ```
- Duration: 3 minutes
- Magnitude: 3s timeout on all Stripe API calls
- Expected: Circuit breaker opens within 30s, requests fail fast with 503 (not timeout),
  error rate <5% during circuit open
- Abort condition: Requests hanging >10s (circuit breaker not working)

## 4. Outcomes Tracking Table

| Experiment | Hypothesis | Expected | Actual | Pass/Fail |
|---|---|---|---|---|
| Redis Latency | Cache degrades gracefully | p99 <500ms, errors <0.5% | | |
| Postgres Latency | Timeout + retry handles 500ms | p99 <1000ms, errors <1% | | |
| Stripe Timeout | Circuit breaker opens within 30s | Fast fail, errors <5% | | |

## 5. Blast Radius Assessment

**Maximum impact if all experiments fail simultaneously:**
- payment-service fully degraded: 100% of payment requests fail
- Revenue impact: ~$X per minute (assess with finance team)
- Downstream: order-service and subscription-service also affected

**Services at risk:** order-service (depends on payments), subscription-service

## 6. Rollback Procedure

```bash
# Remove all toxiproxy toxics immediately
toxiproxy-cli toxic remove payment-redis
toxiproxy-cli toxic remove payment-postgres
toxiproxy-cli toxic remove stripe-proxy

# Verify recovery
watch -n 5 'kubectl top pods -n staging -l app=payment-service'
```

## 7. Safety Constraints

- NEVER run experiments during peak traffic (09:00–17:00 UTC)
- NEVER run Experiment 2 and 3 simultaneously
- Stop ALL experiments immediately if error rate exceeds 5%
- Do not escalate blast radius without completing prior experiments first

    Execution time: 6.2s
```

## Production (Blocked without `--confirm-production`)

```
$ python main.py --service payment-service \
    --dependencies "postgres,redis" --env production

!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!
  PRODUCTION CHAOS EXPERIMENTS — PROCEED WITH EXTREME CAUTION
!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!

*** WARNING: PRODUCTION CHAOS EXPERIMENTS ***
You must pass --confirm-production to run in production.
Run in staging first. Production chaos requires:
- Full incident response team on standby
- Business stakeholder approval
- Feature flags to limit blast radius
```

## With `--experiments 5 --focus compute`

```
$ python main.py --service api --dependencies "postgres" \
    --experiments 5 --focus compute

12:31:00 [INFO] Generating 5-experiment chaos plan for api (staging)...
```
