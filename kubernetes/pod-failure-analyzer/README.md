# K1 — Kubernetes Pod Failure Analyzer

Scans every namespace for pods not in `Running` or `Succeeded` state, fetches their logs and describe output, then uses AI to diagnose root causes and suggest exact fix commands.

## Architecture

```
┌─────────────────────────────────────────────────────────┐
│                   Pod Failure Analyzer                  │
│                                                         │
│  kubectl get pods (all ns)                              │
│       │                                                 │
│       ▼                                                 │
│  Filter failing pods ──► CrashLoopBackOff               │
│       │                  OOMKilled                      │
│       │                  Pending / Evicted / Error      │
│       ▼                                                 │
│  kubectl describe pod ──► raw describe output           │
│  kubectl logs --previous ──► last 100 log lines         │
│       │                                                 │
│       ▼                                                 │
│  Groq LLaMA 3.3-70b ──► Root cause + fix commands      │
│       │                                                 │
│       ▼                                                 │
│  Terminal report + --output markdown/HTML               │
└─────────────────────────────────────────────────────────┘
```

## Example Output

```
[*] Kubernetes Pod Failure Analyzer
[*] Scanning for failing pods...

[+] Namespace 'production': 2 failing pod(s)
    Analyzing pod: api-server-7d9f8b-xkp2q (CrashLoopBackOff)...

ROOT CAUSE: Missing environment variable DATABASE_URL causing panic on startup
SEVERITY: CRITICAL
EXPLANATION: The pod is crash-looping because the application panics immediately
on startup when DATABASE_URL is not set. The logs show "panic: DATABASE_URL must
be set" followed by exit code 1. The previous container also shows the same error.
FIX COMMANDS:
  kubectl set env deployment/api-server DATABASE_URL=postgres://host:5432/db -n production
  kubectl rollout status deployment/api-server -n production
```

## Setup

```bash
cp config.example.env .env
# Edit .env with your GROQ_API_KEY
pip install -r ../../shared/requirements.txt
```

## Usage

```bash
# Scan all namespaces
python main.py

# Scope to one namespace
python main.py --namespace production

# Save report
python main.py --namespace production --output report.md
python main.py --output report.html
```

## Required Environment Variables

| Variable | Description |
|---|---|
| `GROQ_API_KEY` | Groq API key from console.groq.com |

## Prerequisites

- `kubectl` configured and pointing at target cluster
- Sufficient RBAC to `get`/`list` pods and read logs across namespaces
