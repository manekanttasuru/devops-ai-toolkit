# Example Output — On-Call Handoff Generator

```
[*] On-Call Handoff Generator

11:55:00 [INFO] Fetching active CloudWatch alarms from us-east-1...
  [ALARM] PaymentServiceErrorRate: Threshold Crossed: 1 out of the last 1 datapoints [4.2] was
  [ALARM] RDS-FreeStorageSpace: Threshold Crossed: 1 out of the last 1 datapoints [2.1 GB]
11:55:01 [INFO] Found 2 alarm(s) in ALARM state

11:55:01 [INFO] Generating handoff document...

============================================================

# On-Call Handoff Brief
Generated: 2025-01-15 11:55 UTC
To: Alice Chen (EU on-call)
Shift start: 18:00 UTC

---

## Current System State
System is mostly stable with two active alarms requiring attention.
payment-service has elevated error rate (4.2%) due to suspected upstream
Stripe API slowdown. RDS free storage is critically low at 2.1 GB and
requires immediate action within the next 2-4 hours.

## Active Concerns

1. **[URGENT] RDS Free Storage — 2.1 GB remaining**
   - Why it matters: At current write rate (~500 MB/day), storage runs out in ~4 hours.
     When full, RDS goes read-only and payments fail.
   - What's being done: INCIDENT-1235 open, DBA paged.
   - Your action: Monitor `FreeStorageSpace` every 15 min. If <1 GB, trigger emergency
     storage expansion: `aws rds modify-db-instance --db-instance-identifier prod-postgres --allocated-storage 500`

2. **[WATCH] payment-service error rate — 4.2%**
   - Why it matters: SLO threshold is 5%. Trending up for last 45 min.
   - What's being done: No active incident yet. Root cause suspected to be Stripe API latency.
   - Your action: Check Stripe status page every 30 min. If rate exceeds 5%, page payment team.

## Recent Changes

- **16:30 UTC** — payment-service v2.3.1 deployed (added retry logic for Stripe calls).
  Possible connection between this and elevated error rate — rollback available.
- **14:00 UTC** — Redis upgraded from 6.2 to 7.0 in production. So far stable.
- **09:00 UTC** — Scheduled maintenance window completed. All systems came back clean.

## Known Issues

- Redis cache hit rate at 62% (normally 85%). Degraded since 14:00 UTC Redis upgrade.
  Workaround: Cache warming job runs at 19:00 UTC — should improve by 20:00.
- PagerDuty integration has a 5-minute delay for non-critical alerts. Known bug, P3 ticket.

## Things To Watch

- `FreeStorageSpace` CloudWatch metric (prod-postgres): Alert if <1 GB
- payment-service error rate: Alert if >5%
- Redis cache hit rate: Alert if <50%
- `kubectl get pods -n production -l app=payment-service` — watch for OOM restarts

## Recommended First Actions (First 30 Minutes)

1. Verify RDS storage situation: check current value, estimate time to exhaustion
2. Review payment-service v2.3.1 deployment metrics vs baseline
3. Check Stripe status page (https://status.stripe.com)
4. Introduce yourself in #incidents if RDS alarm escalates

============================================================

    Execution time: 5.1s
```

## With `--team` and `--shift-start`

```
$ python main.py --cloudwatch \
    --team "Alice Chen (EU on-call)" \
    --shift-start "18:00 UTC" \
    --deployments "payment-service v2.3.1 at 16:30 UTC"

# On-Call Handoff Brief
Generated: 2025-01-15 11:55 UTC
To: Alice Chen (EU on-call)
Shift start: 18:00 UTC
```

## Interactive Mode

```
$ python main.py --cloudwatch

[*] On-Call Handoff Generator — Interactive Mode
[*] Fill in what you know. Press Enter to skip.

Incoming team/engineer name: Bob (night shift)
Shift start time (e.g. 18:00 UTC) [now]: 22:00 UTC
Recent deployments in last 24h: auth-service v1.9 at 20:30 UTC
Open incidents or active pages: None
Known issues or degraded services: Slow S3 uploads in eu-west-1
Other context: DB maintenance window tomorrow at 03:00 UTC
```
