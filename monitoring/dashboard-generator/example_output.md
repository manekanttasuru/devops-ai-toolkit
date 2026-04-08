# Example Output — Dashboard Generator

```
[*] Grafana Dashboard Generator
11:00:01 [INFO] Service: payment-service | Metrics: 4 | Datasource: prometheus | Max panels: 6
11:00:01 [INFO] Generating dashboard with AI...
11:00:05 [INFO] Dashboard validation: all required fields present
11:00:05 [INFO] Dashboard 'payment-service Dashboard' | 4 panels | refresh: 30s
11:00:05 [INFO] Dashboard saved to payment_service_dashboard.json

[+] Done. Import: Grafana → Dashboards → Import → Upload JSON
    Execution time: 4.2s
```

## With `--preview`

```
$ python main.py --service payment-service \
    --metrics "http_request_duration_seconds,http_requests_total,process_cpu_seconds_total,db_connections" \
    --panels 6 --preview

[*] Grafana Dashboard Generator
11:01:00 [INFO] Generating dashboard with AI...

Dashboard: payment-service Dashboard
UID: payment-service-dashboard  |  Refresh: 30s
Tags: ['payment-service', 'ai-generated']

Panels (4):
  [timeseries  ] HTTP Request Duration Seconds
               PromQL: rate(http_request_duration_seconds_sum[5m]) / rate(http_request_dura
  [timeseries  ] HTTP Requests Total
               PromQL: rate(http_requests_total[5m])
  [gauge       ] Process CPU Seconds Total
               PromQL: rate(process_cpu_seconds_total[5m]) * 100
  [timeseries  ] Db Connections
               PromQL: db_connections

[preview mode — no file written]
```

## Generated JSON (excerpt)

```json
{
  "title": "payment-service Dashboard",
  "uid": "payment-service-dashboard",
  "refresh": "30s",
  "tags": ["payment-service", "ai-generated"],
  "panels": [
    {
      "id": 1,
      "title": "HTTP Request Duration P99",
      "type": "timeseries",
      "targets": [{"expr": "histogram_quantile(0.99, rate(http_request_duration_seconds_bucket[5m]))", "legendFormat": "p99 {{instance}}"}],
      "fieldConfig": {"defaults": {"unit": "ms", "thresholds": {"steps": [{"color": "green"}, {"color": "yellow", "value": 500}, {"color": "red", "value": 2000}]}}}
    }
  ],
  "templating": {
    "list": [
      {"name": "environment", "type": "custom"},
      {"name": "namespace", "type": "query"},
      {"name": "instance", "type": "query"}
    ]
  }
}
```

## With `--push`

```
$ python main.py --service api --metrics "latency,errors" --push
11:02:01 [INFO] Pushing to Grafana at http://grafana.internal...
11:02:02 [INFO] Dashboard pushed to Grafana: http://grafana.internal/d/api-dashboard
```

## With Custom Tags and Refresh

```
$ python main.py --service worker --metrics "queue_depth,processing_time" \
    --tags "production,worker,sre" --refresh 10s

11:03:00 [INFO] Dashboard 'worker Dashboard' | 2 panels | refresh: 10s
```
