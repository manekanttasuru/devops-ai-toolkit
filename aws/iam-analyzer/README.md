# A1 — AWS IAM Analyzer

Lists all IAM users, roles, and policies. Identifies admin access, wildcard permissions, unused credentials (>90 days), and overly broad trust policies. Produces AI-ranked security findings.

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│                   IAM Analyzer                           │
│                                                          │
│  boto3 IAM ──► list_users, list_roles, list_policies     │
│       │                                                  │
│       ▼                                                  │
│  For each entity:                                        │
│    list_attached_*_policies ──► managed policy names     │
│    list_*_policies ──► inline policy names               │
│    get_*_policy ──► full policy document                 │
│       │                                                  │
│       ▼                                                  │
│  Danger detection:                                       │
│    - AdministratorAccess attached                        │
│    - Action: * or Resource: * in inline policies         │
│    - Principal: * in trust policy                        │
│    - PasswordLastUsed > 90 days                          │
│       │                                                  │
│       ▼                                                  │
│  Groq LLaMA 3.3-70b ──► CRITICAL/HIGH/MEDIUM/LOW ranked │
│                          findings + exact IAM fixes       │
└──────────────────────────────────────────────────────────┘
```

## Example Output

```
FINDING 1 — CRITICAL
Entity: User/john.doe
Permission: AdministratorAccess managed policy
Risk: Full AWS admin access. If credentials are compromised,
      attacker gains unrestricted control of entire AWS account.
Fix:
  aws iam detach-user-policy --user-name john.doe \
    --policy-arn arn:aws:iam::aws:policy/AdministratorAccess
  # Apply least-privilege policy instead

FINDING 2 — HIGH
Entity: User/deploy-bot
Risk: Credentials not used in 127 days. Should be rotated or deleted.
Fix:
  aws iam delete-access-key --user-name deploy-bot --access-key-id AKIA...
```

## Setup

```bash
cp config.example.env .env
pip install -r ../../shared/requirements.txt
```

## Usage

```bash
python main.py
python main.py --output iam-audit.md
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
    "iam:ListUsers", "iam:ListRoles", "iam:ListPolicies",
    "iam:ListAttachedUserPolicies", "iam:ListAttachedRolePolicies",
    "iam:ListUserPolicies", "iam:ListRolePolicies",
    "iam:GetUserPolicy", "iam:GetRolePolicy", "iam:GetPolicy",
    "iam:GetPolicyVersion"
  ],
  "Resource": "*"
}
```
