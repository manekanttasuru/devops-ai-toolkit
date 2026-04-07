# Example Output — Network Policy Analyzer

```
[*] Kubernetes Network Policy Analyzer

[1/3] Fetching all pods across namespaces...
09:31:05 [INFO] Found 47 pods across 6 namespaces

[2/3] Fetching all NetworkPolicies...
09:31:06 [INFO] Found 3 policies across 2 namespaces

  Coverage: 38.3%  (18/47 non-system pods have NetworkPolicy coverage)
  Uncovered namespaces: 3
    ✗ payments
    ✗ staging
    ✗ data-pipeline

[3/3] Running AI analysis and generating policy YAML...

# Kubernetes Network Policy Analysis
Coverage: 38.3% (18/47 pods covered)
Uncovered namespaces: 3

## Coverage Map
Namespace: monitoring — COVERED
  Pods (4): ['prometheus', 'grafana', 'alertmanager', 'node-exporter']
  Policy: monitoring-default-deny

Namespace: payments — NO POLICY (OPEN)
  Pods (8): ['checkout-api', 'payment-processor', 'fraud-detector', 'billing-svc']
  ** No NetworkPolicies — all ingress/egress traffic allowed **

Namespace: staging — NO POLICY (OPEN)
  Pods (12): ['api-v2', 'worker-1', 'worker-2', ...]
  ** No NetworkPolicies — all ingress/egress traffic allowed **

## AI Analysis & Suggested Policies

CRITICAL: namespace 'payments' has zero NetworkPolicy coverage
Blast radius: Any compromised pod in the cluster can reach payment-processor on port 8080.
This violates PCI-DSS requirements for network segmentation of cardholder data.

Suggested policy for 'payments':
```yaml
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: default-deny-all
  namespace: payments
spec:
  podSelector: {}
  policyTypes:
  - Ingress
  - Egress
---
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: allow-internal-payments
  namespace: payments
spec:
  podSelector:
    matchLabels:
      app: payment-processor
  policyTypes:
  - Ingress
  ingress:
  - from:
    - podSelector:
        matchLabels:
          app: checkout-api
    ports:
    - protocol: TCP
      port: 8080
```
```
