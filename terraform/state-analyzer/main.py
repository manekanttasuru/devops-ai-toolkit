"""
T3 — Terraform State Analyzer
Reads terraform.tfstate, finds duplicates, sensitive values,
empty attributes, resource age, and produces a cleanup plan.
"""

import argparse
import json
import logging
import re
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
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

REQUIRED_TAGS = {"Name", "Environment", "Owner"}
SENSITIVE_KEYWORDS = {
    "password", "secret", "key", "token", "credential", "private_key",
    "access_key", "api_key", "client_secret", "auth_token", "passwd",
}
SENSITIVE_VALUE_PATTERNS = [
    r'-----BEGIN (RSA |EC )?PRIVATE KEY',
    r'AKIA[A-Z0-9]{16}',
    r'ghp_[A-Za-z0-9]{36}',
    r'sk-[A-Za-z0-9]{48}',
]

SYSTEM_PROMPT = """You are a senior platform engineer specializing in Terraform state management.
Analyze the state findings and:
1. Flag orphaned/zombie resources with terraform state rm commands
2. Identify duplicate resource names and explain the risk
3. Flag sensitive values — provide sensitive=true fix
4. Flag resources with empty/null attributes (incomplete provisioning)
5. Flag stale resources not modified in >90 days
6. Prioritize findings: CRITICAL / HIGH / MEDIUM / LOW

Include exact terraform state rm or terraform console commands where applicable.
"""


def check_terraform_binary() -> bool:
    import subprocess
    try:
        subprocess.run(["terraform", "version"], capture_output=True, timeout=10)
        return True
    except FileNotFoundError:
        log.warning("terraform binary not found — state analysis still works without it")
        return False


def parse_state(path: str) -> dict:
    p = Path(path)
    if not p.exists():
        log.error("State file not found: %s", path)
        sys.exit(1)
    return json.loads(p.read_text())


def is_sensitive_value(key: str, value) -> bool:
    if not isinstance(value, str) or len(value) < 6:
        return False
    k = key.lower()
    if any(kw in k for kw in SENSITIVE_KEYWORDS):
        return True
    if any(re.search(p, str(value)) for p in SENSITIVE_VALUE_PATTERNS):
        return True
    return False


def estimate_age_days(attrs: dict) -> int | None:
    for field in ("create_time", "created_at", "creation_date",
                  "launch_time", "create_date", "CreationDate"):
        val = attrs.get(field)
        if val and isinstance(val, str):
            for fmt in ("%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S.%fZ",
                        "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S+00:00"):
                try:
                    dt = datetime.strptime(val[:26], fmt).replace(tzinfo=timezone.utc)
                    return (datetime.now(timezone.utc) - dt).days
                except ValueError:
                    continue
    return None


def analyze_state(state: dict, resource_filter: str | None) -> dict:
    resources = state.get("resources", [])
    if resource_filter:
        resources = [r for r in resources if r.get("type", "").startswith(resource_filter)]

    results = {
        "total": len(resources),
        "missing_tags": [],
        "sensitive_outputs": [],
        "sensitive_attrs": [],
        "duplicate_names": [],
        "empty_attrs": [],
        "stale_resources": [],
        "resource_type_counts": defaultdict(int),
        "state_meta": {
            "version": state.get("version"),
            "tf_version": state.get("terraform_version"),
            "serial": state.get("serial"),
            "backend": state.get("backend", {}).get("type", "local"),
        },
    }

    name_map: dict[str, list[str]] = defaultdict(list)

    for res in resources:
        rtype = res.get("type", "unknown")
        rname = res.get("name", "")
        results["resource_type_counts"][rtype] += 1
        addr = f"{rtype}.{rname}"
        name_map[rname].append(addr)

        for inst in res.get("instances", []):
            attrs = inst.get("attributes", {}) or {}

            # Missing tags
            tags = attrs.get("tags", {}) or {}
            missing = REQUIRED_TAGS - set(tags.keys())
            if missing:
                results["missing_tags"].append({
                    "resource": addr,
                    "missing": sorted(missing),
                })

            # Sensitive attributes
            for k, v in attrs.items():
                if is_sensitive_value(k, v):
                    results["sensitive_attrs"].append({
                        "resource": addr, "attribute": k,
                        "hint": "value looks like a secret",
                    })

            # Empty / null attributes (incomplete provisioning)
            empty = [k for k, v in attrs.items()
                     if v is None or v == "" or v == [] or v == {}
                     and k not in ("tags", "tags_all", "id")]
            if len(empty) > 3:
                results["empty_attrs"].append({
                    "resource": addr,
                    "empty_fields": empty[:10],
                    "hint": "many null attrs may indicate incomplete provisioning",
                })

            # Age estimation
            age = estimate_age_days(attrs)
            if age is not None and age > 90:
                results["stale_resources"].append({
                    "resource": addr, "age_days": age,
                })

    # Duplicate names
    for name, addrs in name_map.items():
        if len(addrs) > 1:
            results["duplicate_names"].append({
                "name": name, "resources": addrs,
            })

    # Sensitive outputs
    for out_name, output in state.get("outputs", {}).items():
        val = str(output.get("value", ""))
        sensitive = output.get("sensitive", False)
        if not sensitive and any(kw in out_name.lower() for kw in SENSITIVE_KEYWORDS):
            results["sensitive_outputs"].append({
                "output": out_name,
                "fix": f'output "{out_name}" {{ value = ... sensitive = true }}',
            })

    results["resource_type_counts"] = dict(results["resource_type_counts"])
    return results


