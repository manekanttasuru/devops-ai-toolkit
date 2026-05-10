# M4 — Anomaly Detector

Fetches metrics from Prometheus, CloudWatch, or a custom JSON file. Calculates baseline vs recent using standard deviation. Flags metrics above a configurable z-score threshold with ASCII sparklines, color-coded urgency, and AI-powered investigation steps.

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│           Anomaly Detector                               │
│                                                          │
│  --source prometheus/cloudwatch/custom                   │
│  --threshold ──► z-score cutoff (default: 2.0)          │
│       │                                                  │
│       ▼                                                  │
│  validate_prometheus_url() ──► warn if unreachable       │
│  fetch metrics ──► baseline (hours 24–48h) + recent (6h) │
│       │                                                  │
│       ▼                                                  │
│  detect_anomalies():                                     │
│    z_score = |recent_mean - baseline_mean| / std_dev     │
│    sparkline() ──► ASCII trend of recent values          │
│  --top N ──► show only top N by z-score                  │
│       │                                                  │
│       ▼                                                  │
│  Color output: RED=ACT NOW, YELLOW=INVESTIGATE, GREEN=WATCH│
│  Groq LLaMA 3.3-70b ──► urgency + investigation steps   │
└──────────────────────────────────────────────────────────┘
```

## Setup

```bash
cp config.example.env .env
pip install -r ../../shared/requirements.txt
```

## Usage

```bash
# Custom metrics JSON file
python main.py --source custom --metrics-file metrics.json

# Custom threshold (stricter: 3σ)
python main.py --source custom --metrics-file metrics.json --threshold 3.0

# Top 5 anomalies only
python main.py --source custom --metrics-file metrics.json --top 5

# Prometheus
python main.py --source prometheus \
  --metrics "http_request_duration_seconds,process_cpu_seconds_total" \
  --hours 48

# CloudWatch
python main.py --source cloudwatch --hours 24

# Save report
python main.py --source custom --metrics-file metrics.json --output anomaly-report.md
```

## Custom Metrics JSON Format

```json
{
  "http_latency_ms": {
    "baseline": [120, 118, 122, 119, 121],
    "recent":   [340, 380, 420, 310, 390]
  },
  "error_rate": {
    "baseline": [0.01, 0.02, 0.01, 0.015],
    "recent":   [0.08, 0.12, 0.09, 0.11]
  }
}
```

## Flags

| Flag | Description |
|---|---|
| `--source` | `prometheus`, `cloudwatch`, or `custom` (default: `custom`) |
| `--metrics` | Prometheus PromQL queries (comma-separated) |
| `--metrics-file` | Custom metrics JSON file |
| `--hours` | Baseline lookback hours (default: `24`) |
| `--threshold` | Z-score threshold to flag anomaly (default: `2.0`) |
| `--top` | Limit to top N anomalies by z-score |
| `--output` | Save report as `.md` or `.html` |

## Urgency Levels

| Urgency | Meaning | Color |
|---|---|---|
| ACT NOW | Immediate action required | RED |
| INVESTIGATE | Look into this within the hour | YELLOW |
| WATCH | Monitor but no action yet | GREEN |

## What's New

- **`--threshold` flag**: configurable z-score cutoff (default: 2.0)
- **`--top N` flag**: show only top N anomalies by severity
- **ASCII sparklines**: trend visualization of recent metric values
- **Color-coded urgency**: RED=ACT NOW, YELLOW=INVESTIGATE, GREEN=WATCH
- **`validate_prometheus_url()`**: checks reachability at startup
- **Execution time** shown at end
