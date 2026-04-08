# A4 — AWS Unused Resource Hunter

Scans for stopped EC2, unattached EBS, idle RDS, empty load balancers, and unused EIPs. Flags untagged resources, prints a total waste summary, and exports findings as CSV.

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│              Unused Resource Hunter                      │
│                                                          │
│  validate_credentials() + [spinner] per scan type        │
│       │                                                  │
│       ▼                                                  │
│  Per resource:                                           │
│    - Check missing tags: Name / Environment / Owner      │
│    - Apply --min-age filter (default: 7 days)            │
│    - Estimate monthly cost                               │
│    - Generate safe deletion command                      │
│       │                                                  │
│       ▼                                                  │
│  Sort by est_monthly_cost desc                           │
│  Print: TOTAL ESTIMATED MONTHLY WASTE: $X.XX            │
│       │                                                  │
│       ▼                                                  │
│  Groq LLaMA 3.3-70b ──► prioritized cleanup plan        │
│  Optional: --export findings.csv                         │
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
python main.py --min-age 30
python main.py --profile prod-readonly --region eu-west-1
python main.py --export findings.csv
python main.py --output cleanup-report.md
python main.py --export findings.csv --output report.md
```

## Flags

| Flag | Description |
|---|---|
| `--min-age N` | Only flag resources older than N days (default: 7) |
| `--export FILE` | Export findings to CSV |
| `--profile` | AWS named profile |
| `--region` | AWS region override |
| `--output` | Save report as `.md` or `.html` |

## CSV Export Format

```
type,id,name,detail,est_monthly_cost,missing_tags,delete_cmd
EBS_UNATTACHED,vol-0abc123,data-backup,200 GB gp2,20.00,Environment Owner,aws ec2 delete-volume ...
```

## IAM Permissions Required

```json
{
  "Action": ["ec2:DescribeInstances","ec2:DescribeVolumes","ec2:DescribeAddresses",
             "elasticloadbalancing:DescribeLoadBalancers",
             "elasticloadbalancing:DescribeTargetGroups",
             "elasticloadbalancing:DescribeTargetHealth",
             "rds:DescribeDBInstances","cloudwatch:GetMetricStatistics"],
  "Resource": "*"
}
```

## What's New

- **Untagged resource detection**: flags missing Name/Environment/Owner tags
- **Total waste summary**: `TOTAL ESTIMATED MONTHLY WASTE: $X.XX` at end
- **`--min-age` flag**: skip recently created resources
- **Safe deletion commands**: exact CLI per resource type with snapshot-first for RDS
- **`--export` flag**: save findings as CSV for ticketing/spreadsheets
- **`--profile` flag**, credential validation at startup, progress spinners
