# K2 — Kubernetes Cluster Upgrade Advisor

Reads the current EKS cluster version, scans all workloads for deprecated API versions (1.24–1.31), checks lifecycle dates, and generates a prioritized upgrade plan with RECOMMENDED/CAUTION/CRITICAL ratings per step.

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│               Cluster Upgrade Advisor                    │
│                                                          │
│  boto3 EKS API ──► current cluster version [progress ⟳] │
│       │                                                  │
│       ▼                                                  │
│  kubectl get <resources> ──► scan all apiVersions        │
│       │    [retry ×3 per resource type]                  │
│       ▼                                                  │
│  Deprecated API map ──► match + severity rating          │
│    CRITICAL / HIGH / MEDIUM per API                      │
│  K8s lifecycle table: 1.24–1.32 EOL dates                │
│  NEW: 1.28, 1.29, 1.30, 1.31 specific deprecations      │
│       │                                                  │
│       ▼                                                  │
│  Groq LLaMA 3.3-70b ──► upgrade plan with               │
│    RECOMMENDED / CAUTION / CRITICAL per step             │
└──────────────────────────────────────────────────────────┘
```

## Setup

```bash
cp config.example.env .env
pip install -r ../../shared/requirements.txt
```

## Usage

```bash
python main.py --cluster-name my-eks-cluster
python main.py --cluster-name my-eks-cluster --region eu-west-1
python main.py --cluster-name my-eks-cluster --dry-run
python main.py --cluster-name my-eks-cluster --output upgrade-plan.md
```

## Flags

| Flag | Description |
|---|---|
| `--cluster-name` | EKS cluster name **(required)** |
| `--region` | AWS region (default: `AWS_REGION` env var or `us-east-1`) |
| `--dry-run` | Show what would run without executing |
| `--output` | Save report as `.md` or `.html` |

## Required Environment Variables

| Variable | Description |
|---|---|
| `GROQ_API_KEY` | Groq API key |
| `AWS_REGION` | AWS region (fallback if --region not provided) |
| `AWS_ACCESS_KEY_ID` | AWS credentials |
| `AWS_SECRET_ACCESS_KEY` | AWS credentials |

## IAM Permissions

```json
{ "Effect": "Allow", "Action": ["eks:DescribeCluster"], "Resource": "*" }
```

## What's New

- **Progress indicator** while fetching cluster info
- **Deprecated API checks** for k8s 1.28, 1.29, 1.30, 1.31 (new removals)
- **Severity per deprecated API**: CRITICAL/HIGH/MEDIUM in the scan table
- **Upgrade plan ratings**: RECOMMENDED/CAUTION/CRITICAL per step (not just risk)
- **`--dry-run` flag**: validate setup without API calls
- **Retry logic** on all kubectl subprocess calls
