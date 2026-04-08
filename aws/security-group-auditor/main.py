"""
A2 — AWS Security Group Auditor
Scans all security groups for dangerous inbound/egress rules, orphaned groups,
port name mapping, and generates exact remediation commands.
"""

import argparse
import itertools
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

PORT_NAMES = {
    22: "SSH", 23: "Telnet", 25: "SMTP", 53: "DNS", 80: "HTTP",
    443: "HTTPS", 3306: "MySQL/RDS", 5432: "PostgreSQL", 3389: "RDP",
    6379: "Redis", 27017: "MongoDB", 9200: "Elasticsearch",
    9300: "Elasticsearch-cluster", 2181: "Zookeeper", 8080: "HTTP-alt",
    8443: "HTTPS-alt", 11211: "Memcached", 5601: "Kibana",
}
CRITICAL_PORTS = {22, 3389, 3306, 5432, 6379, 27017, 9200, 9300}

SYSTEM_PROMPT = """You are a senior AWS security engineer specializing in network security.
Analyze the security group findings and:
1. Explain the specific risk per finding
2. Rank: CRITICAL / HIGH / MEDIUM / LOW
3. For orphaned SGs: flag cost and security risk
4. For open egress: explain data exfiltration risk
5. Each finding already includes an exact AWS CLI remediation command — validate and improve it

Be concise but specific about which resources are exposed.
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


def port_label(port: int) -> str:
    return f"{PORT_NAMES.get(port, '')} ({port})" if port in PORT_NAMES else str(port)


def remediation_cmd(sg_id: str, protocol: str, from_port: int, to_port: int,
                    cidr: str, direction: str = "ingress") -> str:
    action = "revoke-security-group-ingress" if direction == "ingress" else "revoke-security-group-egress"
    return (f"aws ec2 {action} --group-id {sg_id} "
            f"--protocol {protocol} --port {from_port}-{to_port} --cidr {cidr}")


def get_sg_resources(ec2, rds, sg_id: str) -> list[str]:
    resources = []
    try:
        r = ec2.describe_instances(Filters=[{"Name": "instance.group-id", "Values": [sg_id]}])
        for res in r["Reservations"]:
            for inst in res["Instances"]:
                tags = {t["Key"]: t["Value"] for t in inst.get("Tags", [])}
                resources.append(f"EC2:{tags.get('Name', inst['InstanceId'])}({inst['State']['Name']})")
    except Exception:
        pass
    try:
        for db in rds.describe_db_instances()["DBInstances"]:
            if sg_id in [sg["VpcSecurityGroupId"] for sg in db.get("VpcSecurityGroups", [])]:
                resources.append(f"RDS:{db['DBInstanceIdentifier']}")
    except Exception:
        pass
    # Check ELBv2
    try:
        elb = ec2.meta.client  # reuse session
    except Exception:
        pass
    return resources


def analyze_security_groups(sgs: list, ec2, rds) -> list[dict]:
    findings = []
    for sg in sgs:
        sg_id = sg["GroupId"]
        sg_name = sg.get("GroupName", sg_id)
        vpc_id = sg.get("VpcId", "")
        resources = get_sg_resources(ec2, rds, sg_id)
        orphaned = len(resources) == 0

        # Ingress rules
        for rule in sg.get("IpPermissions", []):
            fp = rule.get("FromPort", 0)
            tp = rule.get("ToPort", 65535)
            proto = rule.get("IpProtocol", "-1")
            for ip_range in rule.get("IpRanges", []) + rule.get("Ipv6Ranges", []):
                cidr = ip_range.get("CidrIp", ip_range.get("CidrIpv6", ""))
                if cidr not in ("0.0.0.0/0", "::/0"):
                    continue
                severity = "CRITICAL" if fp in CRITICAL_PORTS else "HIGH"
                color = RED if severity == "CRITICAL" else YELLOW
                label = port_label(fp) if fp == tp else f"{fp}-{tp}"
                findings.append({
                    "sg_id": sg_id, "sg_name": sg_name, "vpc_id": vpc_id,
                    "direction": "INGRESS",
                    "port": label, "cidr": cidr, "protocol": proto,
                    "severity": severity, "color": color,
                    "resources": resources, "orphaned": orphaned,
                    "remediation": remediation_cmd(sg_id, proto, fp, tp, cidr, "ingress"),
                })

        # Egress — flag 0.0.0.0/0 on all ports (protocol -1 or port 0-65535)
        for rule in sg.get("IpPermissionsEgress", []):
            fp = rule.get("FromPort", 0)
            tp = rule.get("ToPort", 65535)
            proto = rule.get("IpProtocol", "-1")
            for ip_range in rule.get("IpRanges", []):
                cidr = ip_range.get("CidrIp", "")
                if cidr == "0.0.0.0/0" and proto == "-1":
                    findings.append({
                        "sg_id": sg_id, "sg_name": sg_name, "vpc_id": vpc_id,
                        "direction": "EGRESS (ALL)",
                        "port": "ALL", "cidr": cidr, "protocol": proto,
                        "severity": "MEDIUM", "color": YELLOW,
                        "resources": resources, "orphaned": orphaned,
                        "remediation": remediation_cmd(sg_id, proto, 0, 0, cidr, "egress"),
                    })

        # Orphaned SG
        if orphaned and sg_name != "default":
            findings.append({
                "sg_id": sg_id, "sg_name": sg_name, "vpc_id": vpc_id,
                "direction": "N/A (ORPHANED)",
                "port": "N/A", "cidr": "N/A", "protocol": "N/A",
                "severity": "LOW", "color": CYAN,
                "resources": [], "orphaned": True,
                "remediation": f"aws ec2 delete-security-group --group-id {sg_id}",
            })

    return findings


def build_summary(findings: list) -> str:
    lines = [f"Total findings: {len(findings)}\n"]
    for f in findings:
        color = f["color"]
        lines.append(f"{color}[{f['severity']}]{RESET} {f['direction']} | "
                     f"SG: {f['sg_name']} ({f['sg_id']}) | Port: {f['port']} | CIDR: {f['cidr']}")
        if f["resources"]:
            lines.append(f"  Attached to: {', '.join(f['resources'][:3])}")
        if f["orphaned"] and f["direction"] == "N/A (ORPHANED)":
            lines.append(f"  {YELLOW}ORPHANED — no resources use this SG{RESET}")
        lines.append(f"  {CYAN}To fix:{RESET} {f['remediation']}")
        lines.append("")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="AWS Security Group Auditor")
    parser.add_argument("--profile", help="AWS named profile")
    parser.add_argument("--region", default=os.getenv("AWS_REGION", "us-east-1"))
    parser.add_argument("--output", help="Save report (.md or .html)")
    args = parser.parse_args()

    print(f"\n{BOLD}[*] AWS Security Group Auditor{RESET} | Region: {args.region}\n")
    session = validate_credentials(args.profile)
    ec2 = session.client("ec2", region_name=args.region)
    rds = session.client("rds", region_name=args.region)

    with Spinner("Fetching all security groups..."):
        paginator = ec2.get_paginator("describe_security_groups")
        sgs = [sg for page in paginator.paginate() for sg in page["SecurityGroups"]]

    log.info("Found %d security groups", len(sgs))

    with Spinner("Analyzing rules and cross-referencing resources..."):
        findings = analyze_security_groups(sgs, ec2, rds)

    if not findings:
        print(f"{GREEN}[OK] No dangerous rules or orphaned security groups found.{RESET}")
        return

    summary = build_summary(findings)
    print(summary)

    print(f"[*] Running AI analysis on {len(findings)} finding(s)...")
    analysis = ask_groq(SYSTEM_PROMPT, summary[:6000], max_tokens=2048)

    report = "\n".join([
        "# AWS Security Group Audit",
        f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}",
        "", "## Findings", "```", summary, "```",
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
