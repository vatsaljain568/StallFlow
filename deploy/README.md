# Deployment (AWS, ap-southeast-2)

One EC2 `t3.small` runs Caddy, the API and the worker with Docker Compose. The database is a
private RDS PostgreSQL 16 `db.t4g.micro`. Organisers sign in with Cognito. Container logs go to
the CloudWatch log group `/stallflow` (kept 7 days). Secrets are SecureString values in Systems
Manager Parameter Store under `/stallflow/`.

No SSH port is open. The server runs `deploy/up.sh` at every boot (EC2 user data), and its output
is in the instance console log. Changes to the server are made with an AWS sign-in.

## Update the live site

Push to `main`, then reboot the EC2 instance `stallflow`. The console log ends with
`STALLFLOW-DEPLOY-OK` or `STALLFLOW-DEPLOY-FAILED`.

## Cost and limits

About USD 1.51 per day (EC2, RDS, public IPv4, storage). One instance and a single-AZ database:
no failover, and the site is down during an update. RDS keeps 1 day of backups. The host name is
`<ip-with-dashes>.sslip.io`. Cognito sends at most 50 verification emails per day.

## Stop after judging

Stop (keeps data; storage and the IP address still cost money, and RDS restarts after 7 days):
stop the EC2 instance `stallflow` and the RDS database `stallflow-db`.

Delete everything, in this order:

1. Terminate the EC2 instance `stallflow`, then release its Elastic IP.
2. Delete RDS `stallflow-db` (skip the final snapshot if the data is not needed).
3. Delete security groups `stallflow-db`, then `stallflow-web`.
4. Delete the Cognito domain, then the user pool `stallflow`.
5. Delete IAM role and instance profile `stallflow-ec2`, log group `/stallflow`, and the
   `/stallflow/*` parameters.
6. Delete the budget `stallflow-10usd`.
