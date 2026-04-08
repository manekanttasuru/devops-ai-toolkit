"""
A3 — AWS VPC Network Analyzer
Fetches complete VPC topology, checks IP exhaustion, flow logs, public subnets
with running instances, and generates ASCII topology map.
"""

import argparse
import itertools
import json
import logging
import os
import sys
import threading
import time
from datetime import datetime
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

SYSTEM_PROMPT = """You are a senior AWS network engineer.
Analyze the VPC topology and findings, then:
1. Explain each misconfiguration clearly
2. Flag public subnets with running instances (blast radius)
3. Explain IP exhaustion risk for near-full subnets
4. Explain data visibility risk for VPCs missing flow logs
5. Suggest specific route table, NACL, or VPC endpoint fixes
6. Rank findings: CRITICAL / HIGH / MEDIUM / LOW

The topology already includes an ASCII diagram — reference it in your analysis.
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


def cidr_total_ips(cidr: str) -> int:
    prefix = int(cidr.split("/")[1])
    return max(2 ** (32 - prefix) - 5, 1)  # AWS reserves 5


def check_ip_exhaustion(ec2, subnet_id: str, cidr: str) -> dict:
    try:
        r = ec2.describe_subnets(SubnetIds=[subnet_id])
        available = r["Subnets"][0].get("AvailableIpAddressCount", 0)
        total = cidr_total_ips(cidr)
        pct_free = (available / total) * 100 if total > 0 else 100
        return {"available": available, "total": total, "pct_free": round(pct_free, 1)}
    except Exception:
        return {"available": 0, "total": 0, "pct_free": 100}


def check_flow_logs(ec2, vpc_id: str) -> bool:
    try:
        r = ec2.describe_flow_logs(
            Filters=[{"Name": "resource-id", "Values": [vpc_id]}]
        )
        return len(r.get("FlowLogs", [])) > 0
    except Exception:
        return True


def get_instances_in_subnet(ec2, subnet_id: str) -> list[str]:
    try:
        r = ec2.describe_instances(
            Filters=[{"Name": "subnet-id", "Values": [subnet_id]},
                     {"Name": "instance-state-name", "Values": ["running"]}]
        )
        instances = []
        for res in r["Reservations"]:
            for inst in res["Instances"]:
                tags = {t["Key"]: t["Value"] for t in inst.get("Tags", [])}
                instances.append(tags.get("Name", inst["InstanceId"]))
        return instances
    except Exception:
        return []


def fetch_topology(ec2, vpc_id: str | None) -> dict:
    filters = [{"Name": "vpc-id", "Values": [vpc_id]}] if vpc_id else []
    topo = {"vpcs": [], "subnets": [], "route_tables": [],
            "igws": [], "nat_gws": [], "peering": [],
            "endpoints": [], "nacls": [], "findings": []}

    vpcs = ec2.describe_vpcs(Filters=filters if vpc_id else []).get("Vpcs", [])
    for v in vpcs:
        has_flow_logs = check_flow_logs(ec2, v["VpcId"])
        tags = {t["Key"]: t["Value"] for t in v.get("Tags", [])}
        topo["vpcs"].append({
            "id": v["VpcId"], "cidr": v["CidrBlock"],
            "is_default": v.get("IsDefault", False),
            "name": tags.get("Name", v["VpcId"]),
            "has_flow_logs": has_flow_logs,
        })
        if not has_flow_logs:
            topo["findings"].append({
                "type": "NO_FLOW_LOGS", "severity": "HIGH",
                "resource": v["VpcId"],
                "detail": f"VPC {v['VpcId']} ({v['CidrBlock']}) has no flow logs — network traffic is invisible",
            })

    vpc_ids = [v["id"] for v in topo["vpcs"]]
    sub_filters = [{"Name": "vpc-id", "Values": vpc_ids}] if vpc_ids else []
    subnets = ec2.describe_subnets(Filters=sub_filters).get("Subnets", [])

    # Get IGW-routed subnets
    rts = ec2.describe_route_tables(Filters=sub_filters).get("RouteTables", [])
    igw_routed_subnets = set()
    for rt in rts:
        has_igw_route = any(
            r.get("GatewayId", "").startswith("igw-") and r.get("DestinationCidrBlock") == "0.0.0.0/0"
            for r in rt.get("Routes", [])
        )
        if has_igw_route:
            for assoc in rt.get("Associations", []):
                if assoc.get("SubnetId"):
                    igw_routed_subnets.add(assoc["SubnetId"])

    for s in subnets:
        tags = {t["Key"]: t["Value"] for t in s.get("Tags", [])}
        ip_info = check_ip_exhaustion(ec2, s["SubnetId"], s["CidrBlock"])
        is_public = s["SubnetId"] in igw_routed_subnets or s.get("MapPublicIpOnLaunch", False)

        subnet_entry = {
            "id": s["SubnetId"], "vpc": s["VpcId"],
            "cidr": s["CidrBlock"], "az": s["AvailabilityZone"],
            "is_public": is_public,
            "name": tags.get("Name", s["SubnetId"]),
            "ip_available": ip_info["available"],
            "ip_total": ip_info["total"],
            "ip_pct_free": ip_info["pct_free"],
        }
        topo["subnets"].append(subnet_entry)

        # IP exhaustion check (<20% free)
        if ip_info["pct_free"] < 20 and ip_info["total"] > 5:
            topo["findings"].append({
                "type": "IP_EXHAUSTION", "severity": "HIGH",
                "resource": s["SubnetId"],
                "detail": (f"Subnet {tags.get('Name', s['SubnetId'])} ({s['CidrBlock']}) "
                           f"is {100 - ip_info['pct_free']:.0f}% full — "
                           f"only {ip_info['available']} of {ip_info['total']} IPs available"),
            })

        # Public subnet with running instances
        if is_public:
            instances = get_instances_in_subnet(ec2, s["SubnetId"])
            if instances:
                topo["findings"].append({
                    "type": "PUBLIC_SUBNET_INSTANCES", "severity": "CRITICAL",
                    "resource": s["SubnetId"],
                    "detail": (f"Public subnet {tags.get('Name', s['SubnetId'])} has "
                               f"{len(instances)} running instance(s) with direct IGW route: "
                               f"{', '.join(instances[:4])}"),
                })

    # IGWs, NAT GWs, peering, endpoints
    for igw in ec2.describe_internet_gateways(
            Filters=[{"Name": "attachment.vpc-id", "Values": vpc_ids}] if vpc_ids else []
    ).get("InternetGateways", []):
        topo["igws"].append({"id": igw["InternetGatewayId"]})

    for ng in ec2.describe_nat_gateways(Filters=sub_filters).get("NatGateways", []):
        topo["nat_gws"].append({"id": ng["NatGatewayId"], "subnet": ng["SubnetId"],
                                 "state": ng["State"]})

    for ep in ec2.describe_vpc_endpoints(Filters=sub_filters).get("VpcEndpoints", []):
        topo["endpoints"].append({"service": ep["ServiceName"], "type": ep["VpcEndpointType"]})

    return topo


def build_ascii_diagram(topo: dict) -> str:
    lines = []
    for vpc in topo["vpcs"]:
        flow_warn = f" {YELLOW}⚠ NO FLOW LOGS{RESET}" if not vpc["has_flow_logs"] else ""
        lines.append(f"┌─ VPC: {vpc['name']} ({vpc['id']}) {vpc['cidr']}{flow_warn}")

        igw_ids = [i["id"] for i in topo["igws"]]
        if igw_ids:
            lines.append(f"│  ├─ 🌐 Internet Gateway: {igw_ids[0]}")

        nat_ids = [n["id"] for n in topo["nat_gws"] if n["state"] == "available"]
        if nat_ids:
            lines.append(f"│  ├─ 🔀 NAT Gateway: {nat_ids[0]}")

        pub_subs = [s for s in topo["subnets"] if s["vpc"] == vpc["id"] and s["is_public"]]
        priv_subs = [s for s in topo["subnets"] if s["vpc"] == vpc["id"] and not s["is_public"]]

        if pub_subs:
            lines.append(f"│  ├─ PUBLIC subnets ({len(pub_subs)}):")
            for s in pub_subs[:4]:
                warn = f" {RED}⚠ {100-s['ip_pct_free']:.0f}% FULL{RESET}" if s["ip_pct_free"] < 20 else ""
                lines.append(f"│  │    {s['name']} {s['cidr']} ({s['az']}){warn}")

        if priv_subs:
            lines.append(f"│  └─ PRIVATE subnets ({len(priv_subs)}):")
            for s in priv_subs[:4]:
                warn = f" {RED}⚠ {100-s['ip_pct_free']:.0f}% FULL{RESET}" if s["ip_pct_free"] < 20 else ""
                lines.append(f"       {s['name']} {s['cidr']} ({s['az']}){warn}")

        endpoints = [e["service"].split(".")[-1] for e in topo["endpoints"]]
        if endpoints:
            lines.append(f"│  └─ VPC Endpoints: {', '.join(endpoints[:5])}")
        lines.append("")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="AWS VPC Network Analyzer")
    parser.add_argument("--vpc-id", help="Scope to a specific VPC")
    parser.add_argument("--profile", help="AWS named profile")
    parser.add_argument("--region", default=os.getenv("AWS_REGION", "us-east-1"))
    parser.add_argument("--output", help="Save report (.md or .html)")
    args = parser.parse_args()

    print(f"\n{BOLD}[*] AWS VPC Network Analyzer{RESET} | Region: {args.region}\n")
    session = validate_credentials(args.profile)
    ec2 = session.client("ec2", region_name=args.region)

    with Spinner("Fetching VPC topology..."):
        topo = fetch_topology(ec2, args.vpc_id)

    log.info("VPCs: %d | Subnets: %d | IGWs: %d | NAT GWs: %d | Findings: %d",
             len(topo["vpcs"]), len(topo["subnets"]),
             len(topo["igws"]), len(topo["nat_gws"]), len(topo["findings"]))

    ascii_diagram = build_ascii_diagram(topo)
    print("\n" + ascii_diagram)

    if topo["findings"]:
        print(f"\n{BOLD}Automatic Findings ({len(topo['findings'])}):{RESET}")
        for f in topo["findings"]:
            color = RED if f["severity"] == "CRITICAL" else YELLOW
            print(f"  {color}[{f['severity']}]{RESET} {f['detail']}")

    print(f"\n[*] Running AI network analysis...")
    context = (f"ASCII Topology:\n{ascii_diagram}\n\n"
               f"Findings:\n{json.dumps(topo['findings'], indent=2)}\n\n"
               f"Full topology:\n{json.dumps({k: v for k, v in topo.items() if k != 'findings'}, indent=2, default=str)[:5000]}")
    analysis = ask_groq(SYSTEM_PROMPT, context, max_tokens=2048)

    report = "\n".join([
        "# AWS VPC Network Analysis",
        f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}",
        "", "## Topology", "```", ascii_diagram, "```",
        "", "## Automatic Findings",
        *[f"- [{f['severity']}] {f['detail']}" for f in topo["findings"]],
        "", "## AI Analysis", "", analysis,
    ])
    print("\n" + "=" * 60)
    print(report)

    if args.output:
        if args.output.endswith(".html"):
            Path(args.output).write_text(f"<html><body><pre>{report}</pre></body></html>")
        else:
            Path(args.output).write_text(report)
        log.info("Report saved to %s", args.output)


if __name__ == "__main__":
    main()
