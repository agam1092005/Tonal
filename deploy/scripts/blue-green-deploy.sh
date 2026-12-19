#!/usr/bin/env bash
# Zero-downtime Blue-Green deployment script for Tonal backend (Docker Compose).
#
# Usage:
#   ./deploy/scripts/blue-green-deploy.sh            # Deploy new image to idle slot and switch traffic
#   ./deploy/scripts/blue-green-deploy.sh --rollback # Switch Nginx back to the previous slot
set -euo pipefail

COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.prod.yml}"
NGINX_DIR="deploy/nginx"
ACTIVE_CONF="${NGINX_DIR}/active-upstream.conf"
HEALTH_RETRIES="${HEALTH_RETRIES:-20}"
HEALTH_INTERVAL="${HEALTH_INTERVAL:-3}"

get_active_color() {
  if grep -q "backend-green" "${ACTIVE_CONF}"; then
    echo "green"
  else
    echo "blue"
  fi
}

get_idle_color() {
  if [[ "$1" == "blue" ]]; then
    echo "green"
  else
    echo "blue"
  fi
}

switch_traffic() {
  local target_color="$1"
  cp "${NGINX_DIR}/upstream-${target_color}.conf" "${ACTIVE_CONF}"
  docker compose -f "${COMPOSE_FILE}" exec -T nginx nginx -t
  docker compose -f "${COMPOSE_FILE}" exec -T nginx nginx -s reload
  echo "[blue-green] Traffic switched to backend-${target_color}"
}

wait_for_health() {
  local service="backend-$1"
  for ((i = 1; i <= HEALTH_RETRIES; i++)); do
    if docker compose -f "${COMPOSE_FILE}" exec -T "${service}" curl -sf http://localhost:8000/api/health/ >/dev/null 2>&1; then
      echo "[blue-green] ${service} is healthy (attempt ${i}/${HEALTH_RETRIES})"
      return 0
    fi
    echo "[blue-green] Waiting for ${service} health (${i}/${HEALTH_RETRIES})..."
    sleep "${HEALTH_INTERVAL}"
  done
  echo "[blue-green] ERROR: ${service} failed health check after ${HEALTH_RETRIES} attempts" >&2
  return 1
}

ACTIVE=$(get_active_color)
TARGET=$(get_idle_color "${ACTIVE}")

if [[ "${1:-}" == "--rollback" ]]; then
  echo "[blue-green] Rolling back from ${ACTIVE} -> ${TARGET}"
  docker compose -f "${COMPOSE_FILE}" --profile "${TARGET}" up -d "backend-${TARGET}"
  wait_for_health "${TARGET}"
  switch_traffic "${TARGET}"
  exit 0
fi

echo "[blue-green] Active slot: ${ACTIVE} | Deploying to idle slot: ${TARGET}"

# 1. Build/pull the latest image for the target slot
docker compose -f "${COMPOSE_FILE}" --profile "${TARGET}" build "backend-${TARGET}"

# 2. Run backward-compatible database migrations once before switching traffic
echo "[blue-green] Running migrations as a one-off job..."
docker compose -f "${COMPOSE_FILE}" --profile "${TARGET}" run --rm "backend-${TARGET}" python manage.py migrate --noinput

# 3. Start the idle slot container
docker compose -f "${COMPOSE_FILE}" --profile "${TARGET}" up -d "backend-${TARGET}"

# 4. Gate cutover on real health check (/api/health/ checks DB + Redis)
if ! wait_for_health "${TARGET}"; then
  echo "[blue-green] Aborting cutover; keeping traffic on ${ACTIVE}" >&2
  docker compose -f "${COMPOSE_FILE}" --profile "${TARGET}" stop "backend-${TARGET}"
  exit 1
fi

# 5. Reload Nginx to route new requests & WebSockets to target slot
switch_traffic "${TARGET}"

# 6. Refresh Celery worker with the new image
docker compose -f "${COMPOSE_FILE}" up -d worker

# 7. Keep previous slot stopped (fast rollback via --rollback)
echo "[blue-green] Stopping previous slot: backend-${ACTIVE}"
docker compose -f "${COMPOSE_FILE}" --profile "${ACTIVE}" stop "backend-${ACTIVE}"

echo "[blue-green] Deployment complete! Active slot is now: ${TARGET}"
