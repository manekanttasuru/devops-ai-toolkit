# A3 — AWS VPC Network Analyzer

Fetches complete VPC topology, checks subnet IP exhaustion, detects missing flow logs, flags public subnets with running instances, and generates an ASCII topology diagram.

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│              VPC Network Analyzer                        │
│                                                          │
│  validate_credentials() + [spinner] fetch topology       │
│       │                                                  │
│       ▼                                                  │
│  Automatic checks:                                       │
│    describe_flow_logs ──► NO FLOW LOGS = HIGH            │
│    AvailableIpAddressCount < 20% ──► IP_EXHAUSTION = HIGH│
│    IGW route + running instances ──► PUBLIC_INSTANCES    │
│       │                                                  │
│       ▼                                                  │
│  ASCII topology map:                                     │
│    ┌─ VPC name (cidr) ⚠ NO FLOW LOGS                    │
│    │  ├─ 🌐 Internet Gateway                             │
│    │  ├─ PUBLIC subnets (N)                              │
│    │  └─ PRIVATE subnets (N) ⚠ 95% FULL                 │
│       │                                                  │
│       ▼                                                  │
│  Groq LLaMA 3.3-70b ──► analysis referencing diagram    │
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
python main.py --vpc-id vpc-0abc1234
python main.py --profile prod-readonly --region eu-west-1
python main.py --output vpc-analysis.md
```

## Flags

| Flag | Description |
|---|---|
| `--vpc-id` | Scope to a specific VPC ID |
| `--profile` | AWS named profile |
| `--region` | AWS region override |
| `--output` | Save report as `.md` or `.html` |

## Automatic Findings

| Check | Severity | Trigger |
|---|---|---|
| No VPC flow logs | HIGH | No flow log resource for VPC |
| IP exhaustion | HIGH | <20% IPs free in subnet |
| Public subnet with instances | CRITICAL | Subnet has IGW route AND running EC2 |

## IAM Permissions Required

```json
{
  "Action": ["ec2:DescribeVpcs","ec2:DescribeSubnets","ec2:DescribeRouteTables",
             "ec2:DescribeInternetGateways","ec2:DescribeNatGateways",
             "ec2:DescribeFlowLogs","ec2:DescribeInstances",
             "ec2:DescribeVpcEndpoints","ec2:DescribeNetworkAcls"],
  "Resource": "*"
}
```

## What's New

- **IP exhaustion check**: flags subnets with <20% available IPs
- **Flow log detection**: flags VPCs with no flow logs (HIGH severity)
- **Public subnet + instance detection**: CRITICAL when instances run in IGW-routed subnets
- **ASCII topology diagram**: printed to terminal before AI analysis
- **`--vpc-id` scoping flag**, `--profile` flag, credential validation, progress spinner
