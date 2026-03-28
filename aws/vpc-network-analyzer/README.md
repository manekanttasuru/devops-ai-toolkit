# A3 — AWS VPC Network Analyzer

Fetches complete VPC topology (subnets, route tables, IGWs, NAT gateways, peering, endpoints, NACLs) and uses AI to identify misconfigurations and generate an ASCII architecture diagram.

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│              VPC Network Analyzer                        │
│                                                          │
│  boto3 EC2:                                              │
│    describe_vpcs ──────────────────┐                     │
│    describe_subnets ───────────────┤                     │
│    describe_route_tables ──────────┤  topology map       │
│    describe_internet_gateways ─────┤                     │
│    describe_nat_gateways ──────────┤                     │
│    describe_vpc_peering_connections┤                     │
│    describe_vpc_endpoints ─────────┤                     │
│    describe_network_acls ──────────┘                     │
│       │                                                  │
│       ▼                                                  │
│  Groq LLaMA 3.3-70b:                                    │
│    - Misconfiguration analysis                           │
│    - ASCII architecture diagram                          │
│    - Specific route/NACL fixes                           │
└──────────────────────────────────────────────────────────┘
```

## Example Output

```
VPC ARCHITECTURE:
┌─────────────────────────────────────────────────┐
│  VPC: vpc-0abc123  10.0.0.0/16                  │
│                                                 │
│  ┌──────────────────┐  ┌──────────────────┐    │
│  │  Public Subnet   │  │  Private Subnet  │    │
│  │  10.0.1.0/24     │  │  10.0.2.0/24    │    │
│  │  [IGW route]     │  │  [NAT route]    │    │
│  └──────────────────┘  └──────────────────┘    │
└─────────────────────────────────────────────────┘

FINDING — HIGH: Public subnet 10.0.1.0/24 routes to IGW
but contains RDS instance rds-prod-01.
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
python main.py --output vpc-analysis.md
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
    "ec2:DescribeVpcs", "ec2:DescribeSubnets", "ec2:DescribeRouteTables",
    "ec2:DescribeInternetGateways", "ec2:DescribeNatGateways",
    "ec2:DescribeVpcPeeringConnections", "ec2:DescribeVpcEndpoints",
    "ec2:DescribeNetworkAcls"
  ],
  "Resource": "*"
}
```
