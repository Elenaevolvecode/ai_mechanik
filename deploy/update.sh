#!/usr/bin/env bash
# Обновить стенд до последней версии из main:   bash /opt/ai_mechanik/deploy/update.sh
# Перестроить индекс (после смены PDF или модели эмбеддингов):   REINDEX=1 bash /opt/ai_mechanik/deploy/update.sh
set -euo pipefail
APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$APP_DIR"
git fetch -q origin "${APP_BRANCH:-main}" && git reset -q --hard FETCH_HEAD
cd deploy
docker compose build -q
if [ "${REINDEX:-0}" = "1" ]; then
  docker compose run --rm --no-deps app python scripts/build_index.py
fi
docker compose up -d
sleep 3
docker compose ps --format 'table {{.Service}}\t{{.Status}}'
DOMAIN=$(grep '^DOMAIN=' .env | cut -d= -f2-)
echo "Готово: https://$DOMAIN"
