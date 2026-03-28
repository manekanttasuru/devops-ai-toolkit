# M2 — Log Pattern Analyzer

Reads local log files or CloudWatch logs, processes them in 200-line batches, extracts recurring error patterns across all batches, and produces a ranked pattern report with root cause suggestions.

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│              Log Pattern Analyzer                        │
│                                                          │
│  --file app.log  OR  --cloudwatch-group /ecs/my-svc      │
│       │                                                  │
│       ▼                                                  │
│  Chunk into 200-line batches                             │
│       │                                                  │
│       ▼                                                  │
│  Per batch: Groq LLaMA 3.3-70b ──► pattern extraction   │
│    "PATTERN | COUNT | CATEGORY | ROOT_CAUSE"            │
│       │                                                  │
│       ▼                                                  │
│  Consolidation pass: merge similar patterns,             │
│  rank by frequency and severity                          │
│       │                                                  │
│       ▼                                                  │
│  Final ranked report with investigation steps            │
└──────────────────────────────────────────────────────────┘
```

## Example Output

```
## Pattern Analysis

PATTERN 1 — HIGH (estimated 847 occurrences)
Name: Database Connection Timeout
Root Cause: Connection pool exhausted, likely due to slow queries or connection leak
Sample: "ERROR: could not connect to server: Connection refused (0.0.0.0:5432)"
Investigate:
  1. Check RDS CloudWatch: DatabaseConnections metric
  2. Run: SHOW processlist; on the database
  3. Check for long-running queries: SELECT * FROM pg_stat_activity WHERE state='active'

PATTERN 2 — MEDIUM (estimated 234 occurrences)
Name: Cache Miss Storm
...
```

## Setup

```bash
cp config.example.env .env
pip install -r ../../shared/requirements.txt
```

## Usage

```bash
# Local log file
python main.py --file /var/log/app/application.log

# CloudWatch (last 24 hours)
python main.py --cloudwatch-group /ecs/payment-service --hours 24

# Save report
python main.py --file app.log --output pattern-report.md
```

## Required Environment Variables

| Variable | Description |
|---|---|
| `GROQ_API_KEY` | Groq API key |
| `AWS_REGION` | AWS region (CloudWatch only) |
| `AWS_ACCESS_KEY_ID` | AWS credentials (CloudWatch only) |
| `AWS_SECRET_ACCESS_KEY` | AWS credentials (CloudWatch only) |
