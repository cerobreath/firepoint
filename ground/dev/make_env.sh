#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
if [ -f .env ]; then
  echo ".env already exists, left untouched"
  exit 0
fi
token() { python3 -c "import secrets; print(secrets.token_urlsafe(24))"; }
umask 077
sed \
  -e "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$(token)|" \
  -e "s|^S3_SECRET_KEY=.*|S3_SECRET_KEY=$(token)|" \
  -e "s|^GRAFANA_ADMIN_PASSWORD=.*|GRAFANA_ADMIN_PASSWORD=$(token)|" \
  -e "s|^FP_OPERATOR_TOKENS=.*|FP_OPERATOR_TOKENS=operator:$(token)|" \
  .env.example > .env
echo ".env created with random local secrets (operator token: grep FP_OPERATOR_TOKENS .env)"
