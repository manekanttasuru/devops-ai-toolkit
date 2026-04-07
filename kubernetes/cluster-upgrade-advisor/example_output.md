# Example Output — Cluster Upgrade Advisor

```
[*] EKS Cluster Upgrade Advisor
    Cluster: prod-eks-cluster | Region: us-east-1

[1/3] Connecting to EKS API...
  ⟳  Fetching EKS cluster version for 'prod-eks-cluster'...
  ✓  Cluster version: 1.28

[2/3] Scanning for deprecated API versions in cluster...
  ✓  Found 3 deprecated API usage(s)

SEVERITY   RESOURCE                                  API VERSION                     FIX
------------------------------------------------------------------------------------------------------------------------
CRITICAL   ingresses/nginx-ingress (ingress-nginx)   extensions/v1beta1              → use networking.k8s.io/v1
HIGH       rolebindings/deploy-rb (ci)               rbac.authorization.k8s.io/v1beta1 → use rbac.authorization.k8s.io/v1
HIGH       horizontalpodautoscalers/api-hpa (prod)   autoscaling/v2beta2             → use autoscaling/v2

[3/3] Generating AI upgrade plan...

# EKS Cluster Upgrade Advisor
Cluster: prod-eks-cluster | Current Version: 1.28

## Deprecated APIs Found (3)
- [CRITICAL] ingresses/nginx-ingress (ingress-nginx): extensions/v1beta1 removed >=1.22
- [HIGH] rolebindings/deploy-rb (ci): rbac.authorization.k8s.io/v1beta1 removed >=1.22
- [HIGH] horizontalpodautoscalers/api-hpa (prod): autoscaling/v2beta2 removed >=1.26

## AI Upgrade Plan

Step 1 — CRITICAL: Fix deprecated API versions before upgrade
  Update ingress from extensions/v1beta1 to networking.k8s.io/v1:
  kubectl get ingress nginx-ingress -n ingress-nginx -o yaml | \
    sed 's|extensions/v1beta1|networking.k8s.io/v1|g' | kubectl apply -f -

Step 2 — RECOMMENDED: Upgrade control plane 1.28 → 1.29
  aws eks update-cluster-version \
    --name prod-eks-cluster \
    --kubernetes-version 1.29 \
    --region us-east-1

Step 3 — CAUTION: Update node groups after control plane
  aws eks update-nodegroup-version \
    --cluster-name prod-eks-cluster \
    --nodegroup-name standard-workers \
    --kubernetes-version 1.29
```
