# Example Output — Anomaly Detector

```
[*] Anomaly Detector | Source: custom | Lookback: 24h | Threshold: 2.0σ

11:30:00 [INFO] Fetching metrics from custom...
11:30:00 [INFO] Loaded 5 metric(s)
11:30:00 [INFO] Computing baselines and detecting anomalies (threshold: 2.0σ)...
11:30:00 [INFO] Found 3 anomaly/anomalies (>2.0σ deviation)
11:30:00 [INFO] Running AI analysis...

Anomalies detected:
  [ACT NOW] http_latency_ms
    Increased 183.3% (z=4.82) — baseline: 120.4, recent: 341.2
    Trend: ▃▄▅▆▇█▇█▇█
  [INVESTIGATE] db_connections
    Increased 89.5% (z=3.11) — baseline: 47.2, recent: 89.5
    Trend: ▂▃▃▄▅▆▇▇█▇
  [WATCH] memory_percent
    Increased 22.4% (z=2.03) — baseline: 61.8, recent: 75.7
    Trend: ▄▄▅▅▅▆▆▆▇▇

============================================================
## AI Analysis

[ACT NOW] http_latency_ms
  What: Response time jumped from ~120ms to ~341ms — nearly 3x normal.
  Why it matters: Users are experiencing significant slowdowns; at this rate
                  the P99 SLO (500ms) will be breached within minutes.
  Investigate:
    1. Check DB query times: SELECT * FROM pg_stat_activity WHERE duration > 1s;
    2. Review recent deployments: kubectl rollout history deployment/api
    3. Check downstream dependencies: curl -w "%{time_total}" https://api.stripe.com/health

[INVESTIGATE] db_connections
  What: Active DB connections nearly doubled from baseline.
  Why it matters: Connection pool exhaustion (usually at ~100) causes cascading timeouts.
  Investigate:
    1. Check pool utilization: SHOW max_connections; SELECT count(*) FROM pg_stat_activity;
    2. Look for connection leaks in recent code changes
    3. Consider PgBouncer if not already in use

[WATCH] memory_percent
  What: Memory usage crept up from 62% to 76% — within normal range but trending up.
  Why it matters: If trend continues, may hit 90% alert threshold within ~2 hours.
  Investigate:
    1. Monitor: watch -n 5 free -h
    2. Check for memory leaks if this is a new deployment

    Execution time: 3.8s
```

## With `--threshold 3.0 --top 2`

```
$ python main.py --source custom --metrics-file metrics.json --threshold 3.0 --top 2

[*] Anomaly Detector | Source: custom | Lookback: 24h | Threshold: 3.0σ

11:31:00 [INFO] Found 2 anomaly/anomalies (>3.0σ deviation)
11:31:00 [INFO] Showing top 2 anomalies

Anomalies detected:
  [ACT NOW] http_latency_ms
    Increased 183.3% (z=4.82) — baseline: 120.4, recent: 341.2
    Trend: ▃▄▅▆▇█▇█▇█
  [INVESTIGATE] db_connections
    Increased 89.5% (z=3.11) — baseline: 47.2, recent: 89.5
    Trend: ▂▃▃▄▅▆▇▇█▇
```

## No Anomalies Found

```
$ python main.py --source custom --metrics-file metrics.json --threshold 3.0

11:32:00 [INFO] Found 0 anomaly/anomalies (>3.0σ deviation)
[OK] No significant anomalies detected.
```

## Custom Metrics JSON Input

```json
{
  "http_latency_ms": {
    "baseline": [118, 121, 122, 119, 120, 123, 118, 122],
    "recent":   [280, 320, 380, 341, 350, 310, 360, 341]
  },
  "db_connections": {
    "baseline": [45, 48, 47, 46, 49, 47, 48, 46],
    "recent":   [88, 92, 87, 91, 89, 93, 90, 88]
  }
}
```
