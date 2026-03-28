# S3 — Deployment Risk Scorer

Scores deployment risk LOW/MEDIUM/HIGH/CRITICAL based on service, change type, environment, and last incident. Generates a tailored pre-deployment checklist, specific failure modes, and rollback trigger conditions.

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│           Deployment Risk Scorer                         │
│                                                          │
│  --service, --change-type, --env, --last-incident        │
│        OR interactive prompts                            │
│       │                                                  │
│       ▼                                                  │
│  Automatic risk factor injection:                        │
│    - production env → elevated baseline risk             │
│    - db-migration → irreversibility warning              │
│    - dependency-update → breaking change risk            │
│       │                                                  │
│       ▼                                                  │
│  Groq LLaMA 3.3-70b (senior SRE persona):               │
│    - Risk Score (LOW/MEDIUM/HIGH/CRITICAL)               │
│    - Pre-Deployment Checklist                            │
│    - Failure Modes                                       │
│    - Go / No-Go Criteria                                 │
│    - Rollback Trigger Conditions                         │
│    - Rollback Procedure                                  │
└──────────────────────────────────────────────────────────┘
```

## Example Output

```
# Deployment Risk Report: payment-service
Change Type: db-migration
Environment: production

## Risk Score
CRITICAL

Justification:
1. Database migrations are often irreversible — schema changes cannot be easily undone
2. Production environment means any failure directly impacts customers
3. Last incident 3 days ago on this service — system may still be fragile

## Go / No-Go Criteria
GO if:
  ✓ Migration tested on staging with production data snapshot
  ✓ Rollback migration script tested and verified
  ✓ DBA has reviewed the migration plan

NO-GO if:
  ✗ Staging migration took >30 seconds (risk of lock timeout)
  ✗ Less than 2 engineers on standby
  ✗ Any active incidents in the past 24 hours
```

## Setup

```bash
cp config.example.env .env
pip install -r ../../shared/requirements.txt
```

## Usage

```bash
# With flags
python main.py --service payment-service --change-type db-migration --env production

# Interactive
python main.py

# Save report
python main.py --service api --change-type code-deploy --env production --output risk.md
```

## Change Types

| Type | Description |
|---|---|
| `code-deploy` | Application code deployment |
| `db-migration` | Database schema or data migration |
| `config-change` | Environment/configuration update |
| `infra-change` | Infrastructure modification (Terraform) |
| `dependency-update` | Library or dependency version update |
| `rollback` | Rolling back a previous deployment |
