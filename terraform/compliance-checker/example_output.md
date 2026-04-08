# Example Output — Compliance Checker

```
[*] Terraform Compliance Checker

11:45:00 [INFO] Scanning directory: /terraform/modules (12 .tf files)
11:45:00 [INFO] HCL syntax pre-check: OK
11:45:00 [INFO] Running CIS checks (15 controls)...
11:45:00 [INFO] Running HIPAA checks (11 controls)...
11:45:00 [INFO] Running SOC2 checks (11 controls)...
11:45:01 [INFO] Running AI remediation on 9 failing control(s)...

# Terraform Compliance Report
Generated: 2025-01-15 11:45 UTC
Analysis time: 5.2s

## CIS AWS Foundations Benchmark

[PASS] CIS-2.1.2  S3 versioning enabled
[PASS] CIS-2.3.1  RDS storage_encrypted = true
[PASS] CIS-4.1    No SSH (port 22) open to 0.0.0.0/0
[FAIL] CIS-2.1.1  S3 bucket logging not enabled          [HIGH]
[FAIL] CIS-3.1    No aws_cloudtrail resource found        [HIGH]
[FAIL] CIS-3.2    CloudTrail log validation not enabled   [MEDIUM]
[FAIL] CIS-4.2    RDP port 3389 open to 0.0.0.0/0        [CRITICAL]
[FAIL] CIS-4.3    VPC flow logs not enabled               [MEDIUM]

CIS Score: 3/8 (38%) ████░░░░░░░░░░░░░░░░

## HIPAA

[PASS] HIPAA-164.312.a.2.iv  RDS storage_encrypted present
[PASS] HIPAA-164.308.a.4     No wildcard IAM Action found
[FAIL] HIPAA-164.312.e.2.ii  ALB not enforcing HTTPS       [HIGH]
[FAIL] HIPAA-164.312.b       No CloudTrail audit logging   [HIGH]
[FAIL] HIPAA-164.308.a.3     No MFA policy resource        [HIGH]

HIPAA Score: 2/5 (40%) ████░░░░░░░░░░░░░░░░

## SOC2

[PASS] CC6.1  IAM roles with limited actions
[PASS] CC6.6  Security groups exist
[FAIL] CC7.2  No CloudTrail / monitoring                  [HIGH]
[FAIL] A1.2   No aws_backup resource found                [MEDIUM]

SOC2 Score: 2/4 (50%) ██████░░░░░░░░░░░░░░

## AI Remediation

CIS-4.2 / RDP open to internet
  SEVERITY: CRITICAL
  RESOURCE: aws_security_group.windows_bastion
  RISK: RDP (3389) accessible from 0.0.0.0/0 — brute force exposure.
  HCL FIX:
    ingress {
      from_port   = 3389
      to_port     = 3389
      protocol    = "tcp"
      cidr_blocks = ["10.0.0.0/8"]  # restrict to internal CIDR
    }

CIS-3.1 / No CloudTrail
  SEVERITY: HIGH
  RISK: No audit trail for API calls. Required by CIS, HIPAA, SOC2.
  HCL FIX:
    resource "aws_cloudtrail" "main" {
      name                          = "main-trail"
      s3_bucket_name                = aws_s3_bucket.cloudtrail.id
      include_global_service_events = true
      is_multi_region_trail         = true
      enable_log_file_validation    = true
    }

HIPAA-164.312.e.2.ii / ALB not enforcing HTTPS
  SEVERITY: HIGH
  RISK: HTTP traffic allowed — PHI may be transmitted in plaintext.
  HCL FIX:
    resource "aws_alb_listener" "http_redirect" {
      load_balancer_arn = aws_alb.main.arn
      port              = "80"
      protocol          = "HTTP"
      default_action {
        type = "redirect"
        redirect { protocol = "HTTPS"; status_code = "HTTP_301" }
      }
    }

============================================================

  COMPLIANCE SUMMARY
  ────────────────────────────────────────
  CIS:    3/8  controls passing  (38%)
  HIPAA:  2/5  controls passing  (40%)
  SOC2:   2/4  controls passing  (50%)
  ────────────────────────────────────────
  Overall: 7/17 (41%)
  ────────────────────────────────────────
  CRITICAL    █ 1
  HIGH        █████ 5
  MEDIUM      ███ 3
  Execution time: 5.2s
```

## With `--framework cis`

```
$ python main.py --framework cis
11:46:00 [INFO] Framework filter: CIS only

CIS Score: 3/8 (38%)

[FAIL] CIS-4.2  RDP open to 0.0.0.0/0  [CRITICAL]
[FAIL] CIS-3.1  No CloudTrail          [HIGH]
...
```
