# A4 — AWS Unused Resource Hunter

Scans for stopped EC2 instances, unattached EBS volumes, unassociated Elastic IPs, load balancers with no targets, and idle RDS instances. Estimates monthly cost waste and generates prioritized cleanup commands.

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│              Unused Resource Hunter                      │
│                                                          │
│  boto3 EC2:                                              │
│    describe_instances(stopped) ─────────────────┐        │
│    describe_volumes(available) ─────────────────┤        │
│    describe_addresses(unassociated) ─────────────┤  scan  │
│  boto3 ELBv2:                                   │        │
│    describe_load_balancers → target health ──────┤        │
│  boto3 RDS + CloudWatch:                        │        │
│    DatabaseConnections metric (7d avg=0) ────────┘        │
│       │                                                  │
│       ▼                                                  │
│  Cost estimation (hardcoded rates per resource type)     │
│       │                                                  │
│       ▼                                                  │
│  Groq LLaMA 3.3-70b ──► prioritized cleanup plan        │
│                          + safe deletion commands         │
└──────────────────────────────────────────────────────────┘
```

## Example Output

```
[*] AWS Unused Resource Hunter | Region: us-east-1

[1/5] Scanning for stopped EC2 instances...
      Found 3
[2/5] Scanning for unattached EBS volumes...
      Found 7 (total: 340 GB unattached)

PRIORITY CLEANUP LIST:
1. [EBS_UNATTACHED] vol-0abc123 (340 GB gp2) — $34.00/mo
   SAFE TO DELETE: No snapshots, tagged as test environment
   aws ec2 delete-volume --volume-id vol-0abc123

TOTAL ESTIMATED MONTHLY SAVINGS: $127.42
```

## Setup

```bash
cp config.example.env .env
pip install -r ../../shared/requirements.txt
```

## Usage

```bash
python main.py
python main.py --output cleanup-report.md
```

## Required Environment Variables

| Variable | Description |
|---|---|
| `GROQ_API_KEY` | Groq API key |
| `AWS_REGION` | AWS region |
| `AWS_ACCESS_KEY_ID` | AWS credentials |
| `AWS_SECRET_ACCESS_KEY` | AWS credentials |

## IAM Permissions Required

```json
{
  "Effect": "Allow",
  "Action": [
    "ec2:DescribeInstances", "ec2:DescribeVolumes", "ec2:DescribeAddresses",
    "elasticloadbalancing:DescribeLoadBalancers",
    "elasticloadbalancing:DescribeTargetGroups",
    "elasticloadbalancing:DescribeTargetHealth",
    "rds:DescribeDBInstances",
    "cloudwatch:GetMetricStatistics"
  ],
  "Resource": "*"
}
```
