# A2 — AWS Security Group Auditor

Scans all security groups across all VPCs for dangerous inbound rules (0.0.0.0/0, ::/0), identifies which EC2/RDS resources are exposed, and generates AI-powered remediation recommendations.

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│              Security Group Auditor                      │
│                                                          │
│  boto3 EC2 ──► describe_security_groups (all VPCs)      │
│       │                                                  │
│       ▼                                                  │
│  Check each inbound rule:                                │
│    - 0.0.0.0/0 on any port ──► flag                     │
│    - ::/0 on any port ──► flag                          │
│    - Sensitive ports: 22, 3389, 3306, 5432,             │
│      6379, 27017, 9200, 9300 ──► CRITICAL               │
│       │                                                  │
│       ▼                                                  │
│  Cross-reference: describe_instances + describe_db_inst  │
│  → which EC2/RDS use this SG?                           │
│       │                                                  │
│       ▼                                                  │
│  Groq LLaMA 3.3-70b ──► risk per resource + fixes       │
└──────────────────────────────────────────────────────────┘
```

## Example Output

```
[CRITICAL] sg-0abc123 (web-tier) | VPC: vpc-12345
  Attached to: EC2:prod-web-server-01(running), EC2:prod-web-server-02(running)
  Port 22 (SSH) open to 0.0.0.0/0

AI ANALYSIS:
CRITICAL: SSH port 22 exposed to internet on production web servers.
Risk: Brute-force attacks, credential stuffing, lateral movement.
Fix:
  aws ec2 revoke-security-group-ingress \
    --group-id sg-0abc123 \
    --protocol tcp --port 22 --cidr 0.0.0.0/0
  aws ec2 authorize-security-group-ingress \
    --group-id sg-0abc123 \
    --protocol tcp --port 22 --cidr 10.0.0.0/8
```

## Setup

```bash
cp config.example.env .env
pip install -r ../../shared/requirements.txt
```

## Usage

```bash
python main.py
python main.py --output sg-audit.md
```

## Required Environment Variables

| Variable | Description |
|---|---|
| `GROQ_API_KEY` | Groq API key |
| `AWS_REGION` | AWS region to scan |
| `AWS_ACCESS_KEY_ID` | AWS credentials |
| `AWS_SECRET_ACCESS_KEY` | AWS credentials |

## IAM Permissions Required

```json
{
  "Effect": "Allow",
  "Action": [
    "ec2:DescribeSecurityGroups", "ec2:DescribeInstances",
    "rds:DescribeDBInstances"
  ],
  "Resource": "*"
}
```
