# A2 — AWS Security Group Auditor

Scans all security groups for dangerous inbound rules, overly broad egress, orphaned groups with no resources attached, and generates exact remediation AWS CLI commands.

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│              Security Group Auditor                      │
│                                                          │
│  validate_credentials() ──► STS check                    │
│  [spinner] describe_security_groups (all VPCs)           │
│  [spinner] cross-reference EC2/RDS resources             │
│       │                                                  │
│       ▼                                                  │
│  Per rule:                                               │
│    - 0.0.0.0/0 inbound → port name mapping               │
│      "SSH (22)" / "MySQL/RDS (3306)" / "RDP (3389)"     │
│    - ::/0 IPv6 open → flag                               │
│    - Egress 0.0.0.0/0 protocol=-1 → MEDIUM               │
│    - No resources attached → ORPHANED                    │
│       │                                                  │
│       ▼                                                  │
│  Remediation command per finding:                        │
│    aws ec2 revoke-security-group-ingress --group-id X   │
│       │                                                  │
│       ▼                                                  │
│  Groq LLaMA 3.3-70b ──► risk analysis + validated fixes  │
└──────────────────────────────────────────────────────────┘
```

## Setup

```bash
cp config.example.env .env
pip install -r ../../shared/requirements.txt
```

## Usage

```bash
python main.py
python main.py --profile prod-readonly
python main.py --region eu-west-1
python main.py --output sg-audit.md
```

## Flags

| Flag | Description |
|---|---|
| `--profile` | AWS named profile |
| `--region` | AWS region override (fallback: `AWS_REGION` env) |
| `--output` | Save report as `.md` or `.html` |

## Color Coding

| Color | Meaning |
|---|---|
| RED | CRITICAL — sensitive port open to internet |
| YELLOW | HIGH/MEDIUM — open port or broad egress |
| CYAN | LOW — orphaned security group |

## IAM Permissions Required

```json
{
  "Action": ["ec2:DescribeSecurityGroups","ec2:DescribeInstances",
             "rds:DescribeDBInstances"],
  "Resource": "*"
}
```

## What's New

- **Orphaned SG detection**: flags groups with no EC2/RDS resources attached
- **Egress rule check**: flags 0.0.0.0/0 all-protocol egress (data exfiltration risk)
- **Port name mapping**: shows "SSH (22)", "MySQL/RDS (3306)" instead of raw port numbers
- **Remediation commands**: exact `aws ec2 revoke-security-group-ingress` per finding
- **Color-coded output**: RED/YELLOW/CYAN by severity
- **`--profile` flag**, credential validation at startup, progress spinner
