# Example Output — VPC Network Analyzer

```
[*] AWS VPC Network Analyzer | Region: us-east-1

  ✓  Fetching VPC topology...

┌─ VPC: prod-vpc (vpc-0abc1234) 10.0.0.0/16 ⚠ NO FLOW LOGS
│  ├─ 🌐 Internet Gateway: igw-0def5678
│  ├─ 🔀 NAT Gateway: nat-0ghi9012
│  ├─ PUBLIC subnets (2):
│  │    public-us-east-1a 10.0.1.0/24 (us-east-1a)
│  │    public-us-east-1b 10.0.2.0/24 (us-east-1b)
│  └─ PRIVATE subnets (4):
       private-app-1a 10.0.10.0/24 (us-east-1a)
       private-app-1b 10.0.11.0/24 (us-east-1b)
       private-db-1a 10.0.20.0/28 (us-east-1a) ⚠ 87% FULL
       private-db-1b 10.0.21.0/28 (us-east-1b)
│  └─ VPC Endpoints: s3, dynamodb

┌─ VPC: staging-vpc (vpc-0xyz9876) 10.1.0.0/16 ⚠ NO FLOW LOGS

10:01:45 [INFO] VPCs: 2 | Subnets: 8 | IGWs: 2 | NAT GWs: 1 | Findings: 3

Automatic Findings (3):
  [HIGH] VPC vpc-0abc1234 (10.0.0.0/16) has no flow logs — network traffic is invisible
  [HIGH] Subnet private-db-1a (10.0.20.0/28) is 87% full — only 2 of 11 IPs available
  [CRITICAL] Public subnet public-us-east-1a has 3 running instance(s) with direct IGW route: bastion-01, legacy-api, old-worker

## AI Analysis

CRITICAL: public-us-east-1a contains 3 running instances with direct internet routing.
legacy-api and old-worker should NOT be in a public subnet.
Move them to private subnets and route outbound via the existing NAT gateway.

HIGH: private-db-1a is 87% full — you have 2 IPs left.
If any new RDS replica or DB migration pod tries to start, it will fail.
Fix: Create a new subnet private-db-1a-extended 10.0.22.0/24 and update the DB subnet group.
```
