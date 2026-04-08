"""
T2 — Terraform Drift Detector
Runs terraform plan, classifies drift as INTENTIONAL/ACCIDENTAL/CONCERNING/UNKNOWN,
provides per-resource recommendations and timestamps.
"""

import argparse
import json
import logging
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from shared.llm_client import ask_groq

load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s",
                    datefmt="%H:%M:%S")
log = logging.getLogger(__name__)

BOLD = "\033[1m"; RED = "\033[91m"; YELLOW = "\033[93m"; GREEN = "\033[92m"
CYAN = "\033[96m"; RESET = "\033[0m"

DRIFT_CLASS_COLORS = {
    "CONCERNING": RED, "ACCIDENTAL": YELLOW,
    "INTENTIONAL": GREEN, "UNKNOWN": CYAN,
}

SYSTEM_PROMPT = """You are a senior platform engineer specializing in infrastructure drift analysis.
For each drifted resource:
1. Classify: INTENTIONAL / ACCIDENTAL / CONCERNING / UNKNOWN
2. What changed and the likely cause
3. Risk level: LOW / MEDIUM / HIGH / CRITICAL
4. Recommendation: one of:
   - "terraform import" (if intentional, bring TF state in sync)
   - "terraform apply" (if state should override the manual change)
   - "investigate first" (if suspicious — possible unauthorized change)
5. Exact command for the recommendation

Pay special attention to security group and IAM changes (flag as CONCERNING).
Tag-only changes are usually INTENTIONAL (low risk).

End with: DRIFT SUMMARY: X resources drifted, Y need immediate attention.
"""

SECURITY_DRIFT_PATTERNS = [
    r'cidr_blocks', r'from_port', r'to_port', r'ingress', r'egress',
    r'encrypted', r'storage_encrypted', r'policy', r'iam_instance_profile',
    r'publicly_accessible',
]
TAG_PATTERNS = [r'tags\s*=', r'"Name"', r'"Environment"', r'"Owner"', r'"Terraform"']


def check_terraform_binary() -> bool:
    try:
        subprocess.run(["terraform", "version"], capture_output=True, timeout=10)
        return True
    except FileNotFoundError:
        print(f"\n{RED}[ERROR] terraform not found in PATH.{RESET}")
        print("  Install: https://developer.hashicorp.com/terraform/downloads")
        return False


def run_terraform_plan() -> str:
    log.info("Running terraform plan -refresh=true...")
    try:
        r = subprocess.run(["terraform", "plan", "-no-color", "-refresh=true"],
                           capture_output=True, text=True, timeout=300)
        return r.stdout + r.stderr
    except subprocess.TimeoutExpired:
        log.error("terraform plan timed out")
        sys.exit(1)


def is_tag_only_drift(context: str) -> bool:
    has_tag = any(re.search(p, context, re.IGNORECASE) for p in TAG_PATTERNS)
    has_security = any(re.search(p, context, re.IGNORECASE) for p in SECURITY_DRIFT_PATTERNS)
    return has_tag and not has_security


def classify_drift(resource: str, action: str, context: str) -> dict:
    is_security = any(re.search(p, context, re.IGNORECASE) for p in SECURITY_DRIFT_PATTERNS)
    is_tag = is_tag_only_drift(context)

    if action == "destroyed":
        classification = "CONCERNING"
        recommendation = "investigate first"
        cmd = f"terraform state show '{resource}'"
    elif is_security:
        classification = "CONCERNING"
        recommendation = "investigate first"
        cmd = f"terraform plan -target='{resource}' -no-color | head -60"
    elif is_tag:
        classification = "INTENTIONAL"
        recommendation = "terraform apply"
        cmd = f"terraform apply -target='{resource}' -auto-approve"
    elif action in ("updated", "replaced"):
        classification = "UNKNOWN"
        recommendation = "investigate first"
        cmd = f"terraform plan -target='{resource}' -no-color"
    else:
        classification = "UNKNOWN"
        recommendation = "investigate first"
        cmd = f"terraform state show '{resource}'"

    return {
        "resource": resource,
        "action": action,
        "classification": classification,
        "recommendation": recommendation,
        "command": cmd,
        "is_security_related": is_security,
        "is_tag_only": is_tag,
        "detected_at": datetime.utcnow().isoformat() + "Z",
        "context_snippet": context[:300],
    }


