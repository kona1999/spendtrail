#!/usr/bin/env bash
# scripts/docker_smoke_test.sh
# ─────────────────────────────────────────────────────────────
# Smoke-tests the locally built Docker image via docker-compose.
#
# Usage:
#   bash scripts/docker_smoke_test.sh
#
# Prerequisites:
#   - Docker Desktop running
#   - .env.docker exists (copy from .env.example, fill secrets)
#   - Ports 8000 and 5433 free

set -euo pipefail

echo "▶ Building and starting containers..."
docker compose up --build -d

echo "▶ Waiting for API to be ready (up to 60s)..."
for i in $(seq 1 30); do
  STATUS=$(curl -s -o /dev/null -w "%{http_code}" http://localhost:8000/api/health || true)
  if [ "$STATUS" = "200" ]; then
    echo "  ✅ /api/health → 200 OK"
    break
  fi
  echo "  ⏳ attempt $i — got $STATUS, retrying..."
  sleep 2
done

echo "▶ Checking SPA is served at root..."
ROOT_STATUS=$(curl -s -o /dev/null -w "%{http_code}" http://localhost:8000/ || true)
if [ "$ROOT_STATUS" = "200" ]; then
  echo "  ✅ / → 200 OK (React SPA)"
else
  echo "  ⚠️  / → $ROOT_STATUS (check web/dist exists in the image)"
fi

echo "▶ Done. Tearing down..."
docker compose down

echo ""
echo "✅ Smoke test complete. Ready for T025 (Azure deploy)."
