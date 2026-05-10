"""
S3 — Deployment Risk Scorer
Scores deployment risk based on service, change type, environment,
and last incident. Generates a pre-deployment checklist and go/no-go criteria.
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

RISK_COLOR = {"CRITICAL": RED, "HIGH": RED, "MEDIUM": YELLOW, "LOW": GREEN}
RISK_BAR = {"CRITICAL": "██████████", "HIGH": "███████░░░", "MEDIUM": "█████░░░░░", "LOW": "██░░░░░░░░"}

CHANGE_TYPES = [
    "code-deploy", "db-migration", "config-change",
    "infra-change", "dependency-update", "rollback",
]

SYSTEM_PROMPT = """You are a senior SRE deployment safety reviewer with deep experience in production incidents.
Given the deployment details, produce a thorough risk assessment.

Your response MUST include:

## Risk Score
Rate: LOW / MEDIUM / HIGH / CRITICAL
Justification: 2-3 specific reasons for this rating.

## Pre-Deployment Checklist
Specific checklist items tailored to this exact change type.
NOT generic — reference the service and change type specifically.

## Failure Modes
3-5 most likely ways this specific deployment could fail.
For each: probability (LOW/MEDIUM/HIGH) and impact.

## Go / No-Go Criteria
Specific conditions that must be true before proceeding.
Specific conditions that should cause you to abort.

## Rollback Trigger Conditions
Exact metrics/thresholds that should trigger an immediate rollback.
Include specific SLO thresholds.

## Rollback Procedure
Step-by-step rollback for this specific change type.
"""


def get_extra_risk_factors(env: str, change_type: str) -> list:
    """Add automatic risk factors based on context."""
    factors = []
    if env in ("production", "prod"):
        factors.append("Production environment — blast radius is maximum")
        factors.append("Customer-facing impact if failure occurs")
    if change_type == "db-migration":
        factors.append("Database migrations are often irreversible")
        factors.append("Schema locks may cause service disruption during migration")
    if change_type == "dependency-update":
        factors.append("Dependency changes may introduce breaking API changes")
    if change_type == "infra-change":
        factors.append("Infrastructure changes can have cascading effects")
    return factors


def parse_risk_level(report: str) -> str:
    """Extract risk level from AI report text."""
    for level in ["CRITICAL", "HIGH", "MEDIUM", "LOW"]:
        if level in report:
            return level
    return "UNKNOWN"


def print_risk_banner(risk_level: str, service: str, change_type: str, env: str):
    color = RISK_COLOR.get(risk_level, RESET)
    bar = RISK_BAR.get(risk_level, "")
    print(f"\n{'=' * 60}")
    print(f"  {color}RISK: {risk_level}{RESET}  {bar}")
    print(f"  Service: {service}  |  Change: {change_type}  |  Env: {env}")
    print(f"{'=' * 60}\n")

    if risk_level in ("CRITICAL", "HIGH") and env in ("production", "prod"):
        print(f"{RED}  WARNING: HIGH-RISK PRODUCTION DEPLOYMENT{RESET}")
        print(f"  Consider: feature flags, canary release, off-peak timing")
        print()


def get_inputs_interactive() -> dict:
    print("[*] Deployment Risk Scorer — Interactive Mode\n")
    service = input("Service name: ").strip() or "unknown-service"

    print(f"\nChange types: {', '.join(CHANGE_TYPES)}")
    change_type = input("Change type: ").strip() or "code-deploy"
    if change_type not in CHANGE_TYPES:
        log.warning("Unrecognized change type. Using as-is.")

    env = input("Environment [production]: ").strip() or "production"
    last_incident = input("Last incident on this service (or 'none'): ").strip() or "none"
    description = input("Brief description of this change: ").strip()

    return {
        "service": service,
        "change_type": change_type,
        "env": env,
        "last_incident": last_incident,
        "description": description,
    }


def score_deployment(service: str, change_type: str, env: str,
                     last_incident: str, description: str) -> str:
    extra_factors = get_extra_risk_factors(env, change_type)
    extra_text = "\n".join(f"- {f}" for f in extra_factors)

    user_msg = f"""Service: {service}
Change Type: {change_type}
Environment: {env}
Last Incident: {last_incident}
Change Description: {description}
Deployment Time: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}

Automatic Risk Factors:
{extra_text or 'None identified'}
"""
    return ask_groq(SYSTEM_PROMPT, user_msg, max_tokens=2048)


def main():
    t0 = time.time()
    parser = argparse.ArgumentParser(description="Deployment Risk Scorer")
    parser.add_argument("--service", help="Service being deployed")
    parser.add_argument("--change-type", choices=CHANGE_TYPES, help="Type of change")
    parser.add_argument("--env", default="production", help="Target environment")
    parser.add_argument("--last-incident",
                        help="Description of last incident on this service")
    parser.add_argument("--description", default="",
                        help="Brief description of this deployment")
    parser.add_argument("--confirm-high-risk", action="store_true",
                        help="Required to proceed when risk is CRITICAL or HIGH in production")
    parser.add_argument("--output", help="Save risk report (.md or .html)")
    args = parser.parse_args()

    print("[*] Deployment Risk Scorer\n")

    if args.env in ("production", "prod"):
        print("=" * 60)
        print("  WARNING: PRODUCTION DEPLOYMENT")
        print("  Read the full risk report before proceeding.")
        print("=" * 60)
        print()

    if args.service and args.change_type:
        inputs = {
            "service": args.service,
            "change_type": args.change_type,
            "env": args.env,
            "last_incident": args.last_incident or "none",
            "description": args.description,
        }
    else:
        inputs = get_inputs_interactive()

    log.info("Scoring risk for %s (%s) → %s...",
             inputs["service"], inputs["change_type"], inputs["env"])
    risk_report = score_deployment(**inputs)

    risk_level = parse_risk_level(risk_report)

    if risk_level in ("CRITICAL", "HIGH") and inputs["env"] in ("production", "prod"):
        if not args.confirm_high_risk:
            print(f"\n{RED}[BLOCKED]{RESET} Risk level is {risk_level} in production.")
            print("  Add --confirm-high-risk to override after reading the report below.\n")

    print_risk_banner(risk_level, inputs["service"], inputs["change_type"], inputs["env"])

    header = "\n".join([
        f"# Deployment Risk Report: {inputs['service']}",
        f"Risk Level: {risk_level}",
        f"Change Type: {inputs['change_type']}",
        f"Environment: {inputs['env']}",
        f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}",
        "",
        "---",
        "",
    ])

    full_report = header + risk_report

    print("=" * 60)
    print(full_report)

    if args.output:
        if args.output.endswith(".html"):
            Path(args.output).write_text(
                f"<html><body><pre>{full_report}</pre></body></html>"
            )
        else:
            Path(args.output).write_text(full_report)
        log.info("Risk report saved to %s", args.output)

    elapsed = time.time() - t0
    print(f"\n    Execution time: {elapsed:.1f}s")


if __name__ == "__main__":
    main()
