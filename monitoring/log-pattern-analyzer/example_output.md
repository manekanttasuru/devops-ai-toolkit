# Example Output — Log Pattern Analyzer

```
[*] Log Pattern Analyzer

11:10:00 [INFO] Reading log file: /var/log/app/error.log
11:10:00 [INFO] Read 3842 lines from /var/log/app/error.log
11:10:00 [INFO] Processing logs in batches...
11:10:00 [INFO] Processing 19 batch(es) of 200 lines each
      Batch 19/19...
11:10:18 [INFO] Consolidating patterns and generating final report...

============================================================

[CRITICAL] DatabaseConnectionTimeout
  Frequency: ~180 occurrences
  Root cause: Connection pool exhausted — max_connections=100 reached under load spike
  Investigate:
    1. Check db_connections metric in Grafana
    2. Review pg_stat_activity for long-running queries
    3. Increase pool size or add connection pooler (PgBouncer)
  Example: ERROR 2025-01-15T11:08:43Z - connection timeout after 30s: pool exhausted

[HIGH] AuthTokenExpiredMidRequest
  Frequency: ~94 occurrences
  Root cause: JWT tokens expiring while long-running requests are in flight (>15 min)
  Investigate:
    1. Increase token TTL or implement token refresh mid-request
    2. Check if background job requests are using short-lived tokens
  Example: WARN 2025-01-15T10:52:11Z - token expired during S3 presigned URL generation

[HIGH] S3ThrottlingError
  Frequency: ~47 occurrences
  Root cause: S3 PUT requests hitting prefix-level throttle (>3500 req/s)
  Investigate:
    1. Add random prefix to S3 keys to distribute across partitions
    2. Implement exponential backoff with jitter
  Example: ERROR boto3 S3 SlowDown: Please reduce your request rate.

[MEDIUM] NullPointerInCartService
  Frequency: ~23 occurrences
  Root cause: cart_items list not initialized when user session missing
  Investigate:
    1. Check CartService.get_items() for null guard
    2. Correlate with session expiry events
  Example: WARN NullPointerException at cart_service.py:142 get_items()

============================================================

  PATTERN SEVERITY SUMMARY
  ──────────────────────────────────────
  CRITICAL    █ 1
  HIGH        ██ 2
  MEDIUM      █ 1

    Execution time: 18.3s
```

## With `--tail 500 --min-severity HIGH`

```
$ python main.py --file app.log --tail 500 --min-severity HIGH

11:11:00 [INFO] Using last 500 lines (--tail 500)
11:11:00 [INFO] Processing 2 batch(es) of 200 lines each
11:11:04 [INFO] Filtered to HIGH and above

[CRITICAL] DatabaseConnectionTimeout
  Frequency: ~22 occurrences
  ...

[HIGH] AuthTokenExpiredMidRequest
  Frequency: ~11 occurrences
  ...
```

## With `--cloudwatch-group`

```
$ python main.py --cloudwatch-group /aws/ecs/payment-service --hours 6

11:12:00 [INFO] Fetching CloudWatch logs: /aws/ecs/payment-service
11:12:03 [INFO] Fetched 1247 log lines from CloudWatch
```
