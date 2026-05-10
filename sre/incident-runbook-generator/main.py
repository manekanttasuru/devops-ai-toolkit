"""
S1 — Incident Runbook Generator
Generates a complete structured incident runbook for a given service
and symptom set. Runs interactively if no flags provided.
"""

import argparse
import logging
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

RED = "\033[91m"
YELLOW = "\033[93m"
GREEN = "\033[92m"
CYAN = "\033[96m"
RESET = "\033[0m"

SEVERITY_COLOR = {"SEV1": RED, "SEV2": YELLOW, "SEV3": CYAN}
SEVERITY_LABEL = {
    "SEV1": "CRITICAL — Customer impact, all hands",
    "SEV2": "HIGH — Significant degradation, team response",
    "SEV3": "MEDIUM — Limited impact, monitor closely",
}

SYSTEM_PROMPT = """You are a senior SRE with 10+ years of incident response experience across large-scale production systems.
Generate a complete, actionable incident runbook. No generic advice.

The runbook MUST have these exact sections:

## 1. Incident Summary
Brief description of the issue and affected service.

## 2. Immediate Actions (First 5 Minutes)
Numbered list of exact steps to take RIGHT NOW. Include exact commands.

## 3. Root Cause Investigation
Step-by-step investigation process with exact commands to run at each step.
Organize by hypothesis (most likely first).

## 4. Escalation Criteria
Specific conditions that require escalation. Who to contact and how.

## 5. Rollback Procedure
Exact steps to roll back if issue is deployment-related. Include rollback commands.

## 6. Post-Incident Checklist
Checklist of follow-up actions after the incident is resolved.

Use exact commands wherever possible. Reference the specific service and symptoms provided.
Calibrate urgency and response speed to the severity level provided.
"""


def get_inputs_interactive() -> dict:
    print("[*] No flags provided — running in interactive mode\n")
    service = input("Service name: ").strip() or "unknown-service"
    symptoms = input("Symptoms (what are you seeing?): ").strip() or "service unavailable"
    env = input("Environment [production]: ").strip() or "production"
    severity = input("Severity [SEV1/SEV2/SEV3, default SEV2]: ").strip().upper() or "SEV2"
    if severity not in SEVERITY_COLOR:
        severity = "SEV2"
    return {"service": service, "symptoms": symptoms, "env": env, "severity": severity}


def generate_runbook(service: str, symptoms: str, env: str, severity: str) -> str:
    user_msg = f"""Service: {service}
Environment: {env}
Severity: {severity} — {SEVERITY_LABEL.get(severity, '')}
Symptoms: {symptoms}
Time of report: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}

Generate a complete incident runbook for this specific scenario.
Adjust urgency and response depth to match {severity} severity.
"""
    return ask_groq(SYSTEM_PROMPT, user_msg, max_tokens=2048)


def print_severity_banner(severity: str):
    color = SEVERITY_COLOR.get(severity, RESET)
    label = SEVERITY_LABEL.get(severity, severity)
    print(f"\n{'=' * 60}")
    print(f"  {color}[{severity}]{RESET} {label}")
    print(f"{'=' * 60}\n")


def main():
    t0 = time.time()
    parser = argparse.ArgumentParser(description="Incident Runbook Generator")
    parser.add_argument("--service", help="Service name experiencing the incident")
    parser.add_argument("--symptoms", help="Symptoms observed")
    parser.add_argument("--env", default="production",
                        help="Environment (default: production)")
    parser.add_argument("--severity", choices=["SEV1", "SEV2", "SEV3"], default="SEV2",
                        help="Incident severity level (default: SEV2)")
    parser.add_argument("--output", help="Save runbook (.md or .html)")
    args = parser.parse_args()

    print("[*] Incident Runbook Generator\n")

    if args.service and args.symptoms:
        inputs = {
            "service": args.service,
            "symptoms": args.symptoms,
            "env": args.env,
            "severity": args.severity,
        }
    else:
        inputs = get_inputs_interactive()

    print_severity_banner(inputs["severity"])
    log.info("Generating runbook for %s in %s (%s)...",
             inputs["service"], inputs["env"], inputs["severity"])

    runbook = generate_runbook(**inputs)

    color = SEVERITY_COLOR.get(inputs["severity"], RESET)
    header = "\n".join([
        f"# Incident Runbook: {inputs['service']}",
        f"Severity: {inputs['severity']} — {SEVERITY_LABEL.get(inputs['severity'], '')}",
        f"Environment: {inputs['env']}",
        f"Symptoms: {inputs['symptoms']}",
        f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}",
        "",
        "---",
        "",
    ])

    full_runbook = header + runbook

    print("=" * 60)
    # Color the severity line in terminal output
    print(f"{color}{full_runbook[:full_runbook.find(chr(10))]}{RESET}")
    print(full_runbook[full_runbook.find("\n"):])

    if args.output:
        if args.output.endswith(".html"):
            Path(args.output).write_text(
                f"<html><body><pre>{full_runbook}</pre></body></html>"
            )
        else:
            Path(args.output).write_text(full_runbook)
        log.info("Runbook saved to %s", args.output)

    elapsed = time.time() - t0
    print(f"\n    Execution time: {elapsed:.1f}s")


if __name__ == "__main__":
    main()
