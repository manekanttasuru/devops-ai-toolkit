# T1 — Terraform Security Plan Reviewer

Accepts a `terraform plan` output file (or runs `terraform plan` automatically) and uses AI to identify security misconfigurations with exact HCL fixes.

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│           Security Plan Reviewer                         │
│                                                          │
│  --plan plan.txt  OR  terraform plan -no-color           │
│       │                                                  │
│       ▼                                                  │
│  Pattern scanner:                                        │
│    - 0.0.0.0/0 cidr_blocks                              │
│    - publicly_accessible = true                          │
│    - storage_encrypted = false                           │
│    - Action: * (IAM wildcard)                            │
│    - acl = "public-read"                                 │
│    - protocol = "-1" (all traffic)                       │
│       │                                                  │
│       ▼                                                  │
│  Groq LLaMA 3.3-70b ──► CRITICAL/HIGH/MEDIUM/LOW        │
│                          + exact Terraform HCL fixes      │
└──────────────────────────────────────────────────────────┘
```

## Example Output

```
SEVERITY: CRITICAL
RESOURCE: aws_security_group.web.ingress
RISK: SSH port 22 is open to the entire internet (0.0.0.0/0).
      Any IP address can attempt to connect to your instances.
HCL FIX:
  ingress {
    from_port   = 22
    to_port     = 22
    protocol    = "tcp"
    cidr_blocks = ["10.0.0.0/8"]  # restrict to internal network
  }
```

## Setup

```bash
cp config.example.env .env
pip install -r ../../shared/requirements.txt
```

## Usage

```bash
# From a saved plan file
terraform plan -no-color > plan.txt
python main.py --plan plan.txt

# Auto-run terraform plan (requires terraform in PATH)
python main.py

# Save report
python main.py --plan plan.txt --output security-review.md
```

## Required Environment Variables

| Variable | Description |
|---|---|
| `GROQ_API_KEY` | Groq API key |
| `AWS_*` | AWS credentials (only if running plan automatically) |
