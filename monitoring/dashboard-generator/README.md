# M1 — Grafana Dashboard Generator

Generates a complete, production-quality Grafana dashboard JSON using AI — with PromQL queries, alert thresholds, panel variables, and proper layouts. Validates required fields before saving. Optionally pushes directly to Grafana API.

## Architecture

```
┌──────────────────────────────────────────────────────────┐
│           Dashboard Generator                            │
│                                                          │
│  --service + --metrics + --datasource                    │
│       │                                                  │
│       ▼                                                  │
│  Groq LLaMA 3.3-70b ──► full Grafana dashboard JSON      │
│       │                                                  │
│       ▼                                                  │
│  validate_dashboard_json() ──► check panels/targets      │
│    fallback: build_template_dashboard() if AI fails      │
│       │                                                  │
│       ▼                                                  │
│  --preview ──► print panel titles without saving         │
│  --panels N ──► cap panel count                          │
│  --refresh ──► set dashboard refresh interval            │
│  --tags ──► custom dashboard tags                        │
│       │                                                  │
│       ▼                                                  │
│  Save JSON ──► push_to_grafana() if --push               │
└──────────────────────────────────────────────────────────┘
```

## Setup

```bash
cp config.example.env .env
pip install -r ../../shared/requirements.txt
```

## Usage

```bash
# Generate dashboard for a service
python main.py --service payment-service \
  --metrics "http_request_duration_seconds,http_requests_total,process_cpu_seconds_total"

# Preview panels without saving
python main.py --service api --metrics "latency_ms,error_rate" --preview

# Custom panels, refresh, and tags
python main.py --service backend --metrics "cpu,memory,latency" \
  --panels 6 --refresh 10s --tags "production,backend,sre"

# Push to Grafana
python main.py --service api --metrics "latency,errors" --push

# Save with custom filename
python main.py --service worker --metrics "queue_depth,processing_time" \
  --output worker_dashboard.json
```

## Flags

| Flag | Description |
|---|---|
| `--service` | Service name (required) |
| `--metrics` | Comma-separated PromQL metric names (required) |
| `--datasource` | Datasource type (default: `prometheus`) |
| `--panels` | Max panels to generate (default: `6`) |
| `--refresh` | Dashboard refresh interval (default: `30s`) |
| `--tags` | Comma-separated dashboard tags |
| `--preview` | Print panel titles without writing file |
| `--push` | Push to Grafana API (requires `GRAFANA_URL` and `GRAFANA_TOKEN`) |
| `--output` | Save dashboard JSON to file |

## Panel Type Selection

The template fallback selects visualization type by metric name keywords:

| Keyword | Panel type | Unit |
|---|---|---|
| `latency`, `duration`, `seconds` | timeseries | ms |
| `cpu`, `memory`, `percent` | gauge | % |
| `bytes`, `size` | timeseries | bytes |
| `rate`, `rps`, `requests` | timeseries | req/s |
| (other) | timeseries | short |

## What's New

- **`--panels` flag**: cap number of panels generated (default: 6)
- **`--refresh` flag**: set dashboard auto-refresh interval
- **`--tags` flag**: pass custom tags to dashboard
- **`--preview` mode**: print panel titles and PromQL without writing file
- **`validate_dashboard_json()`**: warns if AI output is missing panels, targets, or variables
- **Smarter template fallback**: auto-selects panel type and unit from metric name keywords
- **Three dashboard variables**: `environment`, `namespace`, `instance`
- **Execution time** shown at end
