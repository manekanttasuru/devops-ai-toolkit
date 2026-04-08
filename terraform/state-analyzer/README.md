# T3 — Terraform State Analyzer

Reads `terraform.tfstate`, detects duplicate resource names, sensitive values, empty attributes from incomplete provisioning, resource age estimates, and produces a cleanup plan.

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│               State Analyzer                             │
│                                                          │
│  check_terraform_binary() ──► advisory warning           │
│  parse terraform.tfstate (JSON)                          │
│       │                                                  │
│       ▼                                                  │
│  Per resource:                                           │
│    duplicate name detection ──► flag same name reuse     │
│    sensitive attr scan ──► password/token/key in attrs   │
│    regex patterns ──► AWS keys, private keys, tokens     │
│    empty/null attrs > 3 ──► incomplete provisioning      │
│    creation timestamp ──► age estimation in days         │
│  Per output:                                             │
│    keyword match ──► sensitive=true missing              │
│       │                                                  │
│       ▼                                                  │
│  --filter aws_instance ──► scope by resource type        │
│  Groq LLaMA 3.3-70b ──► cleanup plan + state rm cmds    │
└──────────────────────────────────────────────────────────┘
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
python main.py --state terraform.tfstate --filter aws_instance
python main.py --state terraform.tfstate --output state-report.md
```

## Flags

| Flag | Description |
|---|---|
| `--state` | Path to state file (default: `terraform.tfstate`) |
| `--filter` | Only analyze this resource type (e.g. `aws_instance`) |
| `--output` | Save report as `.md` or `.html` |

## Sensitive Value Detection

Flags attributes whose name or value matches:
- Keywords: `password`, `secret`, `key`, `token`, `credential`, `api_key`, `passwd`
- Patterns: AWS access keys (`AKIA...`), private keys (`-----BEGIN RSA PRIVATE KEY`), GitHub tokens (`ghp_...`)

## What's New

- **Duplicate resource name detection**: same `name` used by multiple resource types
- **Empty/null attribute check**: >3 null attrs suggests incomplete provisioning
- **Resource age estimation**: parses `create_time`, `created_at`, `launch_time` etc.
- **`--filter` flag**: scope analysis to one resource type
- **Sensitive value scan**: regex patterns for real secrets, not just keyword names
- **Terraform binary detection** (advisory), execution timing
