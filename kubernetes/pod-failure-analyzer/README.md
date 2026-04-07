# K1 — Kubernetes Pod Failure Analyzer

Scans every namespace for pods not in `Running` or `Succeeded` state, fetches their logs and describe output, then uses AI to diagnose root causes and suggest exact fix commands.

## Architecture

```
┌─────────────────────────────────────────────────────────┐
│                   Pod Failure Analyzer                  │
│                                                         │
│  kubectl get pods (all ns)  [retry ×3]                  │
│       │                                                 │
│       ▼                                                 │
│  Filter failing pods ──► CrashLoopBackOff  [RED]        │
│       │                  OOMKilled          [RED]        │
│       │                  Pending            [YELLOW]     │
│       │                  Evicted / Error    [RED]        │
│       ▼                                                 │
│  kubectl describe pod ──► raw describe output           │
│  kubectl logs --previous ──► last 100 log lines         │
│       │                                                 │
│       ▼                                                 │
│  Groq LLaMA 3.3-70b ──► Root cause + fix commands      │
│       │                                                 │
│       ▼                                                 │
│  Color-coded terminal output                            │
│  Summary: "Found X failing pods across Y namespaces"   │
│  Optional --output markdown/HTML                        │
└─────────────────────────────────────────────────────────┘
```

## Setup

```bash
cp config.example.env .env
pip install -r ../../shared/requirements.txt
```

## Usage

```bash
# Scan all namespaces
python main.py

# Scope to one namespace
python main.py --namespace production
python main.py -n production

# Scan all namespaces explicitly
python main.py --all-namespaces

# Preview what would be scanned (no AI calls)
python main.py --dry-run

# Save report
python main.py -n production --output report.md
python main.py --output report.html
```

## Flags

| Flag | Description |
|---|---|
| `--namespace / -n` | Scope to a single namespace |
| `--all-namespaces / -A` | Explicitly scan all namespaces (default) |
| `--dry-run` | Show namespaces that would be scanned without calling AI |
| `--output` | Save report as `.md` or `.html` |

## Required Environment Variables

| Variable | Description |
|---|---|
| `GROQ_API_KEY` | Groq API key from console.groq.com |

## What's New

- **Retry logic**: kubectl commands retry up to 3 times on failure
- **Color-coded output**: RED for CrashLoopBackOff/OOMKilled, YELLOW for Pending
- **Summary line**: "Found X failing pods across Y namespaces"
- **`--dry-run` flag**: inspect scope without running AI
- **Proper logging**: structured log output with timestamps
- **Improved error messages**: tells you exactly how to fix kubectl config issues
