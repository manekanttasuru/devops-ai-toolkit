# K4 — Kubernetes Network Policy Analyzer

Maps all pods against existing NetworkPolicies, calculates coverage percentage, flags unprotected namespaces, and generates production-ready NetworkPolicy YAML for the top 3 gaps found.

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│              Network Policy Analyzer                     │
│                                                          │
│  kubectl get pods --all-namespaces ──► namespace map     │
│  kubectl get networkpolicies -A  ──► policy map          │
│       │         [retry ×3 each]                          │
│       ▼                                                  │
│  Coverage calculation:                                   │
│    covered_pods / total_pods × 100 = X%                  │
│    ──► color coded: GREEN ≥80%, YELLOW ≥50%, RED <50%   │
│  Gap detection:                                          │
│    - Namespace with zero policies = OPEN                 │
│    - Policies with 0.0.0.0/0 = overly permissive         │
│    - Empty podSelector = applies to ALL pods             │
│       │                                                  │
│       ▼                                                  │
│  Groq LLaMA 3.3-70b ──► gap analysis + NetworkPolicy    │
│    YAML for TOP 3 unprotected namespaces                 │
└──────────────────────────────────────────────────────────┘
```

## Setup

```bash
cp config.example.env .env
pip install -r ../../shared/requirements.txt
```

## Usage

```bash
python main.py
python main.py --dry-run
python main.py --output network-policy-report.md
```

## Flags

| Flag | Description |
|---|---|
| `--dry-run` | Show what would be analyzed without running AI |
| `--output` | Save report as `.md` or `.html` |

## Required Environment Variables

| Variable | Description |
|---|---|
| `GROQ_API_KEY` | Groq API key |

## What's New

- **Coverage percentage**: `X% of pods have NetworkPolicy coverage` printed with color
- **NetworkPolicy YAML for top 3 gaps**: generated automatically for unprotected namespaces
- **Improved gap detection**: zero-policy namespaces clearly flagged with `✗`
- **Retry logic** on all kubectl calls
- **Proper logging** with timestamps
