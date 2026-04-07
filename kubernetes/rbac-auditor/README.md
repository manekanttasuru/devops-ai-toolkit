# K3 — Kubernetes RBAC Auditor

Fetches all RBAC resources, maps every subject to its effective permissions, detects unused service accounts, and uses AI to flag dangerous configurations with a severity summary table.

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│                   RBAC Auditor                           │
│                                                          │
│  kubectl get clusterroles ──┐  [retry ×3 each]          │
│  kubectl get roles ─────────┤                            │
│  kubectl get clusterrolebindings ──┤  permissions map    │
│  kubectl get rolebindings ──┤                            │
│  kubectl get serviceaccounts ──┘                         │
│       │                                                  │
│  kubectl get pods ──► SA → pod usage map                 │
│    (detects unused service accounts)                     │
│       │                                                  │
│       ▼                                                  │
│  Groq LLaMA 3.3-70b ──► CRITICAL/HIGH/MEDIUM/LOW        │
│                          + exact kubectl/YAML fixes       │
│                          + SUMMARY TABLE                  │
└──────────────────────────────────────────────────────────┘
```

## Setup

```bash
cp config.example.env .env
pip install -r ../../shared/requirements.txt
```

## Usage

```bash
# Audit entire cluster
python main.py

# Scope to one namespace
python main.py --namespace production
python main.py -n ci

# Preview without AI calls
python main.py --dry-run

# Save report
python main.py --output rbac-audit.md
```

## Flags

| Flag | Description |
|---|---|
| `--namespace / -n` | Scope audit to a specific namespace |
| `--dry-run` | Show what would be audited without running AI |
| `--output` | Save report as `.md` or `.html` |

## Required Environment Variables

| Variable | Description |
|---|---|
| `GROQ_API_KEY` | Groq API key |

## What's New

- **`--namespace` flag**: scope audit to a single namespace
- **Unused SA detection**: cross-references pod specs to find SAs with no workload
- **Severity summary table**: visual bar chart of CRITICAL/HIGH/MEDIUM/LOW counts
- **Retry logic** on all kubectl calls
- **Proper logging** with timestamps
