# K2 — Kubernetes Cluster Upgrade Advisor

Reads the current EKS cluster version, scans all workloads for deprecated API versions, checks lifecycle dates, and generates a prioritized upgrade plan with exact commands.

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│               Cluster Upgrade Advisor                    │
│                                                          │
│  boto3 EKS API ──► current cluster version               │
│       │                                                  │
│       ▼                                                  │
│  kubectl get <resources> ──► scan all apiVersions        │
│       │                      across all namespaces       │
│       ▼                                                  │
│  Deprecated API map ──► match found vs known deprecated  │
│       │                                                  │
│       ▼                                                  │
│  K8s lifecycle table ──► EOL dates 1.24–1.32             │
│       │                                                  │
│       ▼                                                  │
│  Groq LLaMA 3.3-70b ──► prioritized upgrade plan        │
└──────────────────────────────────────────────────────────┘
```

## Example Output

```
[*] EKS Cluster Upgrade Advisor
[*] Cluster: prod-eks-cluster | Region: us-east-1

[1/3] Fetching cluster version from EKS API...
      Current version: 1.28
[2/3] Scanning for deprecated API versions in cluster...
      Found 3 deprecated API usage(s)
[3/3] Generating AI upgrade plan...

## Deprecated APIs Found
- ingresses/nginx-ingress (ingress-nginx): extensions/v1beta1 → >=1.22 use networking.k8s.io/v1
...

UPGRADE PLAN:
Step 1 (LOW risk): Update ingress resources from extensions/v1beta1 to networking.k8s.io/v1
  kubectl get ingress -A -o yaml | sed 's|extensions/v1beta1|networking.k8s.io/v1|g' | kubectl apply -f -
Step 2 (MEDIUM risk): Upgrade control plane from 1.28 → 1.29
  aws eks update-cluster-version --name prod-eks-cluster --kubernetes-version 1.29 --region us-east-1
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
python main.py --cluster-name my-eks-cluster --output upgrade-plan.md
```

## Required Environment Variables

| Variable | Description |
|---|---|
| `GROQ_API_KEY` | Groq API key |
| `AWS_REGION` | AWS region (or pass --region flag) |
| `AWS_ACCESS_KEY_ID` | AWS credentials |
| `AWS_SECRET_ACCESS_KEY` | AWS credentials |

## IAM Permissions Required

```json
{
  "Effect": "Allow",
  "Action": ["eks:DescribeCluster"],
  "Resource": "*"
}
```
