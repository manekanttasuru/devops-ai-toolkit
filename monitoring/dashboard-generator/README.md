# M1 — Grafana Dashboard Generator

Generates a complete, production-quality Grafana dashboard JSON using AI — with PromQL queries, alert thresholds, panel variables, and proper layouts. Optionally pushes directly to Grafana API.

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│            Dashboard Generator                           │
│                                                          │
│  --service name --metrics m1,m2,m3                       │
│       │                                                  │
│       ▼                                                  │
│  Groq LLaMA 3.3-70b:                                    │
│    - Generate Grafana JSON                               │
│    - Select panel type per metric                        │
│    - Write PromQL queries                                │
│    - Add alert thresholds                                │
│    - Add template variables                              │
│       │                                                  │
│       ▼                                                  │
│  Parse + validate JSON ──► save to file                  │
│       │                                                  │
│       ▼                (optional --push)                 │
│  Grafana API ──► POST /api/dashboards/db                 │
└──────────────────────────────────────────────────────────┘
```

## Example Usage

```bash
# Generate dashboard for payment service
python main.py \
  --service payment-service \
  --metrics http_request_duration_seconds,http_requests_total,process_cpu_seconds_total

# Generate and push to Grafana
python main.py \
  --service api-gateway \
  --metrics request_rate,error_rate,p99_latency,active_connections \
  --push
```

## Example Output

```
[*] Grafana Dashboard Generator
[*] Service: payment-service | Metrics: 3 | Datasource: prometheus

[1/2] Generating dashboard with AI...
      Dashboard 'payment-service Dashboard' generated
      Panels: 3
[2/2] Saving dashboard to payment_service_dashboard.json...
[+] Dashboard saved to payment_service_dashboard.json

[+] Done. Import the JSON file in Grafana: Dashboards → Import → Upload JSON file
```

## Setup

```bash
cp config.example.env .env
pip install -r ../../shared/requirements.txt
```

## Required Environment Variables

| Variable | Description |
|---|---|
| `GROQ_API_KEY` | Groq API key |
| `GRAFANA_URL` | Grafana base URL (optional, for --push) |
| `GRAFANA_TOKEN` | Grafana service account token (optional, for --push) |
