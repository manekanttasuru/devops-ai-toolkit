# K4 — Kubernetes Network Policy Analyzer

Maps all pods against existing NetworkPolicies to identify unprotected namespaces and overly permissive policies. Generates production-ready NetworkPolicy YAML for every gap found.

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│              Network Policy Analyzer                     │
│                                                          │
│  kubectl get pods --all-namespaces ──► namespace map     │
│  kubectl get networkpolicies -A  ──► policy map          │
│       │                                                  │
│       ▼                                                  │
│  Coverage analysis:                                      │
│    - Namespaces with zero NetworkPolicy = OPEN           │
│    - Policies with 0.0.0.0/0 CIDR = overly permissive   │
│    - Empty podSelector = applies to ALL pods             │
│       │                                                  │
│       ▼                                                  │
│  Groq LLaMA 3.3-70b ──► gap analysis + NetworkPolicy    │
│                          YAML blocks per namespace        │
└──────────────────────────────────────────────────────────┘
```

## Example Output

```
Namespace: payments — NO POLICY (OPEN)
  Pods: ['checkout-api', 'payment-processor', 'fraud-detector']
  ** All traffic allowed to/from these pods **

AI ANALYSIS:
CRITICAL: namespace 'payments' has no NetworkPolicy
Blast radius: Any compromised pod in the cluster can reach payment-processor directly.

Suggested policy:
```yaml
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: default-deny-all
  namespace: payments
spec:
  podSelector: {}
  policyTypes: [Ingress, Egress]
```
```

## Setup

```bash
cp config.example.env .env
pip install -r ../../shared/requirements.txt
```

## Usage

```bash
python main.py
python main.py --output network-policy-report.md
```

## Required Environment Variables

| Variable | Description |
|---|---|
| `GROQ_API_KEY` | Groq API key |
