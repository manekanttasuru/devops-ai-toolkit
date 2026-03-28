"""
A3 — AWS VPC Network Analyzer
Fetches complete VPC topology and uses AI to identify misconfigurations,
insecure routing, and missing network controls. Includes ASCII diagram.
"""

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

import boto3
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from shared.llm_client import ask_groq

load_dotenv()

SYSTEM_PROMPT = """You are a senior AWS network engineer with deep expertise in VPC architecture.
Analyze the provided VPC topology and:
1. Identify misconfigurations:
   - Public subnets with direct IGW routing to sensitive resources (DB, cache)
   - Missing NAT gateways for private subnets needing outbound internet
   - VPC peering routes too broad (entire CIDR vs specific subnets)
   - NACLs conflicting with or bypassing security group rules
   - Missing VPC endpoints for S3/DynamoDB (data traverses internet)
   - Subnets larger than /24 in production environments
2. Explain each finding clearly
3. Provide specific route table changes, NACL rules, or VPC endpoint configurations
4. Include an ASCII architecture diagram of the VPC topology
5. Rank findings: CRITICAL / HIGH / MEDIUM / LOW

Include the ASCII diagram at the top of your response.
"""


def get_ec2(region: str, vpc_id: str | None = None):
    try:
        client = boto3.client("ec2", region_name=region)
        return client
    except Exception as e:
        print(f"[ERROR] {e}")
        sys.exit(1)


def fetch_topology(ec2, vpc_id: str | None) -> dict:
    filters = [{"Name": "vpc-id", "Values": [vpc_id]}] if vpc_id else []

    topology = {"vpcs": [], "subnets": [], "route_tables": [],
                "igws": [], "nat_gws": [], "peering": [],
                "endpoints": [], "nacls": []}

    # VPCs
    vpc_filter = [{"Name": "vpc-id", "Values": [vpc_id]}] if vpc_id else []
    vpcs = ec2.describe_vpcs(Filters=vpc_filter).get("Vpcs", [])
    for v in vpcs:
        topology["vpcs"].append({
            "id": v["VpcId"],
            "cidr": v["CidrBlock"],
            "is_default": v.get("IsDefault", False),
            "tags": {t["Key"]: t["Value"] for t in v.get("Tags", [])},
        })

    # Subnets
    subnets = ec2.describe_subnets(Filters=filters).get("Subnets", [])
    for s in subnets:
        topology["subnets"].append({
            "id": s["SubnetId"],
            "vpc": s["VpcId"],
            "cidr": s["CidrBlock"],
            "az": s["AvailabilityZone"],
            "public_ip_on_launch": s.get("MapPublicIpOnLaunch", False),
            "tags": {t["Key"]: t["Value"] for t in s.get("Tags", [])},
        })

    # Route Tables
    rts = ec2.describe_route_tables(Filters=filters).get("RouteTables", [])
    for rt in rts:
        routes = []
        for r in rt.get("Routes", []):
            routes.append({
                "dest": r.get("DestinationCidrBlock", r.get("DestinationIpv6CidrBlock", "")),
                "target": (r.get("GatewayId") or r.get("NatGatewayId") or
                           r.get("VpcPeeringConnectionId") or r.get("NetworkInterfaceId") or "local"),
            })
        assocs = [a.get("SubnetId", "main") for a in rt.get("Associations", [])]
        topology["route_tables"].append({
            "id": rt["RouteTableId"],
            "vpc": rt["VpcId"],
            "routes": routes,
            "associated_subnets": assocs,
        })

    # Internet Gateways
    igws = ec2.describe_internet_gateways(
        Filters=[{"Name": "attachment.vpc-id", "Values": [v["id"] for v in topology["vpcs"]]}]
        if topology["vpcs"] else []
    ).get("InternetGateways", [])
    for igw in igws:
        topology["igws"].append({"id": igw["InternetGatewayId"],
                                  "attachments": [a["VpcId"] for a in igw.get("Attachments", [])]})

    # NAT Gateways
    nat_gws = ec2.describe_nat_gateways(Filters=filters).get("NatGateways", [])
    for ng in nat_gws:
        topology["nat_gws"].append({
            "id": ng["NatGatewayId"],
            "subnet": ng["SubnetId"],
            "state": ng["State"],
            "vpc": ng.get("VpcId", ""),
        })

    # VPC Peering
    peering = ec2.describe_vpc_peering_connections().get("VpcPeeringConnections", [])
    for p in peering:
        topology["peering"].append({
            "id": p["VpcPeeringConnectionId"],
            "requester": p["RequesterVpcInfo"]["VpcId"],
            "accepter": p["AccepterVpcInfo"]["VpcId"],
            "status": p["Status"]["Code"],
        })

    # VPC Endpoints
    endpoints = ec2.describe_vpc_endpoints(Filters=filters).get("VpcEndpoints", [])
    for ep in endpoints:
        topology["endpoints"].append({
            "id": ep["VpcEndpointId"],
            "service": ep["ServiceName"],
            "type": ep["VpcEndpointType"],
            "vpc": ep["VpcId"],
        })

    # NACLs
    nacls = ec2.describe_network_acls(Filters=filters).get("NetworkAcls", [])
    for nacl in nacls:
        entries = [{"rule": e["RuleNumber"], "action": e["RuleAction"],
                    "cidr": e.get("CidrBlock", ""), "protocol": e.get("Protocol", ""),
                    "egress": e["Egress"]}
                   for e in nacl.get("Entries", [])]
        topology["nacls"].append({
            "id": nacl["NetworkAclId"],
            "vpc": nacl["VpcId"],
            "is_default": nacl.get("IsDefault", False),
            "entries": entries[:10],
        })

    return topology


def build_report(topology: dict, analysis: str) -> str:
    return "\n".join([
        "# AWS VPC Network Analysis",
        f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}",
        f"VPCs: {len(topology['vpcs'])} | Subnets: {len(topology['subnets'])} | "
        f"Route Tables: {len(topology['route_tables'])}",
        "",
        "## AI Analysis & Architecture",
        "",
        analysis,
        "",
        "## Raw Topology Data",
        "```json",
        json.dumps(topology, indent=2, default=str)[:3000],
        "```",
    ])


def main():
    parser = argparse.ArgumentParser(description="AWS VPC Network Analyzer")
    parser.add_argument("--vpc-id", help="Scope to a specific VPC ID")
    parser.add_argument("--output", help="Save report (.md or .html)")
    args = parser.parse_args()

    region = os.getenv("AWS_REGION", "us-east-1")
    print(f"[*] AWS VPC Network Analyzer | Region: {region}\n")

    ec2 = get_ec2(region)

    print("[1/3] Fetching VPC topology...")
    topology = fetch_topology(ec2, args.vpc_id)
    print(f"      VPCs: {len(topology['vpcs'])}, Subnets: {len(topology['subnets'])}, "
          f"Route Tables: {len(topology['route_tables'])}, NAT GWs: {len(topology['nat_gws'])}")

    print("[2/3] Preparing topology for AI analysis...")
    topo_text = json.dumps(topology, indent=2, default=str)

    print("[3/3] Running AI network analysis...")
    analysis = ask_groq(SYSTEM_PROMPT, topo_text[:8000], max_tokens=2048)

    report = build_report(topology, analysis)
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
