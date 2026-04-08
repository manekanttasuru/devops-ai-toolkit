# T2 — Terraform Drift Detector

Runs `terraform plan`, classifies each drifted resource as INTENTIONAL/ACCIDENTAL/CONCERNING/UNKNOWN, provides a per-resource recommendation (`terraform import`, `terraform apply`, or `investigate first`), and prints a drift summary.

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│                Drift Detector                            │
│                                                          │
│  check_terraform_binary() ──► error if missing           │
│  terraform plan -no-color -refresh=true                  │
│       │                                                  │
│       ▼                                                  │
│  Per changed resource:                                   │
│    - Security patterns → CONCERNING                      │
│    - Tag-only patterns → INTENTIONAL                     │
│    - Destruction → CONCERNING                            │
│    - Other changes → UNKNOWN                             │
│  --ignore-tags → skip tag-only drift                     │
│       │                                                  │
│       ▼                                                  │
│  Timestamp per resource (detected_at ISO8601)            │
│  Recommendation + exact command per resource             │
│       │                                                  │
│       ▼                                                  │
│  Groq LLaMA 3.3-70b ──► deeper classification           │
│  Drift summary: X resources, Y need attention            │
└──────────────────────────────────────────────────────────┘
```

## Setup

```bash
cp config.example.env .env
pip install -r ../../shared/requirements.txt
# Run from inside a Terraform working directory
```

## Usage

```bash
cd /path/to/terraform/project
python /path/to/drift-detector/main.py

# Skip noisy tag-only drift
python main.py --ignore-tags

# Save report
python main.py --output drift-report.md
```

## Flags

| Flag | Description |
|---|---|
| `--ignore-tags` | Skip tag-only drift (common, usually low risk) |
| `--output` | Save report as `.md` or `.html` |

## Drift Classifications

| Class | Meaning | Default Recommendation |
|---|---|---|
| CONCERNING | Security/IAM/encryption changed | `investigate first` |
| ACCIDENTAL | Non-security change, likely manual | `terraform apply` |
| INTENTIONAL | Tag-only change | `terraform apply` |
| UNKNOWN | Change type unclear | `investigate first` |

## What's New

- **4-way classification**: INTENTIONAL / ACCIDENTAL / CONCERNING / UNKNOWN
- **Timestamp per resource**: `detected_at` ISO8601 for audit trail
- **`--ignore-tags` flag**: suppress tag-only drift noise
- **Per-resource recommendation** + exact command
- **Drift summary table** with counts per classification
- **Terraform binary detection**, execution timing
