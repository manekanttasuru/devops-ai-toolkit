# T2 — Terraform Drift Detector

Runs `terraform plan` and identifies unexpected infrastructure changes. Classifies each drift as intentional, accidental, or concerning. Provides exact `terraform import` or revert commands.

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│                Drift Detector                            │
│                                                          │
│  terraform plan -no-color -refresh=true                  │
│       │                                                  │
│       ▼                                                  │
│  Parse changed resources:                                │
│    - "will be updated in-place"                         │
│    - "must be replaced"                                  │
│    - "will be destroyed"                                 │
│       │                                                  │
│       ▼                                                  │
│  Classify drift type:                                    │
│    configuration / tag / security / deletion             │
│       │                                                  │
│       ▼                                                  │
│  Groq LLaMA 3.3-70b ──► INTENTIONAL / ACCIDENTAL /     │
│                          CONCERNING + fix commands        │
└──────────────────────────────────────────────────────────┘
```

## Example Output

```
Drifted Resources (2 found):
- aws_security_group.web — updated [security drift]
- aws_instance.api — updated [configuration drift]

DRIFT ANALYSIS:
aws_security_group.web — CONCERNING
  What changed: Port 443 ingress CIDR changed from 10.0.0.0/8 to 0.0.0.0/0
  Risk: HIGH — Security group now exposes HTTPS to the entire internet.
  This looks like unauthorized manual change. Investigate CloudTrail.
  Revert:
    terraform apply -target=aws_security_group.web
```

## Setup

```bash
cp config.example.env .env
pip install -r ../../shared/requirements.txt
# Must be run inside a Terraform working directory
```

## Usage

```bash
cd /path/to/your/terraform/project
python /path/to/drift-detector/main.py
python /path/to/drift-detector/main.py --output drift-report.md
```

## Required Environment Variables

| Variable | Description |
|---|---|
| `GROQ_API_KEY` | Groq API key |
| `AWS_REGION` | AWS region |
| `AWS_ACCESS_KEY_ID` | AWS credentials |
| `AWS_SECRET_ACCESS_KEY` | AWS credentials |

## Prerequisites

- `terraform` in PATH
- Valid Terraform working directory with initialized state
