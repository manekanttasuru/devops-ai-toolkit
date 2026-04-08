# Example Output — Security Group Auditor

```
[*] AWS Security Group Auditor | Region: us-east-1

  ✓  Fetching all security groups...
  ✓  Analyzing rules and cross-referencing resources...

[CRITICAL] INGRESS | SG: web-tier (sg-0abc1234) | Port: SSH (22) | CIDR: 0.0.0.0/0
  Attached to: EC2:prod-web-01(running), EC2:prod-web-02(running)
  To fix: aws ec2 revoke-security-group-ingress --group-id sg-0abc1234 \
          --protocol tcp --port 22-22 --cidr 0.0.0.0/0

[CRITICAL] INGRESS | SG: db-tier (sg-0def5678) | Port: MySQL/RDS (3306) | CIDR: 0.0.0.0/0
  Attached to: RDS:prod-mysql-01
  To fix: aws ec2 revoke-security-group-ingress --group-id sg-0def5678 \
          --protocol tcp --port 3306-3306 --cidr 0.0.0.0/0

[MEDIUM] EGRESS (ALL) | SG: app-tier (sg-0ghi9012) | Port: ALL | CIDR: 0.0.0.0/0
  Attached to: EC2:api-server(running)
  To fix: aws ec2 revoke-security-group-egress --group-id sg-0ghi9012 \
          --protocol -1 --port 0-0 --cidr 0.0.0.0/0

[LOW] N/A (ORPHANED) | SG: old-migration-sg (sg-0jkl3456) | Port: N/A | CIDR: N/A
  ORPHANED — no resources use this SG
  To fix: aws ec2 delete-security-group --group-id sg-0jkl3456

## AI Analysis

CRITICAL: SSH port 22 on sg-0abc1234 is exposed to the entire internet.
Two production web servers are directly reachable for brute-force attacks.
Restrict to bastion host or VPN CIDR:
  aws ec2 authorize-security-group-ingress --group-id sg-0abc1234 \
    --protocol tcp --port 22 --cidr 10.0.0.0/8
```
