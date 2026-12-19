#!/usr/bin/env bash
# Runtime smoke test of the PRODUCTION compose stack: builds the production images,
# migrates, waits for every container's health check, then exercises the real API.
# Needs Docker with the compose plugin. Used by the `prod-smoke` CI job.
set -euo pipefail
cd "$(dirname "$0")/.."

COMPOSE="docker compose -f docker-compose.prod.yml"
TOKEN="smoke-$(head -c 12 /dev/urandom | od -An -tx1 | tr -d ' \n')"
PASSWORD="pw$(head -c 12 /dev/urandom | od -An -tx1 | tr -d ' \n')"
BACKUP=""
[ -f .env ] && BACKUP=".env.smoke-backup" && cp .env "$BACKUP"

cleanup() {
  status=$?
  if [ $status -ne 0 ]; then
    echo "::group::compose ps / logs (failure)"; $COMPOSE ps || true; $COMPOSE logs --tail=60 || true; echo "::endgroup::"
  fi
  $COMPOSE down -v --remove-orphans >/dev/null 2>&1 || true
  if [ -n "$BACKUP" ]; then mv "$BACKUP" .env; else rm -f .env; fi
  exit $status
}
trap cleanup EXIT

cp .env.example .env
set_env() { if grep -q "^$1=" .env; then sed -i "s|^$1=.*|$1=$2|" .env; else echo "$1=$2" >> .env; fi; }
set_env POSTGRES_PASSWORD "$PASSWORD"
set_env DATABASE_URL "postgresql+psycopg://tracemind:${PASSWORD}@db:5432/tracemind"
set_env ENVIRONMENT production
set_env API_ACCESS_TOKEN "$TOKEN"
set_env CORS_ORIGINS '["http://localhost"]'

echo "== 1. build production images and start database + validation worker"
$COMPOSE up -d --build --wait db validation-runner

echo "== 2. apply migrations (one-off container, production image)"
$COMPOSE run --rm -w /workspace/backend backend alembic upgrade head

echo "== 3. start the whole stack and wait for every health check"
$COMPOSE up -d --build --wait

echo "== 4. every long-running container must report healthy"
for service in $($COMPOSE config --services); do
  id=$($COMPOSE ps -q "$service")
  state=$(docker inspect -f '{{.State.Status}}/{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "$id")
  echo "   $service: $state"
  [ "$state" = "running/healthy" ] || { echo "$service is not healthy"; exit 1; }
done

echo "== 5. application and simulator containers must not run as root"
for service in backend inventory-service payment-service order-service user-service validation-runner; do
  uid=$($COMPOSE exec -T "$service" id -u)
  echo "   $service uid=$uid"
  [ "$uid" != "0" ] || { echo "$service runs as root"; exit 1; }
done

echo "== 6. API contract"
curl -fsS http://localhost:8000/api/health | grep -q '"auth_required":true'
code=$(curl -s -o /dev/null -w '%{http_code}' -X POST http://localhost:8000/api/simulator/runs \
  -H 'Content-Type: application/json' -d '{}')
[ "$code" = "401" ] || { echo "unauthenticated write returned $code, expected 401"; exit 1; }
curl -fsS http://localhost:8000/metrics | grep -q tracemind_http_requests_total
curl -fsS http://localhost:80/ >/dev/null

echo "== 7. end-to-end: simulate, investigate, approve, validate in the isolated worker"
python3 scripts/demo.py --token "$TOKEN" --expect-action increase_db_pool_size \
  --approve "Smoke Test" --validate

echo "Production smoke test passed."
