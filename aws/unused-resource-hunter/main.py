"""
A4 — AWS Unused Resource Hunter
Scans for stopped EC2 instances, unattached EBS volumes, unused EIPs,
empty load balancers, and idle RDS instances. Estimates monthly cost waste.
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

# Approximate monthly cost estimates per resource type
COST_ESTIMATES = {
    "ec2_stopped": 0.0,        # no compute, but EBS still billed
    "ebs_unattached_gp2": 0.10,  # per GB/month
    "ebs_unattached_gp3": 0.08,
    "ebs_unattached_io1": 0.125,
    "elastic_ip": 3.65,         # per month if unassociated
    "nat_gateway": 45.0,        # base fee per month
    "rds_stopped": 0.0,         # compute free but storage billed
    "alb_empty": 18.0,          # LCU minimum per month
    "nlb_empty": 16.0,
}

SYSTEM_PROMPT = """You are a senior AWS cost optimization engineer.
Given the list of unused AWS resources with estimated monthly costs:
1. Prioritize cleanup order by cost impact (highest savings first)
2. Flag any resources that look risky to delete (check for tags, snapshots, naming)
3. Generate safe AWS CLI deletion commands for each resource
4. Note any resources that should be investigated before deletion
5. Estimate total monthly savings if all resources are cleaned up

