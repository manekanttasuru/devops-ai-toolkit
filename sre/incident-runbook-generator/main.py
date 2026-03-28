"""
S1 — Incident Runbook Generator
Generates a complete structured incident runbook for a given service
and symptom set. Runs interactively if no flags provided.
"""

import argparse
import sys
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from shared.llm_client import ask_groq

load_dotenv()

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
"""


def get_inputs_interactive() -> dict:
    print("[*] No flags provided — running in interactive mode\n")
    service = input("Service name: ").strip() or "unknown-service"
    symptoms = input("Symptoms (what are you seeing?): ").strip() or "service unavailable"
    env = input("Environment [production]: ").strip() or "production"
    return {"service": service, "symptoms": symptoms, "env": env}


def generate_runbook(service: str, symptoms: str, env: str) -> str:
    user_msg = f"""Service: {service}
Environment: {env}
Symptoms: {symptoms}
Time of report: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}

Generate a complete incident runbook for this specific scenario.
"""
    return ask_groq(SYSTEM_PROMPT, user_msg, max_tokens=2048)


def main():
    parser = argparse.ArgumentParser(description="Incident Runbook Generator")
    parser.add_argument("--service", help="Service name experiencing the incident")
    parser.add_argument("--symptoms", help="Symptoms observed")
    parser.add_argument("--env", default="production",
                        help="Environment (default: production)")
    parser.add_argument("--output", help="Save runbook (.md or .html)")
    args = parser.parse_args()

    print("[*] Incident Runbook Generator\n")

    if args.service and args.symptoms:
        inputs = {"service": args.service, "symptoms": args.symptoms, "env": args.env}
    else:
        inputs = get_inputs_interactive()

    print(f"\n[*] Generating runbook for {inputs['service']} in {inputs['env']}...")
    print("[*] This takes ~10 seconds...\n")

    runbook = generate_runbook(**inputs)

    header = "\n".join([
        f"# Incident Runbook: {inputs['service']}",
        f"Environment: {inputs['env']}",
        f"Symptoms: {inputs['symptoms']}",
        f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}",
        "",
        "---",
        "",
    ])

    full_runbook = header + runbook

    print("=" * 60)
    print(full_runbook)

    if args.output:
        if args.output.endswith(".html"):
            Path(args.output).write_text(
                f"<html><body><pre>{full_runbook}</pre></body></html>"
            )
        else:
            Path(args.output).write_text(full_runbook)
        print(f"\n[+] Runbook saved to {args.output}")


if __name__ == "__main__":
    main()
