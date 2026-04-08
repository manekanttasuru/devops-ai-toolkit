# S1 — Incident Runbook Generator

Generates a complete, actionable incident runbook for any service and symptom set. Covers first 5 minutes, root cause investigation with exact commands, escalation criteria, rollback procedure, and post-incident checklist. Severity-aware (SEV1/SEV2/SEV3) with color-coded output.

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│           Incident Runbook Generator                     │
│                                                          │
│  --service + --symptoms + --severity                     │
│    OR interactive mode if no flags                       │
│       │                                                  │
│       ▼                                                  │
│  print_severity_banner() ──► color-coded SEV1/2/3        │
│       │                                                  │
│       ▼                                                  │
│  Groq LLaMA 3.3-70b ──► 6-section runbook:              │
│    1. Incident Summary                                   │
│    2. Immediate Actions (first 5 min)                    │
│    3. Root Cause Investigation                           │
│    4. Escalation Criteria                                │
│    5. Rollback Procedure                                 │
│    6. Post-Incident Checklist                            │
│       │                                                  │
│       ▼                                                  │
│  Color output based on severity                          │
│  --output ──► save as .md or .html                       │
└──────────────────────────────────────────────────────────┘
```

## Setup

```bash
cp config.example.env .env
pip install -r ../../shared/requirements.txt
```

## Usage

```bash
# SEV1 — all hands
python main.py --service payment-service \
  --symptoms "500s from all endpoints, latency >10s" \
  --severity SEV1

# SEV2 — team response
python main.py --service auth-service \
  --symptoms "Elevated error rate 3%, some users unable to login" \
  --severity SEV2

# Interactive mode
python main.py

# Save runbook
python main.py --service api --symptoms "timeouts" --output runbook.md
```

## Flags

| Flag | Description |
|---|---|
| `--service` | Service name experiencing the incident |
| `--symptoms` | Symptoms observed (what are you seeing?) |
| `--env` | Environment (default: `production`) |
| `--severity` | `SEV1` / `SEV2` / `SEV3` (default: `SEV2`) |
| `--output` | Save runbook as `.md` or `.html` |

## Severity Levels

| Level | Meaning | Color |
|---|---|---|
| SEV1 | CRITICAL — Customer impact, all hands | RED |
| SEV2 | HIGH — Significant degradation, team response | YELLOW |
| SEV3 | MEDIUM — Limited impact, monitor closely | CYAN |

## What's New

- **`--severity` flag**: SEV1/SEV2/SEV3 influences runbook urgency and response depth
- **Color-coded severity banner**: RED=SEV1, YELLOW=SEV2, CYAN=SEV3
- **Severity-aware AI prompt**: calibrates response speed and escalation paths
- **`logging` module** replacing bare print statements
- **Execution time** shown at end
