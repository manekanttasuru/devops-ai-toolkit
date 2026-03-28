# T4 — Terraform Compliance Checker

Reads all `.tf` files recursively and maps resources against CIS, HIPAA, or SOC2 compliance controls. AI assesses each control as PASS/FAIL/PARTIAL with exact remediation Terraform blocks.

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│            Compliance Checker                            │
│                                                          │
│  Glob *.tf (recursive) ──► concatenate all TF code       │
│       │                                                  │
│       ▼                                                  │
│  Pattern pre-check against framework controls:           │
│    CIS: encryption, logging, network exposure            │
│    HIPAA: audit, encryption at rest/transit, access      │
│    SOC2: availability, confidentiality, monitoring        │
│       │                                                  │
│       ▼                                                  │
│  Groq LLaMA 3.3-70b ──► PASS/FAIL/PARTIAL per control   │
│                          + remediation HCL blocks         │
└──────────────────────────────────────────────────────────┘
```

## Example Output

```
# Terraform Compliance Check — CIS AWS Foundations Benchmark

Pattern Pre-Check (5/9 controls likely passing):
✓ [CIS-2.1] S3 encryption enabled
✗ [CIS-3.1] CloudTrail enabled
✗ [CIS-5.1] VPC flow logs enabled

AI ANALYSIS:
[CIS-3.1] FAIL — CloudTrail
  No aws_cloudtrail resource found in any .tf file.
  Fix:
    resource "aws_cloudtrail" "main" {
      name                          = "main-trail"
      s3_bucket_name                = aws_s3_bucket.cloudtrail.id
      include_global_service_events = true
      is_multi_region_trail         = true
      enable_log_file_validation    = true
    }

Compliance Score: 5/9 controls passing
```

## Setup

```bash
cp config.example.env .env
pip install -r ../../shared/requirements.txt
```

## Usage

```bash
# Check current directory against CIS (default)
python main.py

# HIPAA check
python main.py --framework hipaa --dir /path/to/terraform/

# SOC2 check with report
python main.py --framework soc2 --output compliance-report.md
```

## Required Environment Variables

| Variable | Description |
|---|---|
| `GROQ_API_KEY` | Groq API key |
