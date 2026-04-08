# Example Output — Drift Detector

```
[*] Terraform Drift Detector

11:15:03 [INFO] Running terraform plan -refresh=true...
11:15:18 [INFO] Classifying drifted resources...
11:15:18 [INFO] Running AI drift analysis on 3 resource(s)...

Drifted Resources:
  [CONCERNING] aws_security_group.web — updated [SECURITY]
    → investigate first: terraform plan -target='aws_security_group.web' -no-color | head -60
    Detected: 2025-01-15T11:15:18Z

  [INTENTIONAL] aws_instance.api — updated
    → terraform apply: terraform apply -target='aws_instance.api' -auto-approve
    Detected: 2025-01-15T11:15:18Z

  [CONCERNING] aws_iam_role_policy.deploy — updated [SECURITY]
    → investigate first: terraform plan -target='aws_iam_role_policy.deploy' -no-color | head -60
    Detected: 2025-01-15T11:15:18Z

## AI Analysis

aws_security_group.web — CONCERNING
  What: Port 443 CIDR changed from 10.0.0.0/8 to 0.0.0.0/0
  Risk: CRITICAL — HTTPS now open to internet. Possible unauthorized manual change.
  Check CloudTrail for who made this change:
    aws cloudtrail lookup-events --lookup-attributes AttributeKey=ResourceName,AttributeValue=sg-0abc123
  Revert:
    terraform apply -target=aws_security_group.web

aws_iam_role_policy.deploy — CONCERNING
  What: IAM policy Action list expanded to include iam:PassRole
  Risk: HIGH — iam:PassRole can enable privilege escalation.
  Investigate before applying.

  DRIFT SUMMARY
  ────────────────────────────────────────
  Total drifted resources:  3
  Need immediate attention: 2
  ────────────────────────────────────────
  CONCERNING      ██ 2
  INTENTIONAL     █ 1
```

## With `--ignore-tags`

```
$ python main.py --ignore-tags
11:16:01 [INFO] Classifying drifted resources (ignoring tag-only drift)...
[OK] No significant drift found (tag changes ignored).
```
