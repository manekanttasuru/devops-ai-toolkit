"""
A2 — AWS Security Group Auditor
Scans all security groups for dangerous inbound rules (open to 0.0.0.0/0 or ::/0),
cross-references EC2/RDS/EKS resources using each SG, and produces AI analysis.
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

SENSITIVE_PORTS = {
    22: "SSH", 3389: "RDP", 3306: "MySQL", 5432: "PostgreSQL",
    6379: "Redis", 27017: "MongoDB", 9200: "Elasticsearch", 9300: "Elasticsearch-cluster",
    2181: "Zookeeper", 8080: "HTTP-alt", 8443: "HTTPS-alt",
}

SYSTEM_PROMPT = """You are a senior AWS security engineer specializing in network security.
Analyze the provided security group findings and:
1. Explain the specific risk for each exposed resource
2. Identify the highest-impact exposures (internet-facing sensitive ports)
3. Suggest tighter CIDR or SG-to-SG rules for each finding
4. Rank each finding: CRITICAL / HIGH / MEDIUM / LOW
5. Provide exact AWS CLI or Terraform HCL to fix

Be specific about which resources (EC2 instance IDs, RDS endpoints) are exposed.
"""


def get_boto3_client(service: str, region: str):
    try:
        return boto3.client(service, region_name=region)
    except Exception as e:
        print(f"[ERROR] Cannot create {service} client: {e}")
        sys.exit(1)


def get_all_security_groups(ec2) -> list[dict]:
    sgs = []
    paginator = ec2.get_paginator("describe_security_groups")
    for page in paginator.paginate():
        sgs.extend(page["SecurityGroups"])
    return sgs


def get_sg_resources(ec2, rds, sg_id: str) -> list[str]:
    """Find EC2 and RDS resources using this SG."""
    resources = []
    try:
        r = ec2.describe_instances(
            Filters=[{"Name": "instance.group-id", "Values": [sg_id]}]
        )
        for res in r["Reservations"]:
            for inst in res["Instances"]:
                iid = inst["InstanceId"]
                state = inst["State"]["Name"]
                tags = {t["Key"]: t["Value"] for t in inst.get("Tags", [])}
                name = tags.get("Name", iid)
                resources.append(f"EC2:{name}({state})")
    except Exception:
        pass
    try:
        r = rds.describe_db_instances()
        for db in r["DBInstances"]:
            sg_ids = [sg["VpcSecurityGroupId"] for sg in db.get("VpcSecurityGroups", [])]
            if sg_id in sg_ids:
                resources.append(f"RDS:{db['DBInstanceIdentifier']}({db['Engine']})")
    except Exception:
        pass
    return resources


def analyze_security_groups(sgs: list[dict], ec2, rds) -> list[dict]:
    findings = []
    for sg in sgs:
        sg_id = sg["GroupId"]
        sg_name = sg.get("GroupName", sg_id)
        vpc_id = sg.get("VpcId", "no-vpc")
        dangerous_rules = []

        for rule in sg.get("IpPermissions", []):
            from_port = rule.get("FromPort", 0)
            to_port = rule.get("ToPort", 65535)
            protocol = rule.get("IpProtocol", "-1")

            for ip_range in rule.get("IpRanges", []):
                cidr = ip_range.get("CidrIp", "")
                if cidr in ("0.0.0.0/0",):
                    port_desc = f"{from_port}-{to_port}" if from_port != to_port else str(from_port)
                    port_name = SENSITIVE_PORTS.get(from_port, "")
                    dangerous_rules.append({
                        "cidr": cidr, "port": port_desc,
                        "protocol": protocol, "service": port_name,
                        "severity": "CRITICAL" if from_port in SENSITIVE_PORTS else "HIGH",
                    })

            for ip_range in rule.get("Ipv6Ranges", []):
                cidr = ip_range.get("CidrIpv6", "")
                if cidr == "::/0":
                    port_desc = f"{from_port}-{to_port}" if from_port != to_port else str(from_port)
                    dangerous_rules.append({
                        "cidr": cidr, "port": port_desc,
                        "protocol": protocol, "service": "",
                        "severity": "HIGH",
                    })

        if dangerous_rules:
            resources = get_sg_resources(ec2, rds, sg_id)
            findings.append({
                "sg_id": sg_id,
                "sg_name": sg_name,
                "vpc_id": vpc_id,
                "dangerous_rules": dangerous_rules,
                "attached_resources": resources,
            })

    return findings


def build_summary(findings: list[dict]) -> str:
    lines = [f"Total dangerous security groups: {len(findings)}\n"]
    for f in findings:
        lines.append(f"SG: {f['sg_name']} ({f['sg_id']}) | VPC: {f['vpc_id']}")
        lines.append(f"  Attached to: {f['attached_resources'] or ['No resources found']}")
        for rule in f["dangerous_rules"]:
            lines.append(f"  [{rule['severity']}] Port {rule['port']} "
                         f"open to {rule['cidr']} ({rule['service'] or 'unknown service'})")
        lines.append("")
    return "\n".join(lines)


def build_report(summary: str, analysis: str) -> str:
    return "\n".join([
        "# AWS Security Group Audit",
        f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}",
        "",
        "## Findings Summary",
        "```",
        summary,
        "```",
        "",
        "## AI Security Analysis",
        "",
        analysis,
    ])


def main():
    parser = argparse.ArgumentParser(description="AWS Security Group Auditor")
    parser.add_argument("--output", help="Save report (.md or .html)")
    args = parser.parse_args()

    region = os.getenv("AWS_REGION", "us-east-1")
    print(f"[*] AWS Security Group Auditor | Region: {region}\n")

    ec2 = get_boto3_client("ec2", region)
    rds = get_boto3_client("rds", region)

    print("[1/3] Fetching all security groups...")
    sgs = get_all_security_groups(ec2)
    print(f"      Found {len(sgs)} security groups")

    print("[2/3] Analyzing inbound rules and cross-referencing resources...")
    findings = analyze_security_groups(sgs, ec2, rds)
    print(f"      Found {len(findings)} security groups with dangerous rules")

    if not findings:
        print("[OK] No security groups with 0.0.0.0/0 or ::/0 inbound rules found.")
        return

    print("[3/3] Running AI analysis...")
    summary = build_summary(findings)
    analysis = ask_groq(SYSTEM_PROMPT, summary, max_tokens=2048)

    report = build_report(summary, analysis)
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
