# Example Output — Grafana Alert Router

```
[*] Grafana Alert Router

11:20:00 [INFO] Loaded webhook from alert.json
11:20:00 [INFO] Parsing alert payload...
11:20:00 [INFO] Classifying alert with AI...

============================================================
  [P1] High Error Rate - payment-service
  Team:     app
  Escalate: Yes  (within 5 min)
  Summary:  payment-service error rate hit 8.3% — 5x above baseline.
            P99 latency also elevated at 2.1s indicating upstream dependency issue.
  Action:   Check recent deployments and payment-service dependency health (Stripe API, DB).
  Time:     2025-01-15T11:20:02Z
============================================================

11:20:02 [INFO] Appended to alerts.log
    Execution time: 2.1s
```

## With `--dry-run --slack`

```
$ python main.py --webhook alert.json --slack --dry-run

11:21:00 [INFO] Classifying alert with AI...
  [P2] High Memory Usage - worker-service
  Team:     infra
  Escalate: No
  ...

11:21:02 [INFO] [DRY RUN] Would post to Slack: High Memory Usage - worker-service [P2] → team:infra
    Execution time: 1.8s
```

## alerts.log Entry

```json
{"timestamp": "2025-01-15T11:20:02Z", "alert_title": "High Error Rate - payment-service", "severity": "P1", "team": "app", "explanation": "payment-service error rate hit 8.3%...", "first_action": "Check recent deployments...", "escalate": true}
```

## P1 Slack Message Format

```
🚨 [P1] High Error Rate - payment-service

Team:        app
Severity:    P1
Escalate:    Yes
First Action: Check recent deployments and payment-service dependency health

Summary: payment-service error rate hit 8.3% — 5x above baseline.

⏰ Escalate if not resolved in 5 minutes
```

## P3 Example (lower severity)

```
$ python main.py --webhook p3_alert.json

11:22:00 [INFO] Classifying alert with AI...

============================================================
  [P3] Memory approaching threshold - api-gateway
  Team:     infra
  Escalate: No
  Summary:  api-gateway memory at 78% — approaching 80% alert threshold.
            No immediate action needed but trend is rising.
  Action:   Review memory growth over last 24h and check for memory leaks.
  Time:     2025-01-15T11:22:01Z
============================================================
```