def build_summary(path: str, r: dict) -> str:
    lines = [
        f"State file: {path}",
        f"Terraform: {r['state_meta']['tf_version']} | Serial: {r['state_meta']['serial']} | Backend: {r['state_meta']['backend']}",
        f"Total resources: {r['total']}\n",
        "Resource type distribution:",
    ]
    for t, cnt in sorted(r["resource_type_counts"].items(), key=lambda x: -x[1])[:15]:
        lines.append(f"  {t}: {cnt}")

    if r["duplicate_names"]:
        lines.append(f"\n{RED}Duplicate resource names ({len(r['duplicate_names'])}){RESET}:")
        for d in r["duplicate_names"]:
            lines.append(f"  '{d['name']}' used by: {d['resources']}")

    if r["sensitive_attrs"]:
        lines.append(f"\n{RED}Sensitive attributes in state ({len(r['sensitive_attrs'])}){RESET}:")
        for s in r["sensitive_attrs"][:10]:
            lines.append(f"  {s['resource']}.{s['attribute']}")

    if r["sensitive_outputs"]:
        lines.append(f"\n{YELLOW}Sensitive outputs not marked sensitive ({len(r['sensitive_outputs'])}){RESET}:")
        for o in r["sensitive_outputs"]:
            lines.append(f"  output.{o['output']} → {o['fix']}")

    if r["missing_tags"]:
        lines.append(f"\nMissing tags ({len(r['missing_tags'])} resources):")
        for m in r["missing_tags"][:10]:
            lines.append(f"  {m['resource']}: missing {m['missing']}")

    if r["stale_resources"]:
        lines.append(f"\nStale resources >90 days ({len(r['stale_resources'])}):")
        for s in r["stale_resources"][:10]:
            lines.append(f"  {s['resource']}: {s['age_days']} days old")

    if r["empty_attrs"]:
        lines.append(f"\nResources with many null/empty attrs ({len(r['empty_attrs'])}):")
        for e in r["empty_attrs"][:5]:
            lines.append(f"  {e['resource']}: {e['hint']}")

    return "\n".join(lines)


def main():
    start = time.time()
    parser = argparse.ArgumentParser(description="Terraform State Analyzer")
    parser.add_argument("--state", default="terraform.tfstate")
    parser.add_argument("--filter", help="Only analyze this resource type (e.g. aws_instance)")
    parser.add_argument("--output", help="Save report (.md or .html)")
    args = parser.parse_args()

    print(f"\n{BOLD}[*] Terraform State Analyzer{RESET}")
    check_terraform_binary()  # advisory only

    log.info("Reading state file: %s", args.state)
    state = parse_state(args.state)

    log.info("Analyzing resources%s...",
             f" (filter: {args.filter})" if args.filter else "")
    results = analyze_state(state, args.filter)

    summary = build_summary(args.state, results)
    print("\n" + summary)

    log.info("Running AI state analysis...")
    analysis = ask_groq(SYSTEM_PROMPT, summary, max_tokens=2048)

    elapsed = time.time() - start
    report = "\n".join([
        "# Terraform State Analysis",
        f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}",
        f"Analysis time: {elapsed:.1f}s",
        "", "## State Summary", "```", summary, "```",
        "", "## AI Analysis & Cleanup Plan", "", analysis,
    ])

    print("\n" + "=" * 60)
    print(report)
    log.info("Completed in %.1fs", elapsed)

    if args.output:
        if args.output.endswith(".html"):
            Path(args.output).write_text(f"<html><body><pre>{report}</pre></body></html>")
        else:
            Path(args.output).write_text(report)
        log.info("Report saved to %s", args.output)


if __name__ == "__main__":
    main()
