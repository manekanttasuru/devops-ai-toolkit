# T3 — Terraform State Analyzer

Reads `terraform.tfstate`, identifies orphaned resources, missing standard tags, sensitive values in outputs, and stale resources. AI produces a cleanup and remediation plan.

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│               State Analyzer                             │
│                                                          │
│  terraform.tfstate (JSON) ──► parse all resources        │
│       │                                                  │
│       ▼                                                  │
│  Checks:                                                 │
│    - Missing tags: Name, Environment, Owner              │
│    - Outputs with sensitive=false but secret-looking     │
│      values (password, token, key, secret)              │
│    - Resource type distribution                          │
│    - State version and backend type                      │
│       │                                                  │
│       ▼                                                  │
│  Groq LLaMA 3.3-70b ──► cleanup plan with               │
│                          terraform state rm commands      │
└──────────────────────────────────────────────────────────┘
```

## Example Output

```
State Summary:
  Total resources: 47
  Missing tags: 12 resources missing Name, Environment, or Owner
  Sensitive outputs: output.db_password — name contains 'password' but sensitive=false

AI ANALYSIS:
CRITICAL: output.db_password is exposed in plain text in state.
  Anyone with state access can read the database password.
Fix:
  output "db_password" {
    value     = aws_db_instance.main.password
    sensitive = true
  }
```

## Setup

```bash
cp config.example.env .env
pip install -r ../../shared/requirements.txt
```

## Usage

```bash
python main.py --state terraform.tfstate
python main.py --state /path/to/other.tfstate
python main.py --state terraform.tfstate --output state-report.md
```

## Required Environment Variables

| Variable | Description |
|---|---|
| `GROQ_API_KEY` | Groq API key |
