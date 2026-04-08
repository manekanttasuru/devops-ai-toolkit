# Example Output — State Analyzer

```
[*] Terraform State Analyzer

11:30:02 [INFO] Loaded state: terraform.tfstate (47 resources, 12 outputs)
11:30:02 [INFO] Analyzing resources...

# Terraform State Analysis Report
Generated: 2025-01-15 11:30 UTC
Analysis time: 3.1s

## Findings

[CRITICAL] aws_db_instance.main — SENSITIVE VALUE
  Attribute: password = "prod-db-p@ssw0rd!"
  → Remove from state: terraform state rm aws_db_instance.main

[CRITICAL] aws_iam_access_key.deploy — SENSITIVE VALUE
  Attribute: secret = "AKIAIOSFODNN7EXAMPLE"
  → Remove from state: terraform state rm aws_iam_access_key.deploy

[HIGH] aws_s3_bucket.assets — SENSITIVE ATTR NAME
  Attribute: encryption_key
  → Review and rotate if exposed

[MEDIUM] aws_lambda_function.processor — INCOMPLETE PROVISIONING
  7 null/empty attributes (threshold: 3)
  Possibly failed mid-apply. Consider: terraform apply -target=aws_lambda_function.processor

[MEDIUM] aws_instance.web — DUPLICATE NAME
  Name 'web-server' also used by: aws_alb.web, aws_security_group.web
  → Review naming convention

[INFO] aws_rds_cluster.main — AGE: 487 days
  Created: 2023-10-15. Consider reviewing for version upgrades.

[INFO] aws_cloudwatch_log_group.app — AGE: 312 days

## Sensitive Outputs (missing sensitive=true)

[HIGH] database_password — keyword match: 'password'
  Add: sensitive = true to this output block

[HIGH] api_secret_key — keyword match: 'secret'
  Add: sensitive = true to this output block

## Cleanup Plan

terraform state rm aws_db_instance.main
terraform state rm aws_iam_access_key.deploy

============================================================

  STATE ANALYSIS SUMMARY
  ────────────────────────────────────────
  Resources analyzed:   47
  Findings:             6
  Sensitive values:     2
  Duplicate names:      1
  Incomplete:           1
  Sensitive outputs:    2
  ────────────────────────────────────────
  CRITICAL    ██ 2
  HIGH        ██ 2
  MEDIUM      ██ 2
  INFO        ██ 2
```

## With `--filter aws_instance`

```
$ python main.py --state terraform.tfstate --filter aws_instance
11:31:00 [INFO] Filtering to resource type: aws_instance
11:31:00 [INFO] Analyzing 8 aws_instance resource(s)...

[MEDIUM] aws_instance.web — DUPLICATE NAME
  Name 'web-server' also used by other resource types
[INFO] aws_instance.api — AGE: 201 days
[INFO] aws_instance.worker — AGE: 45 days
```