def parse_plan(plan_text: str, ignore_tags: bool) -> list[dict]:
    changes = []
    lines = plan_text.split("\n")

    for i, line in enumerate(lines):
        m = re.search(
            r'# ([\w."[\]0-9\-_]+) (will be|must be) (updated in-place|replaced|destroyed|created)',
            line
        )
        if not m:
            continue
        resource = m.group(1)
        action_raw = m.group(3)
        action = action_raw.split()[0]  # first word

        context = "\n".join(lines[i:min(i + 25, len(lines))])

        if ignore_tags and is_tag_only_drift(context):
            log.debug("Skipping tag-only drift for %s (--ignore-tags)", resource)
            continue

        changes.append(classify_drift(resource, action, context))

    return changes


def print_drift_summary(changes: list[dict]):
    concerning = [c for c in changes if c["classification"] in ("CONCERNING", "UNKNOWN")]
    print(f"\n{BOLD}  DRIFT SUMMARY{RESET}")
    print(f"  {'─' * 40}")
    print(f"  Total drifted resources:  {len(changes)}")
    print(f"  Need immediate attention: {RED}{len(concerning)}{RESET}")
    print(f"  {'─' * 40}")
    for cls in ["CONCERNING", "UNKNOWN", "ACCIDENTAL", "INTENTIONAL"]:
        count = sum(1 for c in changes if c["classification"] == cls)
        if count:
            color = DRIFT_CLASS_COLORS[cls]
            print(f"  {color}{cls:<14}{RESET}  {'█' * count} {count}")
    print()


def main():
    start = time.time()
    parser = argparse.ArgumentParser(description="Terraform Drift Detector")
    parser.add_argument("--ignore-tags", action="store_true",
                        help="Skip tag-only drift (usually low risk)")
    parser.add_argument("--output", help="Save report (.md or .html)")
    args = parser.parse_args()

    print(f"\n{BOLD}[*] Terraform Drift Detector{RESET}\n")

    if not check_terraform_binary():
        sys.exit(1)

    plan_text = run_terraform_plan()

    if "No changes" in plan_text and "infrastructure matches" in plan_text:
        elapsed = time.time() - start
        print(f"{GREEN}[OK] No drift detected. Infrastructure matches Terraform state.{RESET}")
        log.info("Completed in %.1fs", elapsed)
        return

    log.info("Classifying drifted resources%s...",
             " (ignoring tag-only drift)" if args.ignore_tags else "")
    changes = parse_plan(plan_text, args.ignore_tags)

    if not changes:
        print(f"{GREEN}[OK] No significant drift found{' (tag changes ignored)' if args.ignore_tags else ''}.{RESET}")
        return

    log.info("Running AI drift analysis on %d resource(s)...", len(changes))
    drift_text = json.dumps(changes, indent=2)
    analysis = ask_groq(SYSTEM_PROMPT,
                        f"DRIFTED RESOURCES:\n{drift_text}\n\nPLAN:\n{plan_text[:4000]}",
                        max_tokens=2048)

    elapsed = time.time() - start

    # Print per-resource summary
    print(f"\n{BOLD}Drifted Resources:{RESET}")
    for c in changes:
        color = DRIFT_CLASS_COLORS.get(c["classification"], RESET)
        sec_warn = f" {RED}[SECURITY]{RESET}" if c["is_security_related"] else ""
        print(f"  {color}[{c['classification']}]{RESET} {c['resource']} — {c['action']}{sec_warn}")
        print(f"    → {c['recommendation']}: {CYAN}{c['command']}{RESET}")
        print(f"    Detected: {c['detected_at']}")

    report = "\n".join([
        "# Terraform Drift Detection Report",
        f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}",
        f"Analysis time: {elapsed:.1f}s",
        "",
        f"## Drifted Resources ({len(changes)})",
        *[f"- [{c['classification']}] `{c['resource']}` — {c['action']} | "
          f"recommend: `{c['recommendation']}`" for c in changes],
        "", "## AI Analysis", "", analysis,
    ])

    print("\n" + "=" * 60)
    print(report)
    print_drift_summary(changes)
    log.info("Analysis completed in %.1fs", elapsed)

    if args.output:
        if args.output.endswith(".html"):
            Path(args.output).write_text(f"<html><body><pre>{report}</pre></body></html>")
        else:
            Path(args.output).write_text(report)
        log.info("Report saved to %s", args.output)


if __name__ == "__main__":
    main()
