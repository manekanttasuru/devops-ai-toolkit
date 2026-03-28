# devops-ai-toolkit

**20 AI-powered tools for DevOps and SRE engineers — built from real infrastructure problems.**

---

I've spent 10+ years managing cloud infrastructure: 50+ EKS clusters, 300+ IoT devices, 80+ application migrations across clean energy, consumer technology, and automotive industries. Every tool in this repo came from a real production problem — a 3am page, a costly misconfiguration, a security finding that shouldn't have existed, or a runbook that was missing when we needed it most.

These tools use AI to turn raw infrastructure data into actionable findings in seconds.

---

## Tools

### Kubernetes

| Tool | Description |
|---|---|
| [K1 — pod-failure-analyzer](kubernetes/pod-failure-analyzer/) | Scans all namespaces for failing pods, fetches logs and describe output, AI diagnoses root cause with exact fix commands |
| [K2 — cluster-upgrade-advisor](kubernetes/cluster-upgrade-advisor/) | Reads EKS version, scans for deprecated APIs, generates prioritized upgrade plan with risk levels |
| [K3 — rbac-auditor](kubernetes/rbac-auditor/) | Maps all RBAC subjects to permissions, flags wildcard access, cluster-admin bindings, privilege escalation paths |
| [K4 — network-policy-analyzer](kubernetes/network-policy-analyzer/) | Identifies pods with no NetworkPolicy coverage, flags 0.0.0.0/0 policies, generates NetworkPolicy YAML |

### AWS

| Tool | Description |
|---|---|
| [A1 — iam-analyzer](aws/iam-analyzer/) | Lists all IAM users/roles/policies, finds *:* access, wildcard permissions, unused credentials >90 days |
| [A2 — security-group-auditor](aws/security-group-auditor/) | Scans all SGs for 0.0.0.0/0 rules, cross-references exposed EC2/RDS resources, suggests tighter rules |
| [A3 — vpc-network-analyzer](aws/vpc-network-analyzer/) | Fetches full VPC topology, identifies routing misconfigs, generates ASCII architecture diagram |
| [A4 — unused-resource-hunter](aws/unused-resource-hunter/) | Finds stopped EC2, unattached EBS, idle RDS, empty LBs — estimates monthly cost waste |

### Terraform

| Tool | Description |
|---|---|
| [T1 — security-plan-reviewer](terraform/security-plan-reviewer/) | Reviews terraform plan output for security issues, rates CRITICAL/HIGH/MEDIUM/LOW, provides exact HCL fixes |
| [T2 — drift-detector](terraform/drift-detector/) | Detects infrastructure drift, classifies as intentional/accidental/concerning, provides import or revert commands |
| [T3 — state-analyzer](terraform/state-analyzer/) | Analyzes terraform.tfstate for orphaned resources, missing tags, sensitive outputs, stale resources |
| [T4 — compliance-checker](terraform/compliance-checker/) | Checks .tf files against CIS, HIPAA, or SOC2 controls — PASS/FAIL/PARTIAL with remediation HCL |

### Monitoring

| Tool | Description |
|---|---|
| [M1 — dashboard-generator](monitoring/dashboard-generator/) | Generates complete Grafana dashboard JSON with PromQL queries, alerts, and variables — optionally pushes to Grafana |
| [M2 — log-pattern-analyzer](monitoring/log-pattern-analyzer/) | Reads log files or CloudWatch, extracts recurring patterns in batches, produces ranked pattern report |
| [M3 — grafana-alert-router](monitoring/grafana-alert-router/) | Classifies Grafana webhook alerts as P1–P4, assigns owning team, routes to Slack |
| [M4 — anomaly-detector](monitoring/anomaly-detector/) | Computes baseline vs recent metrics using standard deviation, flags >2 standard deviation deviations with urgency rating |

### SRE

| Tool | Description |
|---|---|
| [S1 — incident-runbook-generator](sre/incident-runbook-generator/) | Generates structured incident runbooks with exact commands for investigation, escalation, and rollback |
| [S2 — oncall-handoff-generator](sre/oncall-handoff-generator/) | Produces professional handoff briefs with system state, ranked concerns, and recommended first actions |
| [S3 — deployment-risk-scorer](sre/deployment-risk-scorer/) | Scores deployment risk, generates checklist tailored to the specific change type, defines go/no-go criteria |
| [S4 — chaos-planner](sre/chaos-planner/) | Creates complete chaos experiment plans with hypotheses, steady state, experiments, and blast radius assessment |

---

## Stack

- **AI**: [Groq](https://console.groq.com) — LLaMA 3.3-70b-versatile (fast, free tier available)
- **Language**: Python 3.9+
- **AWS**: boto3
- **Kubernetes**: kubectl via subprocess
- **Config**: python-dotenv

---

## Quick Start

```bash
# 1. Clone the repo
git clone https://github.com/venkatasuru/devops-ai-toolkit
cd devops-ai-toolkit

# 2. Install shared dependencies
pip install -r shared/requirements.txt

# 3. Get a free Groq API key
# → https://console.groq.com

# 4. Copy and fill in the config for the tool you want to run
cd kubernetes/pod-failure-analyzer
cp config.example.env .env
echo "GROQ_API_KEY=gsk_your_key_here" > .env

# 5. Run it
python main.py
```

Each tool is self-contained. Navigate to any tool's directory and run `python main.py`.

---

## Per-Tool Setup

Every tool follows the same pattern:

```
tool-name/
├── main.py            # Run this
├── README.md          # Tool-specific docs
└── config.example.env # Copy to .env and fill in
```

---

## Author

**Venkata Manikanta Suru**

10+ years in cloud infrastructure — EKS, AWS, Terraform, SRE practices across clean energy, consumer technology, and automotive.

[LinkedIn](https://www.linkedin.com/in/venkatasuru/)
