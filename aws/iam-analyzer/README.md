# A1 — AWS IAM Analyzer

Lists all IAM users, roles, and policies. Detects admin access, missing MFA, old access keys, NotAction/NotResource patterns, and produces risk-scored findings sorted 10→1.

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│                   IAM Analyzer                           │
│                                                          │
│  validate_credentials() ──► STS get_caller_identity      │
│  [spinner] list_users / list_roles                       │
│       │                                                  │
│       ▼                                                  │
│  Per user:                                               │
│    list_mfa_devices ──► no MFA = score 8                 │
│    list_access_keys ──► age >90d = score 6               │
│    list_attached_*_policies ──► AdminAccess = score 10   │
│    get_*_policy ──► NotAction/NotResource = score 9      │
│       │                                                  │
│       ▼                                                  │
│  Sort findings by risk_score desc (10 → 1)               │
│  Groq LLaMA 3.3-70b ──► ranked analysis + exact fixes   │
└──────────────────────────────────────────────────────────┘
```

## Setup

```bash
cp config.example.env .env
pip install -r ../../shared/requirements.txt
```

## Usage

```bash
# Full account scan
python main.py

# Scope to specific entities
python main.py --user john.doe
python main.py --role ci-deploy-role

# Named AWS profile
python main.py --profile prod-readonly

# Different region
python main.py --region eu-west-1

# Save report
python main.py --output iam-audit.md
```

## Flags

| Flag | Description |
|---|---|
| `--user` | Analyze only this IAM username |
| `--role` | Analyze only this IAM role name |
| `--profile` | AWS named profile (e.g. from `~/.aws/credentials`) |
| `--region` | AWS region override (fallback: `AWS_REGION` env) |
| `--output` | Save report as `.md` or `.html` |

## Risk Score Reference

| Score | Meaning |
|---|---|
| 10 | AdministratorAccess / `*:*` |
| 9 | NotAction / NotResource / wildcard Action |
| 8 | No MFA / Principal: * in trust |
| 7 | Wildcard Resource with sensitive actions |
| 6 | Access key >90 days old |
| 5 | Credentials unused >90 days |

## IAM Permissions Required

```json
{
  "Action": ["iam:ListUsers","iam:ListRoles","iam:ListMFADevices",
             "iam:ListAccessKeys","iam:ListAttachedUserPolicies",
             "iam:ListAttachedRolePolicies","iam:ListUserPolicies",
             "iam:ListRolePolicies","iam:GetUserPolicy","iam:GetRolePolicy"],
  "Resource": "*"
}
```

## What's New

- **MFA detection**: flags users with no MFA device enabled (score 8)
- **Access key age check**: flags keys older than 90 days (score 6)
- **NotAction/NotResource detection**: often more dangerous than wildcards
- **Risk score 1–10** per finding, sorted descending
- **`--user` / `--role` flags** to scope to a single entity
- **`--profile` flag** for named AWS profiles
- **Credential validation at startup** with helpful error messages
- **Progress spinner** while fetching data
