"""
M1 — Grafana Dashboard Generator
Generates complete valid Grafana dashboard JSON using AI,
with PromQL queries, alert thresholds, and panel variables.
Optionally pushes to Grafana API.
"""

import argparse
import json
import logging
import os
import sys
import time
from datetime import datetime
from pathlib import Path

import requests
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from shared.llm_client import ask_groq

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s",
                    datefmt="%H:%M:%S")
log = logging.getLogger(__name__)

RED = "\033[91m"
YELLOW = "\033[93m"
GREEN = "\033[92m"
CYAN = "\033[96m"
RESET = "\033[0m"

SYSTEM_PROMPT = """You are a senior Grafana and observability engineer.
Generate a complete, production-quality Grafana dashboard JSON for the specified service and metrics.

Requirements:
1. Valid Grafana dashboard JSON (version 8+ compatible)
2. One panel per metric with appropriate visualization:
   - Latency/duration → time series graph with ms unit
   - Error rate/percentage → stat panel + graph with % unit
   - Throughput/RPS → time series graph with req/s unit
   - CPU/memory → gauge + time series with % or bytes unit
   - Counts → stat panel
3. PromQL query for each panel (use metric name from input)
4. Alert thresholds where appropriate (warning=yellow, critical=red)
5. Dashboard variables for: environment, namespace, instance
6. Proper panel titles, units (ms, %, req/s, bytes, etc.)
7. Grid layout (12-column grid)
8. Tags list matching input tags

Return ONLY valid JSON. No explanation text outside the JSON.
The JSON must start with { and end with }.
"""


def validate_dashboard_json(dashboard: dict, expected_metrics: list) -> list:
    """Check that AI-generated dashboard has required fields. Returns list of warnings."""
    warnings = []

    if "title" not in dashboard:
        warnings.append("Missing 'title' field")
    if "panels" not in dashboard or not isinstance(dashboard.get("panels"), list):
        warnings.append("Missing or empty 'panels' list")
    else:
        panel_count = len(dashboard["panels"])
        if panel_count < len(expected_metrics):
            warnings.append(f"Only {panel_count} panels for {len(expected_metrics)} metrics")
        for i, panel in enumerate(dashboard["panels"]):
            if "title" not in panel:
                warnings.append(f"Panel {i + 1} missing 'title'")
            if "targets" not in panel or not panel.get("targets"):
                warnings.append(f"Panel {i + 1} missing PromQL targets")

    if "templating" not in dashboard:
        warnings.append("Missing dashboard variables (templating)")

    return warnings


def generate_dashboard(service: str, metrics: list, datasource: str,
                       panels: int, refresh: str, tags: list) -> dict:
    """Ask AI to generate a Grafana dashboard JSON."""
    user_msg = f"""Generate a Grafana dashboard for:
Service: {service}
Metrics: {', '.join(metrics)}
Datasource: {datasource}
Datasource UID: {datasource.lower()}-uid
Panel count: {panels}
Refresh interval: {refresh}
Tags: {json.dumps(tags)}

Include all {len(metrics)} metrics as panels (up to {panels} total).
Use standard Prometheus metric naming (add _total, _seconds, _bytes suffixes as appropriate).
"""
    raw = ask_groq(SYSTEM_PROMPT, user_msg, max_tokens=4096)

    raw = raw.strip()
    start = raw.find("{")
    end = raw.rfind("}") + 1
    if start == -1 or end == 0:
        log.warning("AI did not return valid JSON — using template dashboard")
        return build_template_dashboard(service, metrics, datasource, refresh, tags)

    try:
        return json.loads(raw[start:end])
    except json.JSONDecodeError:
        log.warning("AI JSON failed to parse — using template dashboard")
        return build_template_dashboard(service, metrics, datasource, refresh, tags)


