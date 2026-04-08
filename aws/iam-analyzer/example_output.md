# Example Output — IAM Analyzer

```
[*] AWS IAM Analyzer
09:44:12 [INFO] Authenticated as: arn:aws:iam::123456789012:user/audit-bot

  ✓  Fetching IAM users...
  Analyzing 12 user(s)...
  ✓  Fetching IAM roles...
  Analyzing 34 role(s)...

Total findings: 7 (sorted by risk score)

[score=10/10] USER: admin-legacy
  Issue: AdministratorAccess policy attached (*:*)

[score=9/10] USER: deploy-automation
  Issue: Inline/deploy-policy: uses NotAction — grants all actions EXCEPT listed

[score=8/10] USER: john.doe
  Issue: No MFA device enabled for console user

[score=8/10] USER: jane.smith
  Issue: No MFA device enabled for console user

[score=7/10] ROLE: data-pipeline-role
  Issue: Inline/s3-access: wildcard Resource with sensitive actions ['s3:GetObject', 's3:PutObject']

[score=6/10] USER: ci-bot
  Issue: Access key AKIAIOSFODNN7EXAMPLE is 127 days old (>90 day rotation policy)

[score=5/10] USER: old-service-account
  Issue: Credentials unused for 183 days

## AI Security Analysis

CRITICAL [score=10] — User: admin-legacy
  Risk: Full AWS admin access. Compromise = unrestricted control of entire account.
  Fix:
    aws iam detach-user-policy --user-name admin-legacy \
      --policy-arn arn:aws:iam::aws:policy/AdministratorAccess
    # Audit what admin-legacy actually needs and create a scoped policy

HIGH [score=9] — User: deploy-automation
  Risk: NotAction is often MORE permissive than Action: * because it grants
  everything except the listed actions. Review immediately.
  Fix: Replace NotAction with explicit Action list of only what's needed.
```
