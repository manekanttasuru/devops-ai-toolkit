"""
M4 — Anomaly Detector
Fetches metrics from Prometheus, CloudWatch, or a custom JSON file,
compares recent vs baseline using standard deviation, and uses AI to explain anomalies.
"""

import argparse
import json
import math
import os
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

import boto3
import requests
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from shared.llm_client import ask_groq

load_dotenv()

SYSTEM_PROMPT = """You are a senior SRE anomaly analyst.
Given these metric anomalies (values that deviated >2 standard deviations from baseline):
1. Explain each anomaly in plain language (not jargon)
2. Assess if it looks like a leading indicator of an incident
3. Suggest what to investigate before it crosses alert threshold
4. Rate urgency:
   - WATCH: Monitor but no action needed yet
   - INVESTIGATE: Look into this within the hour
   - ACT NOW: Immediate action required

Format each anomaly clearly with urgency rating and investigation steps.
"""


def mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def stddev(values: list[float]) -> float:
    if len(values) < 2:
        return 0.0
    m = mean(values)
    variance = sum((v - m) ** 2 for v in values) / len(values)
    return math.sqrt(variance)


def detect_anomalies(metrics: dict) -> list[dict]:
    """
    metrics format: {metric_name: {"baseline": [values], "recent": [values]}}
    """
    anomalies = []
    for name, data in metrics.items():
        baseline = data.get("baseline", [])
        recent = data.get("recent", [])

        if not baseline or not recent:
            continue

        baseline_mean = mean(baseline)
        baseline_std = stddev(baseline)
        recent_mean = mean(recent)

        if baseline_std == 0:
            continue

        z_score = abs(recent_mean - baseline_mean) / baseline_std

        if z_score >= 2.0:
            direction = "increased" if recent_mean > baseline_mean else "decreased"
            anomalies.append({
                "metric": name,
                "baseline_mean": round(baseline_mean, 4),
                "recent_mean": round(recent_mean, 4),
                "std_deviation": round(baseline_std, 4),
                "z_score": round(z_score, 2),
                "direction": direction,
                "change_pct": round(((recent_mean - baseline_mean) / baseline_mean) * 100, 1)
                              if baseline_mean != 0 else 0,
            })

    return sorted(anomalies, key=lambda x: -x["z_score"])


def fetch_prometheus(base_url: str, metrics_query: str, hours: int) -> dict:
    """Query Prometheus for metric values over baseline and recent windows."""
    now = int(datetime.now(timezone.utc).timestamp())
    recent_end = now
    recent_start = now - (6 * 3600)
    baseline_start = now - (hours * 3600)
    baseline_end = recent_start

    result = {}

    for query in metrics_query.split(","):
        query = query.strip()
        try:
            # Baseline
            resp = requests.get(
                f"{base_url}/api/v1/query_range",
                params={"query": query, "start": baseline_start,
                        "end": baseline_end, "step": "3600"},
                timeout=15,
            )
            data = resp.json()
            baseline_vals = []
            for series in data.get("data", {}).get("result", []):
                for _, val in series.get("values", []):
                    try:
                        baseline_vals.append(float(val))
                    except (ValueError, TypeError):
                        pass

            # Recent
            resp = requests.get(
                f"{base_url}/api/v1/query_range",
                params={"query": query, "start": recent_start,
                        "end": recent_end, "step": "600"},
                timeout=15,
            )
            data = resp.json()
            recent_vals = []
            for series in data.get("data", {}).get("result", []):
                for _, val in series.get("values", []):
                    try:
                        recent_vals.append(float(val))
                    except (ValueError, TypeError):
                        pass

            result[query] = {"baseline": baseline_vals, "recent": recent_vals}
        except Exception as e:
            print(f"[WARN] Failed to fetch {query}: {e}")

    return result


