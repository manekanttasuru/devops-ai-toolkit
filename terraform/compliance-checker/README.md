# T4 — Terraform Compliance Checker

Scans `.tf` files against CIS Benchmark, HIPAA, and SOC2 controls. Produces a per-framework score, flags failing controls with exact HCL remediation, and supports `--framework` filtering.

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│            Compliance Checker                            │
│                                                          │
│  validate_hcl_syntax() ──► brace-count pre-check         │
│  glob *.tf files in --dir                                │
│       │                                                  │
│       ▼                                                  │
│  Per framework (CIS / HIPAA / SOC2):                     │
│    pattern match against combined HCL text               │
│    CIS controls: CIS-2.1.1, CIS-3.1, CIS-4.1 ...        │
│    HIPAA articles: HIPAA-164.312.a.2.iv ...              │
│    SOC2 criteria: CC6.1, CC7.2, A1.2 ...                 │
│       │                                                  │
│       ▼                                                  │
│  --framework filter ──► scope to one framework           │
│  print_compliance_score() ──► % score + bar chart        │
│       │                                                  │
│       ▼                                                  │
│  Groq LLaMA 3.3-70b ──► HCL remediation per finding     │
│  Execution time + pass/fail counts per framework         │
└──────────────────────────────────────────────────────────┘
```

## Setup

```bash
cp config.example.env .env
pip install -r ../../shared/requirements.txt
```

## Usage

```bash
# Scan current directory (all frameworks)
python main.py

# Scan specific directory
python main.py --dir /path/to/terraform/modules

# Filter to one framework
python main.py --framework cis
python main.py --framework hipaa
python main.py --framework soc2

# Save report
python main.py --output compliance-report.md
python main.py --output compliance-report.html
```

## Flags

| Flag | Description |
|---|---|
| `--dir` | Directory containing `.tf` files (default: `.`) |
| `--framework` | Filter to `cis`, `hipaa`, or `soc2` |
| `--output` | Save report as `.md` or `.html` |

## Frameworks and Controls

### CIS Benchmark (15 controls)

| Control ID | Description | Severity |
|---|---|---|
| CIS-2.1.1 | S3 bucket logging enabled | HIGH |
| CIS-2.1.2 | S3 bucket versioning enabled | MEDIUM |
| CIS-2.3.1 | RDS storage encrypted | HIGH |
| CIS-3.1 | CloudTrail enabled in all regions | HIGH |
| CIS-3.2 | CloudTrail log file validation | MEDIUM |
| CIS-4.1 | No SSH open to 0.0.0.0/0 | CRITICAL |
| CIS-4.2 | No RDP open to 0.0.0.0/0 | CRITICAL |
| CIS-4.3 | VPC flow logs enabled | MEDIUM |

### HIPAA (11 controls)

| Control ID | Description |
|---|---|
| HIPAA-164.312.a.2.iv | Encryption at rest (RDS, S3, EBS) |
| HIPAA-164.312.e.2.ii | Encryption in transit |
| HIPAA-164.312.b | Audit controls / CloudTrail |
| HIPAA-164.308.a.4 | Access controls — no wildcard IAM |

### SOC2 (11 controls)

| Criteria | Description |
|---|---|
| CC6.1 | Logical access controls |
| CC6.6 | Network security groups |
| CC7.2 | Monitoring / CloudTrail |
| A1.2 | Backup and recovery |

## What's New

- **Full CIS control IDs**: `CIS-2.1.1` through `CIS-5.x` with severity ratings
- **HIPAA article references**: exact `HIPAA-164.312.x` citations
- **SOC2 Trust Service Criteria**: `CC6.1`, `CC7.2`, `A1.2` etc.
- **Per-framework scoring**: separate % scores for CIS, HIPAA, SOC2
- **`--framework` filter**: scope output to one standard
- **HCL syntax validation**: pre-check before scanning
- **Execution time** shown at end
