# K3 — Kubernetes RBAC Auditor

Fetches all ClusterRoles, Roles, RoleBindings, ClusterRoleBindings, and ServiceAccounts. Maps every subject to its effective permissions and uses AI to flag dangerous configurations and privilege escalation paths.

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│                   RBAC Auditor                           │
│                                                          │
│  kubectl get clusterroles ──┐                            │
│  kubectl get roles ─────────┤                            │
│  kubectl get clusterrolebindings ──┤  build permissions  │
│  kubectl get rolebindings ──┤      map per subject       │
│  kubectl get serviceaccounts ──┘                         │
│       │                                                  │
│       ▼                                                  │
│  Permission summarizer ──► compact text representation   │
│       │                                                  │
│       ▼                                                  │
│  Groq LLaMA 3.3-70b ──► CRITICAL/HIGH/MEDIUM/LOW findings│
│                          + exact kubectl/YAML fixes       │
└──────────────────────────────────────────────────────────┘
```

## Example Output

```
FINDING 1 — CRITICAL
Subject: ServiceAccount/ci-runner (namespace: ci)
Permission: ClusterRole/cluster-admin via ClusterRoleBinding/ci-admin
Risk: CI service account has unrestricted cluster-wide admin access.
     Compromise of CI pipeline = full cluster takeover.
Fix:
  kubectl delete clusterrolebinding ci-admin
  # Apply scoped role instead:
  kubectl create rolebinding ci-deploy --clusterrole=edit --serviceaccount=ci:ci-runner -n production

FINDING 2 — HIGH
Subject: ServiceAccount/monitoring (namespace: monitoring)
Permission: get/list/watch on secrets (all namespaces)
Risk: Can read all secrets including TLS certs and database passwords.
```

## Setup

```bash
cp config.example.env .env
pip install -r ../../shared/requirements.txt
```

## Usage

```bash
python main.py
python main.py --output rbac-audit.md
```

## Required Environment Variables

| Variable | Description |
|---|---|
| `GROQ_API_KEY` | Groq API key |

## Prerequisites

- `kubectl` configured with cluster access
- RBAC permissions: `get`/`list` on roles, rolebindings, clusterroles, clusterrolebindings, serviceaccounts