def build_template_dashboard(service: str, metrics: list, datasource: str,
                              refresh: str, tags: list) -> dict:
    """Fallback template dashboard if AI JSON fails to parse."""
    panels = []
    for i, metric in enumerate(metrics):
        viz_type = "timeseries"
        unit = "short"
        if any(k in metric for k in ("latency", "duration", "seconds", "ms")):
            unit = "ms"
        elif any(k in metric for k in ("cpu", "memory", "percent", "ratio")):
            viz_type = "gauge"
            unit = "percent"
        elif any(k in metric for k in ("bytes", "size")):
            unit = "bytes"
        elif any(k in metric for k in ("rate", "rps", "requests")):
            unit = "reqps"

        panels.append({
            "id": i + 1,
            "title": metric.replace("_", " ").title(),
            "type": viz_type,
            "datasource": {"type": "prometheus", "uid": f"{datasource}-uid"},
            "targets": [{"expr": metric, "legendFormat": "{{instance}}", "refId": "A"}],
            "gridPos": {"h": 8, "w": 12, "x": (i % 2) * 12, "y": (i // 2) * 8},
            "fieldConfig": {
                "defaults": {
                    "unit": unit,
                    "thresholds": {
                        "mode": "absolute",
                        "steps": [
                            {"color": "green", "value": None},
                            {"color": "yellow", "value": 70},
                            {"color": "red", "value": 90},
                        ],
                    },
                },
                "overrides": [],
            },
            "options": {"tooltip": {"mode": "single"}, "legend": {"displayMode": "list"}},
        })

    return {
        "title": f"{service} Dashboard",
        "uid": f"{service.lower().replace(' ', '-')}-dashboard",
        "version": 1,
        "schemaVersion": 36,
        "style": "dark",
        "tags": tags or [service, "ai-generated"],
        "time": {"from": "now-6h", "to": "now"},
        "timepicker": {},
        "refresh": refresh,
        "panels": panels,
        "templating": {
            "list": [
                {
                    "name": "environment",
                    "type": "custom",
                    "options": [{"text": "production", "value": "production"},
                                {"text": "staging", "value": "staging"},
                                {"text": "development", "value": "development"}],
                    "current": {"text": "production", "value": "production"},
                },
                {
                    "name": "namespace",
                    "type": "query",
                    "datasource": {"type": "prometheus", "uid": f"{datasource}-uid"},
                    "query": "label_values(kube_namespace_labels, namespace)",
                },
                {
                    "name": "instance",
                    "type": "query",
                    "datasource": {"type": "prometheus", "uid": f"{datasource}-uid"},
                    "query": "label_values(up, instance)",
                },
            ]
        },
        "annotations": {"list": []},
        "links": [],
    }


def push_to_grafana(dashboard: dict, url: str, token: str) -> bool:
    """Push dashboard to Grafana API."""
    endpoint = f"{url.rstrip('/')}/api/dashboards/db"
    payload = {
        "dashboard": dashboard,
        "overwrite": True,
        "message": "Generated by devops-ai-toolkit",
    }
    try:
        resp = requests.post(
            endpoint,
            json=payload,
            headers={"Authorization": f"Bearer {token}",
                     "Content-Type": "application/json"},
            timeout=30,
        )
        if resp.status_code in (200, 201):
            log.info("Dashboard pushed to Grafana: %s/d/%s", url, dashboard.get("uid"))
            return True
        else:
            log.error("Grafana API returned %s: %s", resp.status_code, resp.text)
            return False
    except Exception as e:
        log.error("Failed to push to Grafana: %s", e)
        return False


def print_preview(dashboard: dict):
    """Print panel titles and types without saving."""
    print(f"\n{CYAN}Dashboard: {dashboard.get('title')}{RESET}")
    print(f"UID: {dashboard.get('uid')}  |  Refresh: {dashboard.get('refresh')}")
    print(f"Tags: {dashboard.get('tags', [])}")
    print(f"\nPanels ({len(dashboard.get('panels', []))}):")
    for panel in dashboard.get("panels", []):
        print(f"  [{panel.get('type', 'unknown'):12s}] {panel.get('title', 'Untitled')}")
        targets = panel.get("targets", [])
        if targets:
            print(f"               PromQL: {targets[0].get('expr', '')[:60]}")


def main():
    t0 = time.time()
    parser = argparse.ArgumentParser(description="Grafana Dashboard Generator")
    parser.add_argument("--service", required=True, help="Service name")
    parser.add_argument("--metrics", required=True,
                        help="Comma-separated metric names")
    parser.add_argument("--datasource", default="prometheus",
                        help="Datasource type (default: prometheus)")
    parser.add_argument("--panels", type=int, default=6,
                        help="Max panels to generate (default: 6)")
    parser.add_argument("--refresh", default="30s",
                        help="Dashboard refresh interval (default: 30s)")
    parser.add_argument("--tags", default="",
                        help="Comma-separated dashboard tags")
    parser.add_argument("--preview", action="store_true",
                        help="Print panel titles without writing file")
    parser.add_argument("--push", action="store_true",
                        help="Push to Grafana (requires GRAFANA_URL and GRAFANA_TOKEN)")
    parser.add_argument("--output", help="Save dashboard JSON to file")
    args = parser.parse_args()

    metrics = [m.strip() for m in args.metrics.split(",")]
    tags = [t.strip() for t in args.tags.split(",") if t.strip()] or [args.service, "ai-generated"]

    print("[*] Grafana Dashboard Generator")
    log.info("Service: %s | Metrics: %d | Datasource: %s | Max panels: %d",
             args.service, len(metrics), args.datasource, args.panels)

    log.info("Generating dashboard with AI...")
    dashboard = generate_dashboard(args.service, metrics, args.datasource,
                                   args.panels, args.refresh, tags)

    warnings = validate_dashboard_json(dashboard, metrics)
    if warnings:
        for w in warnings:
            log.warning("Dashboard validation: %s", w)
    else:
        log.info("%sDashboard validation: all required fields present%s", GREEN, RESET)

    panel_count = len(dashboard.get("panels", []))
    log.info("Dashboard '%s' | %d panels | refresh: %s",
             dashboard.get("title"), panel_count, dashboard.get("refresh"))

    if args.preview:
        print_preview(dashboard)
        print(f"\n{YELLOW}[preview mode — no file written]{RESET}")
        return

    output_file = args.output or f"{args.service.lower().replace(' ', '_')}_dashboard.json"
    Path(output_file).write_text(json.dumps(dashboard, indent=2))
    log.info("%sDashboard saved to %s%s", GREEN, output_file, RESET)

    if args.push:
        grafana_url = os.getenv("GRAFANA_URL")
        grafana_token = os.getenv("GRAFANA_TOKEN")
        if not grafana_url or not grafana_token:
            log.error("GRAFANA_URL and GRAFANA_TOKEN must be set to push.")
        else:
            log.info("Pushing to Grafana at %s...", grafana_url)
            push_to_grafana(dashboard, grafana_url, grafana_token)

    elapsed = time.time() - t0
    print(f"\n{GREEN}[+] Done.{RESET} Import: Grafana → Dashboards → Import → Upload JSON")
    print(f"    Execution time: {elapsed:.1f}s")


if __name__ == "__main__":
    main()
