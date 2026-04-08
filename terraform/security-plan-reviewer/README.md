# T1 — Terraform Security Plan Reviewer

Parses `terraform plan` output for hardcoded secrets, encryption gaps, deletion protection issues, and open network rules. Prints a PASS/FAIL summary table and supports JSON output.

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│           Security Plan Reviewer                         │
│                                                          │
│  check_terraform_binary() ──► helpful error if missing   │
│  --plan file  OR  terraform plan -no-color               │
│       │                                                  │
│       ▼                                                  │
│  Pattern scanner (22 checks):                            │
│    Secrets: password/secret/api_key/AWS_KEY hardcoded    │
│    Network: 0.0.0.0/0, publicly_accessible               │
│    Encryption: storage_encrypted=false, encrypted=false  │
│    Protection: deletion_protection=false                 │
│    IAM: Action:*, Resource:*, public ACLs                │
│       │                                                  │
│       ▼                                                  │
│  --severity filter  OR  --format json                    │
│       │                                                  │
│       ▼                                                  │
│  Groq LLaMA 3.3-70b ──► HCL fixes per finding           │
│  PASS/FAIL summary table + compliance %                  │
└──────────────────────────────────────────────────────────┘
```

## Setup

```bash
cp config.example.env .env
pip install -r ../../shared/requirements.txt
```

## Usage

```bash
# From saved plan
terraform plan -no-color > plan.txt
python main.py --plan plan.txt

# Auto-run terraform plan
python main.py

# Filter by severity
python main.py --plan plan.txt --severity HIGH

# JSON output (for CI pipelines)
python main.py --plan plan.txt --format json

# Save report
python main.py --plan plan.txt --output security-review.md
```

## Flags

| Flag | Description |
|---|---|
| `--plan` | Path to terraform plan output file |
| `--severity` | Filter to CRITICAL / HIGH / MEDIUM / LOW and above |
| `--format` | `text` (default) or `json` |
| `--output` | Save report as `.md` or `.html` |

## What's New

- **Hardcoded secret detection**: passwords, API keys, AWS access keys, private keys
- **Deletion protection check**: `deletion_protection = false` on RDS, LBs
- **Unencrypted resource checks**: EBS (`encrypted = false`), RDS (`storage_encrypted = false`)
- **PASS/FAIL summary table**: total checks run vs issues found + % score
- **`--severity` flag**: filter output to CRITICAL/HIGH/MEDIUM/LOW
- **`--format json` flag**: structured output for CI integration
- **Terraform binary detection** at startup
- **Execution time** shown at end
