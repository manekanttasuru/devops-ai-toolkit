"""
M2 — Log Pattern Analyzer
Reads local log files or CloudWatch log groups, chunks into batches,
extracts recurring error patterns, and produces a ranked pattern report.
"""

import argparse
import os
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

import boto3
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from shared.llm_client import ask_groq

load_dotenv()

BATCH_SYSTEM_PROMPT = """You are a senior SRE log analyst.
Analyze this batch of application logs and extract distinct error/warning patterns.
For each pattern found:
1. Give it a short descriptive name
2. Count approximate occurrences in this batch
3. Categorize: ERROR / WARNING / ANOMALY / INFO
4. Note the likely root cause

Return as a compact list, one pattern per line:
PATTERN_NAME | COUNT | CATEGORY | ROOT_CAUSE_HINT
"""

CONSOLIDATE_SYSTEM_PROMPT = """You are a senior SRE log analyst.
Given these pattern summaries from multiple log batches:
1. Merge similar patterns (same root cause)
2. Rank by frequency and severity
3. For each top pattern:
   - Frequency estimate
   - Severity: CRITICAL / HIGH / MEDIUM / LOW
   - Root cause explanation
   - Recommended investigation steps
   - Example log line if available

Focus on actionable findings. Ignore noise.
"""

BATCH_SIZE = 200  # lines per batch


def read_local_log(file_path: str) -> list[str]:
    path = Path(file_path)
    if not path.exists():
        print(f"[ERROR] Log file not found: {file_path}")
        sys.exit(1)
    lines = path.read_text(errors="replace").split("\n")
    print(f"      Read {len(lines)} lines from {file_path}")
    return lines


def read_cloudwatch_logs(log_group: str, hours: int, region: str) -> list[str]:
    try:
        cw = boto3.client("logs", region_name=region)
        end_time = int(datetime.now(timezone.utc).timestamp() * 1000)
        start_time = int((datetime.now(timezone.utc) - timedelta(hours=hours)).timestamp() * 1000)

        # Get log streams
        streams = cw.describe_log_streams(
            logGroupName=log_group,
            orderBy="LastEventTime",
            descending=True,
            limit=5,
        ).get("logStreams", [])

        lines = []
        for stream in streams:
            paginator = cw.get_paginator("filter_log_events")
            for page in paginator.paginate(
                logGroupName=log_group,
                logStreamNames=[stream["logStreamName"]],
                startTime=start_time,
                endTime=end_time,
            ):
                for event in page.get("events", []):
                    lines.append(event.get("message", ""))
                if len(lines) > 5000:
                    break
            if len(lines) > 5000:
                break

        print(f"      Fetched {len(lines)} log lines from CloudWatch")
        return lines
    except Exception as e:
        print(f"[ERROR] Failed to read CloudWatch logs: {e}")
        sys.exit(1)


def process_batches(lines: list[str]) -> list[str]:
    """Process log lines in batches, extract patterns from each."""
    batches = [lines[i:i + BATCH_SIZE] for i in range(0, len(lines), BATCH_SIZE)]
    print(f"      Processing {len(batches)} batch(es) of {BATCH_SIZE} lines each")

    all_patterns = []
    for i, batch in enumerate(batches[:20]):  # cap at 20 batches = 4000 lines
        print(f"      Batch {i + 1}/{min(len(batches), 20)}...", end="\r")
        batch_text = "\n".join(batch)
        patterns = ask_groq(BATCH_SYSTEM_PROMPT, batch_text, max_tokens=512)
        all_patterns.append(f"--- Batch {i + 1} ---\n{patterns}")

    print()
    return all_patterns


def consolidate_patterns(pattern_batches: list[str]) -> str:
    """Ask AI to consolidate patterns from all batches."""
    combined = "\n".join(pattern_batches)
    return ask_groq(CONSOLIDATE_SYSTEM_PROMPT, combined[:8000], max_tokens=2048)


def build_report(source: str, total_lines: int, final_analysis: str) -> str:
    return "\n".join([
        "# Log Pattern Analysis Report",
        f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}",
        f"Source: {source}",
        f"Total lines analyzed: {total_lines}",
        "",
        "## Pattern Analysis",
        "",
        final_analysis,
    ])


def main():
    parser = argparse.ArgumentParser(description="Log Pattern Analyzer")
    parser.add_argument("--file", help="Path to local log file")
    parser.add_argument("--cloudwatch-group", help="CloudWatch log group name")
    parser.add_argument("--hours", type=int, default=24,
                        help="Hours to look back for CloudWatch (default: 24)")
    parser.add_argument("--output", help="Save report (.md or .html)")
    args = parser.parse_args()

    if not args.file and not args.cloudwatch_group:
        print("[ERROR] Provide --file or --cloudwatch-group")
        parser.print_help()
        sys.exit(1)

    print("[*] Log Pattern Analyzer\n")

    if args.file:
        source = args.file
        print(f"[1/3] Reading log file: {args.file}")
        lines = read_local_log(args.file)
    else:
        region = os.getenv("AWS_REGION", "us-east-1")
        source = f"CloudWatch:{args.cloudwatch_group} (last {args.hours}h)"
        print(f"[1/3] Fetching CloudWatch logs: {args.cloudwatch_group}")
        lines = read_cloudwatch_logs(args.cloudwatch_group, args.hours, region)

    print(f"[2/3] Processing logs in batches...")
    pattern_batches = process_batches(lines)

    print(f"[3/3] Consolidating patterns and generating final report...")
    final_analysis = consolidate_patterns(pattern_batches)

    report = build_report(source, len(lines), final_analysis)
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
