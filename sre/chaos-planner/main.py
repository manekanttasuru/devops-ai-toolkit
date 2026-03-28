"""
S4 — Chaos Engineering Planner
Generates a complete chaos experiment plan for a given service,
including hypotheses, steady state, experiments, blast radius, and rollback.
"""

import argparse
import sys
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from shared.llm_client import ask_groq

load_dotenv()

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
"""


def get_inputs_interactive() -> dict:
    print("[*] Chaos Engineering Planner — Interactive Mode\n")
    service = input("Service name: ").strip() or "unknown-service"
    deps = input("Dependencies (comma-separated, e.g. postgres,redis,payment-api): ").strip()
    env = input("Environment [staging]: ").strip() or "staging"
    focus = input("Focus area (optional: network/compute/data): ").strip() or ""
    return {"service": service, "dependencies": deps, "env": env, "focus": focus}


def generate_plan(service: str, dependencies: str, env: str,
                  focus: str, confirm_prod: bool) -> str:
    if env in ("production", "prod") and not confirm_prod:
        print("\n" + "=" * 60)
        print("  *** WARNING: PRODUCTION CHAOS EXPERIMENTS ***")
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
Plan Date: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}

Generate a complete chaos experiment plan for this service.
Prioritize high-impact, low-risk experiments first.
Include experiments for each dependency listed.
"""
    return ask_groq(SYSTEM_PROMPT, user_msg, max_tokens=2048)


def main():
    parser = argparse.ArgumentParser(description="Chaos Engineering Planner")
    parser.add_argument("--service", help="Service to test")
    parser.add_argument("--dependencies", help="Comma-separated list of dependencies")
    parser.add_argument("--env", default="staging",
                        help="Target environment (default: staging)")
    parser.add_argument("--focus",
                        choices=["network", "compute", "data"],
                        help="Focus area for experiments")
    parser.add_argument("--confirm-production", action="store_true",
                        help="Required to proceed with --env production")
    parser.add_argument("--output", help="Save experiment plan (.md or .html)")
    args = parser.parse_args()

    print("[*] Chaos Engineering Planner\n")

    if args.env in ("production", "prod"):
        print("!" * 60)
        print("  PRODUCTION CHAOS EXPERIMENTS — PROCEED WITH EXTREME CAUTION")
        print("!" * 60)

    if args.service and args.dependencies:
        inputs = {
            "service": args.service,
            "dependencies": args.dependencies,
            "env": args.env,
            "focus": args.focus or "",
        }
    else:
        inputs = get_inputs_interactive()

    print(f"\n[*] Generating chaos experiment plan for {inputs['service']} ({inputs['env']})...")
    plan = generate_plan(
        service=inputs["service"],
        dependencies=inputs["dependencies"],
        env=inputs["env"],
        focus=inputs["focus"],
        confirm_prod=args.confirm_production,
    )

    header = "\n".join([
        f"# Chaos Experiment Plan: {inputs['service']}",
        f"Environment: {inputs['env']}",
        f"Dependencies: {inputs['dependencies']}",
        f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}",
        "",
        "> **SAFETY NOTE**: Always run chaos experiments in staging first.",
        "> Have rollback procedures ready before starting any experiment.",
        "> Monitor steady-state metrics throughout.",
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
        print(f"\n[+] Chaos plan saved to {args.output}")


if __name__ == "__main__":
    main()
