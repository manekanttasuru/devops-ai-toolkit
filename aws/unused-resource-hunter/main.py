"""
A4 — AWS Unused Resource Hunter
Scans for idle/unused AWS resources, estimates monthly waste,
flags untagged resources, and exports findings as CSV.
"""

import argparse
import csv
import io
import itertools
import json
import logging
import os
import sys
import threading
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path

import boto3
from botocore.exceptions import NoCredentialsError, ClientError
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

COST_ESTIMATES = {
    "ebs_per_gb_gp2": 0.10, "ebs_per_gb_gp3": 0.08,
    "elastic_ip": 3.65, "nat_gateway": 45.0,
    "alb_empty": 18.0, "nlb_empty": 16.0, "rds_idle": 50.0,
}

SYSTEM_PROMPT = """You are a senior AWS cost optimization engineer.
Given unused resources with estimated monthly costs:
1. Prioritize by cost impact (highest first)
2. Flag resources risky to delete (snapshots, prod tags, naming)
3. Validate the safe deletion commands provided
4. Estimate total monthly savings
5. Note untagged resources as governance risk

End with: TOTAL ESTIMATED MONTHLY SAVINGS: $X.XX
"""


class Spinner:
    def __init__(self, msg):
        self.msg = msg; self._stop = threading.Event()
    def _spin(self):
        for c in itertools.cycle("⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"):
            if self._stop.is_set(): break
            print(f"\r  {CYAN}{c}{RESET}  {self.msg}", end="", flush=True)
            time.sleep(0.1)
        print(f"\r  {GREEN}✓{RESET}  {self.msg}    ")
    def __enter__(self): threading.Thread(target=self._spin, daemon=True).start(); return self
    def __exit__(self, *_): self._stop.set(); time.sleep(0.15)


def validate_credentials(profile=None):
    try:
        session = boto3.Session(profile_name=profile) if profile else boto3.Session()
        session.client("sts").get_caller_identity()
        return session
    except NoCredentialsError:
        print(f"\n{RED}[ERROR] No AWS credentials found.{RESET}")
        print("  Set AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY or use --profile")
        sys.exit(1)
    except ClientError as e:
        print(f"\n{RED}[ERROR] AWS auth failed: {e}{RESET}")
        sys.exit(1)


def missing_tags(tags: dict) -> list[str]:
    return sorted(REQUIRED_TAGS - set(tags.keys()))


def find_stopped_ec2(session, region: str, min_age_days: int) -> list[dict]:
    ec2 = session.client("ec2", region_name=region)
    cutoff = datetime.now(timezone.utc) - timedelta(days=min_age_days)
    resources = []
    r = ec2.describe_instances(Filters=[{"Name": "instance-state-name", "Values": ["stopped"]}])
    for res in r["Reservations"]:
        for inst in res["Instances"]:
            launch = inst.get("LaunchTime", datetime.now(timezone.utc))
            if launch.tzinfo is None:
                launch = launch.replace(tzinfo=timezone.utc)
            if launch > cutoff:
                continue
            tags = {t["Key"]: t["Value"] for t in inst.get("Tags", [])}
            missing = missing_tags(tags)
            resources.append({
                "type": "EC2_STOPPED", "id": inst["InstanceId"],
                "name": tags.get("Name", inst["InstanceId"]),
                "detail": f"type={inst.get('InstanceType','')} stopped since ~{launch.date()}",
                "tags": tags, "missing_tags": missing,
                "est_monthly_cost": 20 * COST_ESTIMATES["ebs_per_gb_gp2"],
                "delete_cmd": f"aws ec2 terminate-instances --instance-ids {inst['InstanceId']} --region {region}",
            })
    return resources


def find_unattached_ebs(session, region: str) -> list[dict]:
    ec2 = session.client("ec2", region_name=region)
    resources = []
    for vol in ec2.describe_volumes(Filters=[{"Name": "status", "Values": ["available"]}])["Volumes"]:
        tags = {t["Key"]: t["Value"] for t in vol.get("Tags", [])}
        rate = COST_ESTIMATES.get(f"ebs_per_gb_{vol.get('VolumeType','gp2')}", 0.10)
        resources.append({
            "type": "EBS_UNATTACHED", "id": vol["VolumeId"],
            "name": tags.get("Name", vol["VolumeId"]),
            "detail": f"{vol['Size']} GB {vol.get('VolumeType','gp2')}",
            "tags": tags, "missing_tags": missing_tags(tags),
            "est_monthly_cost": round(vol["Size"] * rate, 2),
            "delete_cmd": f"aws ec2 delete-volume --volume-id {vol['VolumeId']} --region {region}",
        })
    return resources


