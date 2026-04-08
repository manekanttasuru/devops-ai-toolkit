# Example Output — Deployment Risk Scorer

```
[*] Deployment Risk Scorer

============================================================
  WARNING: PRODUCTION DEPLOYMENT
  Read the full risk report before proceeding.
============================================================

12:10:00 [INFO] Scoring risk for user-service (db-migration) → production...

============================================================
  RISK: HIGH  ███████░░░
  Service: user-service  |  Change: db-migration  |  Env: production
============================================================

  WARNING: HIGH-RISK PRODUCTION DEPLOYMENT
  Consider: feature flags, canary release, off-peak timing

============================================================

# Deployment Risk Report: user-service
Risk Level: HIGH
Change Type: db-migration
Environment: production
Generated: 2025-01-15 12:10 UTC

---

## Risk Score
**HIGH**

Justification:
1. Database migrations are often irreversible — schema changes cannot easily be rolled back
2. Schema locks during migration will cause write disruption for 2-3 minutes
3. Last incident (OOM during migration 2024-11-01) indicates this service's migrations
   have historically been more complex than estimated

## Pre-Deployment Checklist

- [ ] Take full RDS snapshot before migration: `aws rds create-db-snapshot --db-instance-identifier prod-user-db --db-snapshot-identifier pre-migration-$(date +%Y%m%d)`
- [ ] Verify migration is idempotent (can be run twice safely)
- [ ] Test migration on staging RDS instance with prod-size data volume
- [ ] Calculate migration duration: run against copy of prod data and measure
- [ ] Schedule migration in low-traffic window (02:00–04:00 UTC)
- [ ] Confirm application supports running against old schema (zero-downtime deploy)
- [ ] Have DBA on standby during migration

## Failure Modes

| Mode | Probability | Impact |
|---|---|---|
| Schema lock exceeds 5 min, causing timeout cascade | HIGH | All writes to user-service fail |
| Migration OOM (same as 2024-11-01 incident) | MEDIUM | Partial migration, data inconsistency |
| Rollback required but column drop already committed | LOW | Requires manual data recovery |

## Go / No-Go Criteria

**Proceed if:**
- [ ] Staging migration completed in <3 minutes
- [ ] RDS snapshot confirmed
- [ ] Traffic is <20% of peak
- [ ] DBA is available on call

**Abort if:**
- [ ] Migration runtime exceeds 5 minutes on staging
- [ ] Any active incidents open on user-service
- [ ] RDS CPU >60% before starting

## Rollback Trigger Conditions

- user-service error rate >2% for 3 consecutive minutes post-migration
- P99 latency >500ms for >2 minutes
- Any writes timing out (connection pool exhaustion)

## Rollback Procedure

```bash
# Restore from pre-migration snapshot
aws rds restore-db-instance-from-db-snapshot \
  --db-instance-identifier prod-user-db \
  --db-snapshot-identifier pre-migration-20250115

# Point user-service to restored instance
kubectl set env deployment/user-service -n production \
  DB_HOST=<restored-endpoint>

# Verify
kubectl rollout status deployment/user-service -n production
```

    Execution time: 5.3s
```

## LOW Risk Example

```
$ python main.py --service worker --change-type config-change \
    --env staging --description "Increase worker concurrency from 4 to 6"

============================================================
  RISK: LOW  ██░░░░░░░░
  Service: worker  |  Change: config-change  |  Env: staging
============================================================
```

## Blocked by `--confirm-high-risk`

```
$ python main.py --service user-service --change-type db-migration --env production

[BLOCKED] Risk level is HIGH in production.
  Add --confirm-high-risk to override after reading the report below.
```
