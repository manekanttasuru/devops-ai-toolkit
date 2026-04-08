"""
M2 — Log Pattern Analyzer
Reads local log files or CloudWatch log groups, chunks into batches,
extracts recurring error patterns, and produces a ranked pattern report.
"""

import argparse
import logging
import os
import sys
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path

import boto3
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

SEVERITY_COLOR = {
    "CRITICAL": RED,
    "HIGH": YELLOW,
    "MEDIUM": CYAN,
    "LOW": GREEN,
}

SEVERITY_RANK = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}

BATCH_SYSTEM_PROMPT = """You are a senior SRE log analyst.
Analyze this batch of application logs and extract distinct error/warning patterns.
For each pattern found:
1. Give it a short descriptive name
2. Count approximate occurrences in this batch
3. Categorize: ERROR / WARNING / ANOMALY / INFO
4. Severity: CRITICAL / HIGH / MEDIUM / LOW
5. Note the likely root cause

Return as a compact list, one pattern per line:
PATTERN_NAME | COUNT | CATEGORY | SEVERITY | ROOT_CAUSE_HINT
"""

CONSOLIDATE_SYSTEM_PROMPT = """You are a senior SRE log analyst.
Given these pattern summaries from multiple log batches:
1. Merge similar patterns (same root cause)
2. Rank by frequency and severity (CRITICAL first)
3. For each top pattern:
   - Severity: CRITICAL / HIGH / MEDIUM / LOW
   - Frequency estimate
   - Root cause explanation
   - Recommended investigation steps
   - Example log line if available

Format each pattern as:
[SEVERITY] PATTERN_NAME
  Frequency: X occurrences
  Root cause: ...
  Investigate: ...
  Example: ...

Focus on actionable findings. Ignore noise. Do not include LOW severity unless asked.
"""

BATCH_SIZE = 200  # lines per batch


def read_local_log(file_path: str, tail: int = 0) -> list:
    path = Path(file_path)
    if not path.exists():
        log.error("Log file not found: %s", file_path)
        sys.exit(1)
    lines = path.read_text(errors="replace").split("\n")
    if tail > 0:
        lines = lines[-tail:]
        log.info("Using last %d lines (--tail %d)", len(lines), tail)
    else:
        log.info("Read %d lines from %s", len(lines), file_path)
    return lines


def read_cloudwatch_logs(log_group: str, hours: int, region: str) -> list:
    try:
        cw = boto3.client("logs", region_name=region)
        end_time = int(datetime.now(timezone.utc).timestamp() * 1000)
        start_time = int((datetime.now(timezone.utc) - timedelta(hours=hours)).timestamp() * 1000)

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

        log.info("Fetched %d log lines from CloudWatch", len(lines))
        return lines
    except Exception as e:
        log.error("Failed to read CloudWatch logs: %s", e)
        sys.exit(1)


def process_batches(lines: list) -> list:
    """Process log lines in batches, extract patterns from each."""
    batches = [lines[i:i + BATCH_SIZE] for i in range(0, len(lines), BATCH_SIZE)]
    cap = min(len(batches), 20)
    log.info("Processing %d batch(es) of %d lines each", cap, BATCH_SIZE)

    all_patterns = []
    seen_patterns = set()

    for i, batch in enumerate(batches[:cap]):
        print(f"      Batch {i + 1}/{cap}...", end="\r")
        batch_text = "\n".join(batch)
        raw = ask_groq(BATCH_SYSTEM_PROMPT, batch_text, max_tokens=512)

        # Deduplicate pattern names across batches
        deduped_lines = []
        for line in raw.split("\n"):
            if " | " in line:
                pattern_name = line.split(" | ")[0].strip()
                if pattern_name not in seen_patterns:
                    seen_patterns.add(pattern_name)
                    deduped_lines.append(line)
            else:
                deduped_lines.append(line)

        all_patterns.append(f"--- Batch {i + 1} ---\n" + "\n".join(deduped_lines))

    print()
    return all_patterns