def find_unused_eips(session, region: str) -> list[dict]:
    ec2 = session.client("ec2", region_name=region)
    resources = []
    for addr in ec2.describe_addresses()["Addresses"]:
        if addr.get("AssociationId"):
            continue
        tags = {t["Key"]: t["Value"] for t in addr.get("Tags", [])}
        resources.append({
            "type": "ELASTIC_IP", "id": addr.get("AllocationId", addr.get("PublicIp")),
            "name": addr.get("PublicIp", ""),
            "detail": f"unassociated EIP {addr.get('PublicIp','')}",
            "tags": tags, "missing_tags": missing_tags(tags),
            "est_monthly_cost": COST_ESTIMATES["elastic_ip"],
            "delete_cmd": f"aws ec2 release-address --allocation-id {addr.get('AllocationId','')} --region {region}",
        })
    return resources


def find_empty_load_balancers(session, region: str) -> list[dict]:
    resources = []
    try:
        elbv2 = session.client("elbv2", region_name=region)
        for lb in elbv2.describe_load_balancers().get("LoadBalancers", []):
            tgs = elbv2.describe_target_groups(LoadBalancerArn=lb["LoadBalancerArn"]).get("TargetGroups", [])
            has_targets = any(
                elbv2.describe_target_health(TargetGroupArn=tg["TargetGroupArn"])["TargetHealthDescriptions"]
                for tg in tgs
            )
            if not has_targets:
                lb_type = lb.get("Type", "application")
                resources.append({
                    "type": "LB_EMPTY", "id": lb["LoadBalancerArn"].split("/")[-2],
                    "name": lb["LoadBalancerName"],
                    "detail": f"{lb_type} LB with no healthy targets",
                    "tags": {}, "missing_tags": [],
                    "est_monthly_cost": COST_ESTIMATES.get(f"{lb_type[:3]}b_empty", 18.0),
                    "delete_cmd": f"aws elbv2 delete-load-balancer --load-balancer-arn {lb['LoadBalancerArn']} --region {region}",
                })
    except Exception as e:
        log.warning("LB scan failed: %s", e)
    return resources


def find_idle_rds(session, region: str) -> list[dict]:
    resources = []
    try:
        rds = session.client("rds", region_name=region)
        cw = session.client("cloudwatch", region_name=region)
        for db in rds.describe_db_instances().get("DBInstances", []):
            if db["DBInstanceStatus"] != "available":
                continue
            r = cw.get_metric_statistics(
                Namespace="AWS/RDS", MetricName="DatabaseConnections",
                Dimensions=[{"Name": "DBInstanceIdentifier", "Value": db["DBInstanceIdentifier"]}],
                StartTime=datetime.now(timezone.utc) - timedelta(hours=168),
                EndTime=datetime.now(timezone.utc),
                Period=86400, Statistics=["Average"],
            )
            datapoints = r.get("Datapoints", [])
            avg = sum(d["Average"] for d in datapoints) / len(datapoints) if datapoints else 0
            if avg < 1:
                resources.append({
                    "type": "RDS_IDLE", "id": db["DBInstanceIdentifier"],
                    "name": db["DBInstanceIdentifier"],
                    "detail": f"{db['Engine']} {db['DBInstanceClass']} avg_connections=0 (7d)",
                    "tags": {}, "missing_tags": [],
                    "est_monthly_cost": COST_ESTIMATES["rds_idle"],
                    "delete_cmd": (
                        f"aws rds create-db-snapshot "
                        f"--db-instance-identifier {db['DBInstanceIdentifier']} "
                        f"--db-snapshot-identifier {db['DBInstanceIdentifier']}-final && "
                        f"aws rds delete-db-instance "
                        f"--db-instance-identifier {db['DBInstanceIdentifier']} --skip-final-snapshot"
                    ),
                })
    except Exception as e:
        log.warning("RDS scan failed: %s", e)
    return resources


