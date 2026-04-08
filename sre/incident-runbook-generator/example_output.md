# Example Output — Incident Runbook Generator

```
[*] Incident Runbook Generator

============================================================
  [SEV1] CRITICAL — Customer impact, all hands
============================================================

11:45:00 [INFO] Generating runbook for payment-service in production (SEV1)...

# Incident Runbook: payment-service
Severity: SEV1 — CRITICAL — Customer impact, all hands
Environment: production
Symptoms: 500s from all endpoints, p99 latency >10s, error rate 45%
Generated: 2025-01-15 11:45 UTC

---

## 1. Incident Summary
payment-service is experiencing a full outage. All endpoints returning HTTP 500.
P99 latency has spiked to >10s and error rate is at 45%. Customer-facing payments
are failing. SEV1 declared at 11:45 UTC.

## 2. Immediate Actions (First 5 Minutes)

1. Page the on-call lead and notify #incidents Slack channel immediately
   ```
   /pagerduty trigger payment-service "SEV1: Full outage, 45% error rate"
   ```

2. Check pod health:
   ```
   kubectl get pods -n production -l app=payment-service
   kubectl describe pod -n production -l app=payment-service | grep -A5 Events
   ```

3. Tail logs for errors:
   ```
   kubectl logs -n production -l app=payment-service --tail=100 | grep -i error
   ```

4. Check recent deployments:
   ```
   kubectl rollout history deployment/payment-service -n production
   ```

5. Open Grafana dashboard: payment-service → check error rate, latency, saturation

## 3. Root Cause Investigation

### Hypothesis 1: Bad deployment (most likely)
```bash
# Check when error rate spiked vs last deploy
kubectl rollout history deployment/payment-service -n production
# If recent deploy, rollback immediately:
kubectl rollout undo deployment/payment-service -n production
```

### Hypothesis 2: Database connection exhaustion
```sql
SELECT count(*), state FROM pg_stat_activity GROUP BY state;
SELECT * FROM pg_stat_activity WHERE state = 'active' ORDER BY duration DESC LIMIT 20;
```

### Hypothesis 3: Downstream dependency failure (Stripe API)
```bash
curl -s https://status.stripe.com/api/v2/status.json | jq '.status.description'
```

## 4. Escalation Criteria

Escalate to VP Engineering if:
- Error rate remains >10% after rollback attempt
- Estimated impact >$10k/minute in failed transactions
- Root cause unknown after 30 minutes of investigation

Escalation: page @vp-eng via PagerDuty, Slack #exec-alerts

## 5. Rollback Procedure

```bash
# Rollback to previous version
kubectl rollout undo deployment/payment-service -n production

# Monitor rollout
kubectl rollout status deployment/payment-service -n production

# Verify health
kubectl get pods -n production -l app=payment-service
curl -s https://api.company.com/payments/health
```

## 6. Post-Incident Checklist

- [ ] Write incident report within 24h
- [ ] Identify root cause and document in JIRA
- [ ] Create action items to prevent recurrence
- [ ] Update runbook with lessons learned
- [ ] Send customer communication if impact > 5 minutes
- [ ] Schedule blameless post-mortem within 5 business days

    Execution time: 4.8s
```

## SEV2 Example

```
$ python main.py --service auth-service \
    --symptoms "Elevated error rate 3%, some users unable to login" \
    --severity SEV2

============================================================
  [SEV2] HIGH — Significant degradation, team response
============================================================
```

## Interactive Mode

```
$ python main.py

[*] Incident Runbook Generator

[*] No flags provided — running in interactive mode

Service name: api-gateway
Symptoms (what are you seeing?): High memory usage, OOM restarts
Environment [production]: production
Severity [SEV1/SEV2/SEV3, default SEV2]: SEV3
```