def consolidate_patterns(pattern_batches: list) -> str:
    """Ask AI to consolidate patterns from all batches."""
    combined = "\n".join(pattern_batches)
    return ask_groq(CONSOLIDATE_SYSTEM_PROMPT, combined[:8000], max_tokens=2048)


def parse_severity_from_analysis(analysis: str) -> dict:
    """Extract severity counts from consolidated analysis."""
    counts = {"CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0}
    for line in analysis.split("\n"):
        for sev in counts:
            if f"[{sev}]" in line:
                counts[sev] += 1
    return counts


def filter_by_min_severity(analysis: str, min_severity: str) -> str:
    """Remove patterns below the minimum severity threshold."""
    rank = SEVERITY_RANK.get(min_severity, 3)
    filtered_lines = []
    include = True
    for line in analysis.split("\n"):
        for sev, sev_rank in SEVERITY_RANK.items():
            if f"[{sev}]" in line:
                include = sev_rank <= rank
                break
        if include:
            filtered_lines.append(line)
    return "\n".join(filtered_lines)


def colorize_analysis(analysis: str) -> str:
    """Add ANSI colors to severity tags in the analysis."""
    for sev, color in SEVERITY_COLOR.items():
        analysis = analysis.replace(f"[{sev}]", f"{color}[{sev}]{RESET}")
    return analysis


def print_severity_summary(counts: dict):
    print("\n" + "=" * 50)
    print("  PATTERN SEVERITY SUMMARY")
    print("  " + "─" * 38)
    for sev in ["CRITICAL", "HIGH", "MEDIUM", "LOW"]:
        count = counts.get(sev, 0)
        if count:
            bar = "█" * count
            color = SEVERITY_COLOR.get(sev, "")
            print(f"  {color}{sev:<10}{RESET}  {bar} {count}")
    print("=" * 50)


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
    t0 = time.time()
    parser = argparse.ArgumentParser(description="Log Pattern Analyzer")
    parser.add_argument("--file", help="Path to local log file")
    parser.add_argument("--cloudwatch-group", help="CloudWatch log group name")
    parser.add_argument("--hours", type=int, default=24,
                        help="Hours to look back for CloudWatch (default: 24)")
    parser.add_argument("--tail", type=int, default=0,
                        help="Only analyze last N lines of the log file")
    parser.add_argument("--min-severity", choices=["CRITICAL", "HIGH", "MEDIUM", "LOW"],
                        default="LOW", help="Minimum severity to include in output")
    parser.add_argument("--output", help="Save report (.md or .html)")
    args = parser.parse_args()

    if not args.file and not args.cloudwatch_group:
        log.error("Provide --file or --cloudwatch-group")
        parser.print_help()
        sys.exit(1)

    print("[*] Log Pattern Analyzer\n")

    if args.file:
        source = args.file
        log.info("Reading log file: %s", args.file)
        lines = read_local_log(args.file, tail=args.tail)
    else:
        region = os.getenv("AWS_REGION", "us-east-1")
        source = f"CloudWatch:{args.cloudwatch_group} (last {args.hours}h)"
        log.info("Fetching CloudWatch logs: %s", args.cloudwatch_group)
        lines = read_cloudwatch_logs(args.cloudwatch_group, args.hours, region)

    log.info("Processing logs in batches...")
    pattern_batches = process_batches(lines)

    log.info("Consolidating patterns and generating final report...")
    final_analysis = consolidate_patterns(pattern_batches)

    if args.min_severity != "LOW":
        final_analysis = filter_by_min_severity(final_analysis, args.min_severity)
        log.info("Filtered to %s and above", args.min_severity)

    severity_counts = parse_severity_from_analysis(final_analysis)

    print("\n" + "=" * 60)
    print(colorize_analysis(final_analysis))

    print_severity_summary(severity_counts)

    report = build_report(source, len(lines), final_analysis)

    if args.output:
        if args.output.endswith(".html"):
            Path(args.output).write_text(f"<html><body><pre>{report}</pre></body></html>")
        else:
            Path(args.output).write_text(report)
        log.info("Report saved to %s", args.output)

    elapsed = time.time() - t0
    print(f"\n    Execution time: {elapsed:.1f}s")


if __name__ == "__main__":
    main()
