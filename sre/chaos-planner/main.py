"""
S4 — Chaos Engineering Planner
Generates a complete chaos experiment plan for a given service,
including hypotheses, steady state, experiments, blast radius, and rollback.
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

BLAST_RADIUS_COLOR = {"CRITICAL": RED, "HIGH": YELLOW, "MEDIUM": CYAN, "LOW": GREEN}

SAFETY_CHECKLIST = [
    "Incident response team is on standby",
    "Rollback procedure reviewed and tested",
    "Monitoring dashboards open and baselines recorded",
    "Feature flags set to limit blast radius",
    "Customer communication plan ready if needed",
    "Experiment approved by service owner",
]

SYSTEM_PROMPT = """You are a senior chaos engineering specialist with deep experience in distributed systems.
Generate a realistic, production-safe chaos experiment plan.

Your plan MUST include:

## 1. Hypothesis Statement
Specific hypothesis following the format:
"We believe [SERVICE] can tolerate [FAILURE] because [REASON],
 and we expect [METRIC] to remain within [THRESHOLD]."

## 2. Steady State Definition
Specific metrics to baseline before starting.
Include exact Prometheus queries or CloudWatch metric names.
Define acceptable ranges for each.

## 3. Experiment Steps
Ordered from lowest to highest blast radius.
For each experiment:
- Name and objective
- Exact tooling command (toxiproxy, chaos-mesh, or AWS FIS)
- Duration and magnitude
- Expected outcome
- Abort condition
- Blast Radius: LOW / MEDIUM / HIGH / CRITICAL

## 4. Outcomes Tracking Table
| Experiment | Hypothesis | Expected | Actual | Pass/Fail |

## 5. Blast Radius Assessment
What is the maximum customer impact if this goes wrong?
What other services are at risk?

## 6. Rollback Procedure
Exact commands to undo each experiment if needed.

## 7. Safety Constraints
Hard limits that must not be crossed during experiments.

Be specific to the service and dependencies provided.
Use real tooling commands (chaos-mesh YAML, aws fis start-experiment, toxiproxy commands).
Scale the number of experiments to match the requested count.
"""


def get_inputs_interactive() -> dict:
    print("[*] Chaos Engineering Planner — Interactive Mode\n")
    service = input("Service name: ").strip() or "unknown-service"
    deps = input("Dependencies (comma-separated, e.g. postgres,redis,payment-api): ").strip()
    env = input("Environment [staging]: ").strip() or "staging"
    focus = input("Focus area (optional: network/compute/data): ").strip() or ""
    experiments = input("Number of experiments [3]: ").strip() or "3"
    return {
        "service": service,
        "dependencies": deps,
        "env": env,
        "focus": focus,
        "experiments": experiments,
    }


def print_safety_checklist(env: str):
    """Print safety checklist before generating plan."""
    color = RED if env in ("production", "prod") else YELLOW
    print(f"\n{color}PRE-EXPERIMENT SAFETY CHECKLIST:{RESET}")
    for i, item in enumerate(SAFETY_CHECKLIST, 1):
        print(f"  [ ] {i}. {item}")
    print()


def generate_plan(service: str, dependencies: str, env: str,
                  focus: str, confirm_prod: bool, experiments: int) -> str:
    if env in ("production", "prod") and not confirm_prod:
        print("\n" + "=" * 60)
        print(f"  {RED}*** WARNING: PRODUCTION CHAOS EXPERIMENTS ***{RESET}")
        print("  You must pass --confirm-production to run in production.")
        print("  Run in staging first. Production chaos requires:")
        print("  - Full incident response team on standby")
        print("  - Business stakeholder approval")
        print("  - Feature flags to limit blast radius")
        print("=" * 60)
        sys.exit(1)

    dep_list = [d.strip() for d in dependencies.split(",") if d.strip()]

    user_msg = f"""Service: {service}
Environment: {env}
Dependencies: {', '.join(dep_list) if dep_list else 'none specified'}
Focus Area: {focus or 'all areas'}
Number of experiments: {experiments}
Plan Date: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}

Generate a complete chaos experiment plan for this service.
Include exactly {experiments} experiments ordered from lowest to highest blast radius.
Include experiments for each dependency listed.
"""
    return ask_groq(SYSTEM_PROMPT, user_msg, max_tokens=2048)


def main():
    t0 = time.time()
    parser = argparse.ArgumentParser(description="Chaos Engineering Planner")
    parser.add_argument("--service", help="Service to test")
    parser.add_argument("--dependencies", help="Comma-separated list of dependencies")
    parser.add_argument("--env", default="staging",
                        help="Target environment (default: staging)")
    parser.add_argument("--focus",
                        choices=["network", "compute", "data"],
                        help="Focus area for experiments")
    parser.add_argument("--experiments", type=int, default=3,
                        help="Number of experiments to generate (default: 3)")
    parser.add_argument("--confirm-production", action="store_true",
                        help="Required to proceed with --env production")
    parser.add_argument("--output", help="Save experiment plan (.md or .html)")
    args = parser.parse_args()

    print("[*] Chaos Engineering Planner\n")

    if args.env in ("production", "prod"):
        print(f"{'!' * 60}")
        print(f"  {RED}PRODUCTION CHAOS EXPERIMENTS — PROCEED WITH EXTREME CAUTION{RESET}")
        print(f"{'!' * 60}")

    if args.service and args.dependencies:
        inputs = {
            "service": args.service,
            "dependencies": args.dependencies,
            "env": args.env,
            "focus": args.focus or "",
            "experiments": str(args.experiments),
        }
    else:
        inputs = get_inputs_interactive()

    print_safety_checklist(inputs["env"])

    log.info("Generating %s-experiment chaos plan for %s (%s)...",
             inputs.get("experiments", 3), inputs["service"], inputs["env"])

    plan = generate_plan(
        service=inputs["service"],
        dependencies=inputs["dependencies"],
        env=inputs["env"],
        focus=inputs["focus"],
        confirm_prod=args.confirm_production,
        experiments=int(inputs.get("experiments", 3)),
    )

    color = RED if inputs["env"] in ("production", "prod") else YELLOW
    header = "\n".join([
        f"# Chaos Experiment Plan: {inputs['service']}",
        f"Environment: {inputs['env']}",
        f"Dependencies: {inputs['dependencies']}",
        f"Experiments: {inputs.get('experiments', 3)}",
        f"Focus: {inputs.get('focus') or 'all areas'}",
        f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}",
        "",
        f"> **SAFETY NOTE**: Always run chaos experiments in staging first.",
        f"> Have rollback procedures ready before starting any experiment.",
        f"> Monitor steady-state metrics throughout.",
        "",
        "---",
        "",
    ])

    full_plan = header + plan

    print("\n" + "=" * 60)
    print(full_plan)

    if args.output:
        if args.output.endswith(".html"):
            Path(args.output).write_text(
                f"<html><body><pre>{full_plan}</pre></body></html>"
            )
        else:
            Path(args.output).write_text(full_plan)
        log.info("Chaos plan saved to %s", args.output)

    elapsed = time.time() - t0
    print(f"\n    Execution time: {elapsed:.1f}s")


if __name__ == "__main__":
    main()