def fetch_cloudwatch(region: str, hours: int) -> dict:
    """Fetch key CloudWatch metrics for anomaly detection."""
    cw = boto3.client("cloudwatch", region_name=region)
    now = datetime.now(timezone.utc)
    recent_end = now
    recent_start = now - timedelta(hours=6)
    baseline_start = now - timedelta(hours=hours)
    baseline_end = recent_start

    metrics_to_check = [
        ("AWS/ApplicationELB", "TargetResponseTime", "LoadBalancer"),
        ("AWS/ApplicationELB", "HTTPCode_Target_5XX_Count", "LoadBalancer"),
        ("AWS/EC2", "CPUUtilization", "InstanceId"),
        ("AWS/RDS", "DatabaseConnections", "DBInstanceIdentifier"),
    ]

    result = {}
    for namespace, metric_name, dimension_name in metrics_to_check:
        full_name = f"{namespace}/{metric_name}"
        try:
            def get_values(start, end):
                r = cw.get_metric_statistics(
                    Namespace=namespace, MetricName=metric_name,
                    Dimensions=[],
                    StartTime=start, EndTime=end,
                    Period=3600, Statistics=["Average"],
                )
                return [d["Average"] for d in r.get("Datapoints", [])]

            baseline_vals = get_values(baseline_start, baseline_end)
            recent_vals = get_values(recent_start, recent_end)
            if baseline_vals or recent_vals:
                result[full_name] = {"baseline": baseline_vals, "recent": recent_vals}
        except Exception as e:
            print(f"[WARN] {full_name}: {e}")

    return result


def read_custom_metrics(file_path: str) -> dict:
    """Read custom metrics JSON: {metric_name: {baseline: [...], recent: [...]}}"""
    path = Path(file_path)
    if not path.exists():
        print(f"[ERROR] Metrics file not found: {file_path}")
        sys.exit(1)
    return json.loads(path.read_text())


def build_report(source: str, anomalies: list[dict], analysis: str) -> str:
    lines = [
        "# Anomaly Detection Report",
        f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}",
        f"Source: {source}",
        f"Anomalies detected: {len(anomalies)}",
        "",
        "## Detected Anomalies",
    ]
    for a in anomalies:
        lines.append(f"- **{a['metric']}**: {a['direction']} by {a['change_pct']}% "
                     f"(z-score: {a['z_score']}) — "
                     f"baseline mean: {a['baseline_mean']}, recent mean: {a['recent_mean']}")
    lines += ["", "## AI Analysis", "", analysis]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Anomaly Detector")
    parser.add_argument("--source", choices=["prometheus", "cloudwatch", "custom"],
                        default="custom", help="Metric source")
    parser.add_argument("--metrics", help="Prometheus metric queries (comma-separated)")
    parser.add_argument("--metrics-file", help="Custom metrics JSON file")
    parser.add_argument("--hours", type=int, default=24,
                        help="Baseline lookback hours (default: 24)")
    parser.add_argument("--output", help="Save report (.md or .html)")
    args = parser.parse_args()

    print(f"[*] Anomaly Detector | Source: {args.source} | Lookback: {args.hours}h\n")

    print(f"[1/3] Fetching metrics from {args.source}...")
    if args.source == "prometheus":
        prom_url = os.getenv("PROMETHEUS_URL", "http://localhost:9090")
        if not args.metrics:
            print("[ERROR] --metrics required for prometheus source")
            sys.exit(1)
        metrics = fetch_prometheus(prom_url, args.metrics, args.hours)
    elif args.source == "cloudwatch":
        region = os.getenv("AWS_REGION", "us-east-1")
        metrics = fetch_cloudwatch(region, args.hours)
    else:
        if not args.metrics_file:
            print("[ERROR] --metrics-file required for custom source")
            sys.exit(1)
        metrics = read_custom_metrics(args.metrics_file)

    print(f"      Loaded {len(metrics)} metric(s)")

    print("[2/3] Computing baselines and detecting anomalies...")
    anomalies = detect_anomalies(metrics)
    print(f"      Found {len(anomalies)} anomaly/anomalies (>2σ deviation)")

    if not anomalies:
        print("[OK] No significant anomalies detected.")
        return

    print("[3/3] Running AI analysis...")
    anomaly_text = json.dumps(anomalies, indent=2)
    analysis = ask_groq(SYSTEM_PROMPT, anomaly_text, max_tokens=2048)

    report = build_report(args.source, anomalies, analysis)
    print("\n" + "=" * 60)
    print(report)

    if args.output:
        if args.output.endswith(".html"):
            Path(args.output).write_text(f"<html><body><pre>{report}</pre></body></html>")
        else:
            Path(args.output).write_text(report)
        print(f"\n[+] Report saved to {args.output}")


if __name__ == "__main__":
    main()
