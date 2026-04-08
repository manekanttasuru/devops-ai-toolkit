# Example Output — Security Plan Reviewer

```
[*] Terraform Security Plan Reviewer

11:02:14 [INFO] Loaded plan from plan.txt (8432 chars)
11:02:14 [INFO] Parsing plan for security issues...
11:02:14 [INFO] Running AI security analysis on 5 finding(s)...

# Terraform Security Plan Review
Generated: 2025-01-15 11:02 UTC
Analysis time: 4.3s

## Pre-Detected Issues (5)
- [CRITICAL] HARDCODED_PASSWORD in `aws_db_instance.main`
- [CRITICAL] RDS_PUBLIC in `aws_db_instance.main`
- [HIGH] OPEN_CIDR_INGRESS in `aws_security_group.web`
- [HIGH] S3_NO_ENCRYPTION in `aws_s3_bucket (one or more)`
- [MEDIUM] DELETION_PROTECTION_OFF in `aws_db_instance.main`

## AI Security Analysis

SEVERITY: CRITICAL
RESOURCE: aws_db_instance.main
RISK: Database password is hardcoded in plain text in Terraform code.
     Anyone with repository access can read the production DB password.
HCL FIX:
  resource "aws_db_instance" "main" {
    password = var.db_password  # use variable, not literal
  }
  variable "db_password" {
    sensitive = true
  }

SEVERITY: CRITICAL
RESOURCE: aws_db_instance.main — publicly_accessible = true
RISK: RDS instance is internet-facing. Database port directly reachable from internet.
HCL FIX:
  publicly_accessible = false

============================================================

  SECURITY SCAN RESULTS
  ────────────────────────────────────────
  Total checks run:  22
  Issues found:      5
  Clean checks:      17
  Score:             77%
  ────────────────────────────────────────
  CRITICAL    ██ 2
  HIGH        ██ 2
  MEDIUM      █ 1
```

## JSON Output (`--format json`)

```json
{
  "findings": [
    {"type": "HARDCODED_PASSWORD", "severity": "CRITICAL", "resource": "aws_db_instance.main"},
    {"type": "RDS_PUBLIC", "severity": "CRITICAL", "resource": "aws_db_instance.main"}
  ],
  "total": 5
}
```
