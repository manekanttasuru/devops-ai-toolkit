# M2 — Log Pattern Analyzer

Reads local log files or CloudWatch logs, processes them in 200-line batches, extracts recurring error patterns across all batches, deduplicates by pattern name, and produces a ranked, severity-colored pattern report.

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│           Log Pattern Analyzer                           │
│                                                          │
│  --file OR --cloudwatch-group                            │
│  --tail N ──► limit to last N lines                      │
│       │                                                  │
│       ▼                                                  │
│  Split into 200-line batches (cap: 20 batches)           │
│       │                                                  │
│       ▼                                                  │
│  Per batch:                                              │
│    Groq LLaMA 3.3-70b ──► PATTERN | COUNT | CAT | SEV   │
│    deduplication ──► skip seen pattern names             │
│       │                                                  │
│       ▼                                                  │
│  Consolidate all batches ──► merged + ranked report      │
│  --min-severity ──► filter below threshold               │
│  Color-coded output: RED=CRITICAL, YELLOW=HIGH           │
│  Severity bar chart summary                              │
└──────────────────────────────────────────────────────────┘
```

## Setup

```bash
cp config.example.env .env
pip install -r ../../shared/requirements.txt
```

## Usage

```bash
# Analyze local log file
python main.py --file /var/log/app/error.log

# Only last 1000 lines
python main.py --file app.log --tail 1000

# Filter to HIGH and above
python main.py --file app.log --min-severity HIGH

# CloudWatch
python main.py --cloudwatch-group /aws/lambda/my-function --hours 6

# Save report
python main.py --file app.log --output log-report.md
```

## Flags

| Flag | Description |
|---|---|
| `--file` | Path to local log file |
| `--cloudwatch-group` | CloudWatch log group name |
| `--hours` | Lookback hours for CloudWatch (default: `24`) |
| `--tail` | Only analyze last N lines of log file |
| `--min-severity` | Show only `CRITICAL` / `HIGH` / `MEDIUM` / `LOW` and above |
| `--output` | Save report as `.md` or `.html` |

## Pattern Format

Each batch produces patterns in the format:
```
PATTERN_NAME | COUNT | CATEGORY | SEVERITY | ROOT_CAUSE_HINT
```

The consolidation step merges similar patterns and produces:
```
[SEVERITY] PATTERN_NAME
  Frequency: X occurrences
  Root cause: ...
  Investigate: ...
  Example: ...
```

## What's New

- **Severity field per pattern**: `CRITICAL / HIGH / MEDIUM / LOW` in batch prompts
- **`--min-severity` flag**: filter output below threshold
- **Pattern deduplication**: skip already-seen pattern names across batches
- **`--tail N` flag**: limit analysis to last N lines of a file
- **Color-coded output**: RED=CRITICAL, YELLOW=HIGH, CYAN=MEDIUM
- **Severity bar chart** at end of output
- **Execution time** shown at end
