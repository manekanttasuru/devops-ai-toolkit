# S3 — Deployment Risk Scorer

Scores deployment risk LOW/MEDIUM/HIGH/CRITICAL based on service, change type, environment, and last incident. Shows a color-coded risk banner with visual bar, blocks CRITICAL/HIGH production deployments without `--confirm-high-risk`.

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│           Deployment Risk Scorer                         │
│                                                          │
│  --service + --change-type + --env                       │
│    OR interactive mode if no flags                       │
│       │                                                  │
│       ▼                                                  │
│  get_extra_risk_factors() ──► auto-detect risk factors   │
│    production env, db-migration, infra-change, etc.      │
│       │                                                  │
│       ▼                                                  │
│  Groq LLaMA 3.3-70b ──► 6-section risk report:          │
│    - Risk Score (LOW/MEDIUM/HIGH/CRITICAL)               │
│    - Pre-Deployment Checklist                            │
│    - Failure Modes (3-5)                                 │
│    - Go / No-Go Criteria                                 │
│    - Rollback Trigger Conditions                         │
│    - Rollback Procedure                                  │
│       │                                                  │
│       ▼                                                  │
│  parse_risk_level() ──► color-coded banner + visual bar  │
│  --confirm-high-risk ──► gate for CRITICAL/HIGH in prod  │
└──────────────────────────────────────────────────────────┘
```

## Setup

```bash
cp config.example.env .env
pip install -r ../../shared/requirements.txt
```

## Usage

```bash
# Score a code deploy
python main.py --service payment-service \
  --change-type code-deploy \
  --env production \
  --description "Add retry logic to Stripe API calls"

# DB migration (high risk)
python main.py --service user-service \
  --change-type db-migration \
  --env production \
  --last-incident "OOM during migration 2024-11-01" \
  --confirm-high-risk

# Interactive mode
python main.py

# Save report
python main.py --service api --change-type infra-change --output risk-report.md
```

## Flags

| Flag | Description |
|---|---|
| `--service` | Service being deployed |
| `--change-type` | `code-deploy`, `db-migration`, `config-change`, `infra-change`, `dependency-update`, `rollback` |
| `--env` | Target environment (default: `production`) |
| `--last-incident` | Last incident on this service |
| `--description` | Brief description of this deployment |
| `--confirm-high-risk` | Required for CRITICAL/HIGH in production |
| `--output` | Save report as `.md` or `.html` |

## Risk Levels

| Level | Visual | Action |
|---|---|---|
| LOW | `██░░░░░░░░` GREEN | Proceed with normal checks |
| MEDIUM | `█████░░░░░` YELLOW | Extra review recommended |
| HIGH | `███████░░░` RED | Team review required |
| CRITICAL | `██████████` RED | Blocked without `--confirm-high-risk` |

## What's New

- **Color-coded risk banner**: visual bar shows risk level at a glance
- **`--confirm-high-risk` flag**: blocks CRITICAL/HIGH production deployments by default
- **`parse_risk_level()`**: extracts risk from AI report for banner display
- **Automatic risk factors**: production env, db-migration, infra-change detected
- **`logging` module** replacing bare print statements
- **Execution time** shown at end
