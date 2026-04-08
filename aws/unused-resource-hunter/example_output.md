# Example Output — Unused Resource Hunter

```
[*] AWS Unused Resource Hunter | Region: us-east-1 | Min age: 7d

  ✓  Scanning stopped EC2 instances (>7d)...
  ✓  Scanning unattached EBS volumes...
  ✓  Scanning unassociated Elastic IPs...
  ✓  Scanning empty load balancers...
  ✓  Scanning idle RDS instances (CloudWatch 7d)...

10:15:33 [INFO] Found 8 unused resources | ~$198.15/mo | 5 untagged

[RDS_IDLE] prod-analytics-db — $50.00/mo
  db.t3.medium MySQL avg_connections=0 (7d)
  Delete: aws rds create-db-snapshot --db-instance-identifier prod-analytics-db \
            --db-snapshot-identifier prod-analytics-db-final && \
          aws rds delete-db-instance --db-instance-identifier prod-analytics-db \
            --skip-final-snapshot

[LB_EMPTY] old-migration-alb — $18.00/mo ⚠ missing tags: Environment Owner
  application LB with no healthy targets
  Delete: aws elbv2 delete-load-balancer --load-balancer-arn arn:aws:elasticloadbalancing:...

[EBS_UNATTACHED] vol-0abc1234 — $15.00/mo ⚠ missing tags: Name Environment Owner
  150 GB gp2
  Delete: aws ec2 delete-volume --volume-id vol-0abc1234 --region us-east-1

[ELASTIC_IP] 54.210.x.x — $3.65/mo ⚠ missing tags: Name Environment Owner
  unassociated EIP 54.210.x.x
  Delete: aws ec2 release-address --allocation-id eipalloc-0abc123 --region us-east-1

TOTAL ESTIMATED MONTHLY WASTE: $198.15

## AI Cost Optimization Plan

Priority 1: prod-analytics-db ($50/mo) — INVESTIGATE BEFORE DELETING
  The name suggests this was used for analytics. Check if any BI tools still query it.
  Verify no scheduled reports run against it.

Priority 2: old-migration-alb ($18/mo) — SAFE TO DELETE
  No targets, name suggests it was used for a one-time migration. Delete immediately.

TOTAL ESTIMATED MONTHLY SAVINGS: $198.15
```

## CSV Export (`--export findings.csv`)

```csv
type,id,name,detail,est_monthly_cost,missing_tags,delete_cmd
RDS_IDLE,prod-analytics-db,prod-analytics-db,db.t3.medium MySQL,50.0,,aws rds delete-db-instance ...
LB_EMPTY,old-migration-alb,old-migration-alb,application LB,18.0,Environment Owner,aws elbv2 delete-load-balancer ...
EBS_UNATTACHED,vol-0abc1234,vol-0abc1234,150 GB gp2,15.0,Name Environment Owner,aws ec2 delete-volume ...
```