def export_csv(resources: list[dict], path: str):
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=[
            "type", "id", "name", "detail", "est_monthly_cost", "missing_tags", "delete_cmd"
        ])
        writer.writeheader()
        for r in resources:
            writer.writerow({
                "type": r["type"], "id": r["id"], "name": r["name"],
                "detail": r["detail"],
                "est_monthly_cost": r["est_monthly_cost"],
                "missing_tags": ",".join(r.get("missing_tags", [])),
                "delete_cmd": r["delete_cmd"],
            })
    log.info("CSV exported to %s", path)


def build_summary(resources: list[dict]) -> str:
    total = sum(r["est_monthly_cost"] for r in resources)
    lines = [f"Total unused resources: {len(resources)}",
             f"Estimated monthly waste: ${total:.2f}\n"]
    for r in sorted(resources, key=lambda x: -x["est_monthly_cost"]):
        warn = f" {YELLOW}⚠ missing tags: {r['missing_tags']}{RESET}" if r.get("missing_tags") else ""
        lines.append(f"[{r['type']}] {r['name']} — ${r['est_monthly_cost']:.2f}/mo{warn}")
        lines.append(f"  {r['detail']}")
        lines.append(f"  {CYAN}Delete:{RESET} {r['delete_cmd']}")
        lines.append("")
    lines.append(f"\n{BOLD}TOTAL ESTIMATED MONTHLY WASTE: ${total:.2f}{RESET}")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="AWS Unused Resource Hunter")
    parser.add_argument("--profile", help="AWS named profile")
    parser.add_argument("--region", default=os.getenv("AWS_REGION", "us-east-1"))
    parser.add_argument("--min-age", type=int, default=7,
                        help="Only flag resources older than N days (default: 7)")
    parser.add_argument("--export", help="Export findings to CSV file")
    parser.add_argument("--output", help="Save report (.md or .html)")
    args = parser.parse_args()

    print(f"\n{BOLD}[*] AWS Unused Resource Hunter{RESET} | Region: {args.region} | Min age: {args.min_age}d\n")
    session = validate_credentials(args.profile)

    all_resources = []

    with Spinner(f"Scanning stopped EC2 instances (>{args.min_age}d)..."):
        all_resources += find_stopped_ec2(session, args.region, args.min_age)

    with Spinner("Scanning unattached EBS volumes..."):
        all_resources += find_unattached_ebs(session, args.region)

    with Spinner("Scanning unassociated Elastic IPs..."):
        all_resources += find_unused_eips(session, args.region)

    with Spinner("Scanning empty load balancers..."):
        all_resources += find_empty_load_balancers(session, args.region)

    with Spinner("Scanning idle RDS instances (CloudWatch 7d)..."):
        all_resources += find_idle_rds(session, args.region)

    if not all_resources:
        print(f"\n{GREEN}[OK] No unused resources found.{RESET}")
        return

    total_waste = sum(r["est_monthly_cost"] for r in all_resources)
    untagged = [r for r in all_resources if r.get("missing_tags")]
    log.info("Found %d unused resources | ~$%.2f/mo | %d untagged",
             len(all_resources), total_waste, len(untagged))

    summary = build_summary(all_resources)
    print("\n" + summary)

    print(f"\n[*] Running AI cost optimization analysis...")
    analysis = ask_groq(SYSTEM_PROMPT, summary[:6000], max_tokens=2048)

    report = "\n".join([
        "# AWS Unused Resource Hunter",
        f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}",
        f"**Estimated monthly waste: ${total_waste:.2f}**",
        "", "## Inventory", "```", summary, "```",
        "", "## AI Cost Optimization Plan", "", analysis,
    ])
    print("\n" + "=" * 60)
    print(report)

    if args.export:
        export_csv(all_resources, args.export)
        print(f"{GREEN}[+] CSV exported to {args.export}{RESET}")

    if args.output:
        if args.output.endswith(".html"):
            Path(args.output).write_text(f"<html><body><pre>{report}</pre></body></html>")
        else:
            Path(args.output).write_text(report)
        log.info("Report saved to %s", args.output)


if __name__ == "__main__":
    main()
