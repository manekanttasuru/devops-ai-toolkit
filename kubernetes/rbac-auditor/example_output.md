# Example Output — RBAC Auditor

```
[*] Kubernetes RBAC Auditor

[1/4] Fetching RBAC resources...
09:22:11 [INFO] ClusterRoles: 47 | CRBs: 12 | Roles: 23 | RBs: 31 | SAs: 18

[2/4] Checking service account pod usage...
[3/4] Building permissions map...
[4/4] Running AI security analysis...

============================================================
FINDING 1 — CRITICAL
Subject: ServiceAccount/ci-runner (namespace: ci)
Binding: ClusterRoleBinding/ci-admin → ClusterRole/cluster-admin
Risk: CI runner has unrestricted cluster-wide admin access.
     Compromise of CI = full cluster takeover.
Fix:
  kubectl delete clusterrolebinding ci-admin
  kubectl create rolebinding ci-deploy \
    --clusterrole=edit \
    --serviceaccount=ci:ci-runner \
    -n production

FINDING 2 — HIGH
Subject: ServiceAccount/monitoring (namespace: monitoring)
Permission: get/list/watch on secrets (all namespaces via ClusterRole)
Risk: Can read all secrets including TLS certs and DB passwords.

FINDING 3 — MEDIUM
Subject: ServiceAccount/old-batch-runner (namespace: default)
Status: UNUSED — no pods reference this service account
Risk: Orphaned SA with RoleBinding still active. Should be removed.
Fix:
  kubectl delete serviceaccount old-batch-runner -n default
  kubectl delete rolebinding old-batch-rb -n default

  FINDING SUMMARY
  ─────────────────────────
  CRITICAL    ██ 2
  HIGH        ████ 4
  MEDIUM      ███ 3
  LOW         █ 1
```
