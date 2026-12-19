#!/bin/bash
# Run on the server as root: pull main, write prod.env from Parameter Store, migrate, restart.
set -euo pipefail
cd "$(dirname "$0")"
export AWS_DEFAULT_REGION=ap-southeast-2
param() { aws ssm get-parameter --with-decryption --name "/stallflow/$1" --query Parameter.Value --output text; }

git -C .. pull --ff-only
host=$(param site-host)
umask 077
cat > prod.env <<ENV
APP_ENV=production
DATABASE_URL=$(param database-url)
PUBLIC_ORIGIN=https://$host
SESSION_SECRET=$(param session-secret)
COGNITO_REGION=ap-southeast-2
COGNITO_USER_POOL_ID=$(param cognito-user-pool-id)
COGNITO_CLIENT_ID=$(param cognito-client-id)
ENV
echo "SITE_HOST=$host" > .env

compose() { docker compose -f docker-compose.prod.yml "$@"; }
compose build api
compose run --rm api alembic upgrade head
compose up -d --remove-orphans
# Caddy reads its config when the container starts, which can be before the pull above.
compose up -d --force-recreate --no-deps caddy
compose ps