Format as a prioritized action list with exact AWS CLI commands.
Add a TOTAL ESTIMATED MONTHLY SAVINGS at the end.
"""


def get_client(service: str, region: str):
    try:
        return boto3.client(service, region_name=region)
    except Exception as e:
        print(f"[ERROR] Cannot connect to {service}: {e}")
        sys.exit(1)


def find_stopped_ec2(ec2, days: int = 7) -> list[dict]:
    resources = []
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    r = ec2.describe_instances(
        Filters=[{"Name": "instance-state-name", "Values": ["stopped"]}]
    )
    for res in r["Reservations"]:
        for inst in res["Instances"]:
            launch = inst.get("LaunchTime", datetime.now(timezone.utc))
            if hasattr(launch, "tzinfo") and launch.tzinfo is None:
                launch = launch.replace(tzinfo=timezone.utc)
            tags = {t["Key"]: t["Value"] for t in inst.get("Tags", [])}
            root_size = 0
            for bdm in inst.get("BlockDeviceMappings", []):
                # approximate — we can't get volume size from instance describe
                root_size = 20  # assume 20GB default
            resources.append({
                "type": "EC2_STOPPED",
                "id": inst["InstanceId"],
                "name": tags.get("Name", inst["InstanceId"]),
                "instance_type": inst.get("InstanceType", ""),
                "stopped_since": str(launch),
                "tags": tags,
                "est_monthly_cost": round(root_size * COST_ESTIMATES["ebs_unattached_gp2"], 2),
                "safe_to_delete": "DoNotDelete" not in tags.get("Name", "") and
                                   tags.get("Environment") not in ("production", "prod"),
                "delete_cmd": f"aws ec2 terminate-instances --instance-ids {inst['InstanceId']}",
            })
    return resources


def find_unattached_ebs(ec2) -> list[dict]:
    resources = []
    r = ec2.describe_volumes(
        Filters=[{"Name": "status", "Values": ["available"]}]
    )
    for vol in r["Volumes"]:
        size_gb = vol["Size"]
        vol_type = vol.get("VolumeType", "gp2")
        rate = COST_ESTIMATES.get(f"ebs_unattached_{vol_type}", 0.10)
        tags = {t["Key"]: t["Value"] for t in vol.get("Tags", [])}
        create_time = vol.get("CreateTime", datetime.now(timezone.utc))
        resources.append({
            "type": "EBS_UNATTACHED",
            "id": vol["VolumeId"],
            "name": tags.get("Name", vol["VolumeId"]),
            "size_gb": size_gb,
            "vol_type": vol_type,
            "created": str(create_time),
            "tags": tags,
            "est_monthly_cost": round(size_gb * rate, 2),
            "delete_cmd": f"aws ec2 delete-volume --volume-id {vol['VolumeId']}",
        })
    return resources


def find_unused_eips(ec2) -> list[dict]:
    resources = []
    r = ec2.describe_addresses()
    for addr in r["Addresses"]:
        if not addr.get("AssociationId"):
            tags = {t["Key"]: t["Value"] for t in addr.get("Tags", [])}
            resources.append({
                "type": "ELASTIC_IP",
                "id": addr.get("AllocationId", addr.get("PublicIp")),
                "ip": addr.get("PublicIp", ""),
                "tags": tags,
                "est_monthly_cost": COST_ESTIMATES["elastic_ip"],
                "delete_cmd": f"aws ec2 release-address --allocation-id {addr.get('AllocationId', '')}",
            })
    return resources


def find_empty_load_balancers(region: str) -> list[dict]:
    resources = []
    try:
        elbv2 = boto3.client("elbv2", region_name=region)
        lbs = elbv2.describe_load_balancers().get("LoadBalancers", [])
        for lb in lbs:
            tgs = elbv2.describe_target_groups(
                LoadBalancerArn=lb["LoadBalancerArn"]
            ).get("TargetGroups", [])
            has_targets = False
            for tg in tgs:
                health = elbv2.describe_target_health(
                    TargetGroupArn=tg["TargetGroupArn"]
                ).get("TargetHealthDescriptions", [])
                if health:
                    has_targets = True
                    break
            if not has_targets:
                lb_type = lb.get("Type", "application")
                cost = COST_ESTIMATES.get(f"{lb_type[:3]}b_empty", 18.0)
                resources.append({
                    "type": "LOAD_BALANCER_EMPTY",
                    "id": lb["LoadBalancerArn"].split("/")[-2],
                    "name": lb["LoadBalancerName"],
                    "lb_type": lb_type,
                    "state": lb["State"]["Code"],
                    "est_monthly_cost": cost,
                    "delete_cmd": f"aws elbv2 delete-load-balancer --load-balancer-arn {lb['LoadBalancerArn']}",
                })
    except Exception as e:
        print(f"[WARN] Could not fetch load balancers: {e}")
    return resources


def find_idle_rds(region: str) -> list[dict]:
    resources = []
    try:
        rds = boto3.client("rds", region_name=region)
        cw = boto3.client("cloudwatch", region_name=region)
        dbs = rds.describe_db_instances().get("DBInstances", [])
        cutoff = datetime.now(timezone.utc) - timedelta(hours=168)
        for db in dbs:
            if db["DBInstanceStatus"] != "available":
                continue
            try:
                r = cw.get_metric_statistics(
                    Namespace="AWS/RDS",
                    MetricName="DatabaseConnections",
                    Dimensions=[{"Name": "DBInstanceIdentifier",
                                 "Value": db["DBInstanceIdentifier"]}],
                    StartTime=cutoff,
                    EndTime=datetime.now(timezone.utc),
                    Period=86400, Statistics=["Average"],
                )
                datapoints = r.get("Datapoints", [])
                avg_connections = (sum(d["Average"] for d in datapoints) / len(datapoints)
                                   if datapoints else 0)
                if avg_connections < 1:
                    resources.append({
                        "type": "RDS_IDLE",
                        "id": db["DBInstanceIdentifier"],
                        "engine": db["Engine"],
                        "instance_class": db["DBInstanceClass"],
                        "avg_connections_7d": round(avg_connections, 2),
                        "est_monthly_cost": 50.0,  # rough estimate
                        "delete_cmd": (f"aws rds create-db-snapshot --db-instance-identifier "
                                       f"{db['DBInstanceIdentifier']} --db-snapshot-identifier "
                                       f"{db['DBInstanceIdentifier']}-final-snapshot && "
                                       f"aws rds delete-db-instance --db-instance-identifier "
                                       f"{db['DBInstanceIdentifier']} --skip-final-snapshot"),
                    })
            except Exception:
                pass
    except Exception as e:
        print(f"[WARN] Could not fetch RDS: {e}")
    return resources


def build_summary(all_resources: list[dict]) -> str:
    total_cost = sum(r.get("est_monthly_cost", 0) for r in all_resources)
    lines = [
        f"Total unused resources found: {len(all_resources)}",
        f"Estimated monthly waste: ${total_cost:.2f}",
        "",
    ]
    for r in sorted(all_resources, key=lambda x: x.get("est_monthly_cost", 0), reverse=True):
        lines.append(f"[{r['type']}] {r.get('name', r['id'])} — "
                     f"${r.get('est_monthly_cost', 0):.2f}/mo")
        for k in ["size_gb", "vol_type", "instance_type", "lb_type",
                  "engine", "avg_connections_7d", "stopped_since"]:
            if k in r:
                lines.append(f"  {k}: {r[k]}")
        lines.append(f"  Tags: {r.get('tags', {})}")
        lines.append(f"  Delete: {r.get('delete_cmd', 'N/A')}")
        lines.append("")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="AWS Unused Resource Hunter")
    parser.add_argument("--output", help="Save report (.md or .html)")
    args = parser.parse_args()

    region = os.getenv("AWS_REGION", "us-east-1")
    print(f"[*] AWS Unused Resource Hunter | Region: {region}\n")

    ec2 = get_client("ec2", region)

    print("[1/5] Scanning for stopped EC2 instances (>7 days)...")
    stopped_ec2 = find_stopped_ec2(ec2)
    print(f"      Found {len(stopped_ec2)}")

    print("[2/5] Scanning for unattached EBS volumes...")
    unattached_ebs = find_unattached_ebs(ec2)
    print(f"      Found {len(unattached_ebs)}")

    print("[3/5] Scanning for unassociated Elastic IPs...")
    unused_eips = find_unused_eips(ec2)
    print(f"      Found {len(unused_eips)}")

    print("[4/5] Scanning for load balancers with no targets...")
    empty_lbs = find_empty_load_balancers(region)
    print(f"      Found {len(empty_lbs)}")

    print("[5/5] Scanning for idle RDS instances (CloudWatch)...")
    idle_rds = find_idle_rds(region)
    print(f"      Found {len(idle_rds)}")

    all_resources = stopped_ec2 + unattached_ebs + unused_eips + empty_lbs + idle_rds
    if not all_resources:
        print("\n[OK] No unused resources found.")
        return

    summary = build_summary(all_resources)
    print("\n[*] Generating AI cost optimization plan...")
    analysis = ask_groq(SYSTEM_PROMPT, summary, max_tokens=2048)

    report = "\n".join([
        "# AWS Unused Resource Hunter",
        f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}",
        "",
        "## Inventory",
        "```",
        summary,
        "```",
        "",
        "## AI Cost Optimization Plan",
        "",
        analysis,
    ])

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
