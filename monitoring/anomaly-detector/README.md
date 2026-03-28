# M4 — Anomaly Detector

Fetches metrics from Prometheus, CloudWatch, or a custom JSON file. Calculates baseline (hours 24–48 ago) vs recent (last 6 hours) using standard deviation. Flags metrics with >2σ deviation and uses AI to explain urgency.

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│                Anomaly Detector                          │
│                                                          │
│  --source prometheus ──► query Prometheus API            │
│  --source cloudwatch ──► boto3 CloudWatch metrics        │
│  --source custom ──────► read JSON metrics file          │
│       │                                                  │
│       ▼                                                  │
│  For each metric:                                        │
│    baseline = hours [24h ago → 6h ago]                   │
│    recent   = hours [6h ago → now]                       │
│    z_score  = |recent_mean - baseline_mean| / baseline_σ │
│    flag if z_score >= 2.0                                │
│       │                                                  │
│       ▼                                                  │
│  Groq LLaMA 3.3-70b ──► WATCH / INVESTIGATE / ACT NOW   │
└──────────────────────────────────────────────────────────┘
```

## Custom Metrics File Format

```json
{
  "http_request_duration_p99": {
    "baseline": [0.12, 0.13, 0.11, 0.14, 0.12],
    "recent": [0.45, 0.52, 0.48, 0.61]
  },
  "error_rate": {
    "baseline": [0.001, 0.002, 0.001],
    "recent": [0.087, 0.091]
  }
}
```

## Example Output

```
Anomalies detected: 2

- http_request_duration_p99: increased by 280% (z-score: 4.2)
- error_rate: increased by 4250% (z-score: 8.7)

AI ANALYSIS:
error_rate — ACT NOW
  What: Error rate jumped from 0.1% to 8.7% in the last 6 hours.
  This is a strong leading indicator of service degradation or a broken deploy.
  Investigate: Check recent deployments and database connection pool health.
```

## Setup

```bash
cp config.example.env .env
pip install -r ../../shared/requirements.txt
```

## Usage

```bash
# Custom metrics file
python main.py --source custom --metrics-file metrics.json

# Prometheus
python main.py --source prometheus --metrics "http_request_duration_seconds,up"

# CloudWatch
python main.py --source cloudwatch --hours 48

# Save report
python main.py --source custom --metrics-file metrics.json --output anomaly-report.md
```
