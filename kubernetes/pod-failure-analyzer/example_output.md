# Example Output — Pod Failure Analyzer

```
[*] Kubernetes Pod Failure Analyzer
[*] Scanning for failing pods...

09:14:22 [INFO] Scanning 4 namespace(s): default, production, staging, monitoring

[+] Namespace 'production': 2 failing pod(s)
    Analyzing: api-server-7d9f8b-xkp2q [CrashLoopBackOff]  ← printed in RED
    Done.

    Analyzing: worker-6c9f7d-mn3p1 [OOMKilled]             ← printed in RED
    Done.

[+] Namespace 'staging': 1 failing pod(s)
    Analyzing: frontend-deploy-abc12 [Pending]              ← printed in YELLOW
    Done.

============================================================
  SUMMARY: Found 3 failing pod(s) across 2 namespace(s)
============================================================

# Kubernetes Pod Failure Analysis
Generated: 2025-01-15 09:14 UTC
Found **3 failing pod(s)** across **2 namespace(s)**

## Pod: api-server-7d9f8b-xkp2q (namespace: production)
**Status:** CrashLoopBackOff

ROOT CAUSE: Missing environment variable DATABASE_URL causing panic on startup
SEVERITY: CRITICAL
EXPLANATION: The pod crashes immediately on startup with "panic: DATABASE_URL must
be set" (exit code 1). The previous container shows the same error, confirming this
is a configuration issue, not a transient failure.
FIX COMMANDS:
  kubectl set env deployment/api-server DATABASE_URL=postgres://host:5432/db -n production
  kubectl rollout status deployment/api-server -n production

---

## Pod: worker-6c9f7d-mn3p1 (namespace: production)
**Status:** OOMKilled

ROOT CAUSE: Memory limit too low for workload — container killed by OOM killer
SEVERITY: HIGH
EXPLANATION: The worker pod was killed because it exceeded its memory limit of 256Mi.
The logs show it was processing a large batch job when killed. The OOMKilled termination
reason in the container status confirms this.
FIX COMMANDS:
  kubectl patch deployment worker -n production -p \
    '{"spec":{"template":{"spec":{"containers":[{"name":"worker","resources":{"limits":{"memory":"512Mi"}}}]}}}}'
  kubectl rollout status deployment/worker -n production
```

## Dry Run Output

```
$ python main.py --dry-run

[DRY RUN] Would scan namespaces for failing pods.
[DRY RUN] Namespaces to scan: ['default', 'production', 'staging', 'monitoring', 'kube-system']
```
