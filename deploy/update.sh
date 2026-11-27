#!/usr/bin/env bash
# Обновить стенд до последней версии из main:   bash /opt/ai_mechanik/deploy/update.sh
# Перестроить индекс (после смены PDF или модели эмбеддингов):   REINDEX=1 bash /opt/ai_mechanik/deploy/update.sh
# Распознать страницы-чертежи (OCR) и перестроить индекс:         OCR=1 bash /opt/ai_mechanik/deploy/update.sh
set -euo pipefail

# Всё тело в функции: скрипт обновляет свою же папку (git reset), bash должен прочитать его целиком заранее
main() {
APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$APP_DIR"
REPO="github.com/Elenaevolvecode/ai_mechanik.git"
BR="${APP_BRANCH:-main}"
if ! GIT_TERMINAL_PROMPT=0 git fetch -q "https://$REPO" "$BR" 2>/dev/null; then
  # приватный репозиторий: нужен токен GitHub (только чтение), на диск не сохраняется
  [ -n "${GITHUB_TOKEN:-}" ] || { read -rsp "Токен GitHub (символы не отображаются): " GITHUB_TOKEN; echo; }
  GIT_TERMINAL_PROMPT=0 git fetch -q "https://x-access-token:${GITHUB_TOKEN}@$REPO" "$BR" || { echo "Не удалось скачать обновление: проверьте токен"; exit 1; }
fi
git reset -q --hard FETCH_HEAD
git rev-parse --short HEAD > backend/app/VERSION   # версия кода видна в /api/health
# приватный ai_mech (PDF и материалы задачи): обновить, если стенд берёт материалы оттуда
MAN_DIR="$(grep '^MANUALS_HOST_DIR=' deploy/.env 2>/dev/null | cut -d= -f2- || true)"
if [ -n "$MAN_DIR" ] && [ -d "$MAN_DIR/.git" ]; then
  MREPO="github.com/Elenaevolvecode/ai_mech.git"
  if ! GIT_TERMINAL_PROMPT=0 git -C "$MAN_DIR" fetch -q "https://$MREPO" main 2>/dev/null; then
    [ -n "${GITHUB_TOKEN:-}" ] || { read -rsp "Токен GitHub для ai_mech (символы не отображаются): " GITHUB_TOKEN; echo; }
    GIT_TERMINAL_PROMPT=0 git -C "$MAN_DIR" fetch -q "https://x-access-token:${GITHUB_TOKEN}@$MREPO" main || { echo "Не удалось обновить ai_mech: проверьте токен"; exit 1; }
  fi
  git -C "$MAN_DIR" reset -q --hard FETCH_HEAD
fi
unset GITHUB_TOKEN
bash deploy/materials.sh
cd deploy
docker compose build -q
if [ "${OCR:-0}" = "1" ]; then  # распознать страницы-картинки (~5 минут), затем обязательно перестроить индекс
  docker compose run --rm --no-deps app python scripts/ocr_pages.py
  REINDEX=1
fi
if [ "${REINDEX:-0}" = "1" ]; then
  docker compose run --rm --no-deps app python scripts/build_index.py
fi
docker compose up -d
sleep 3
docker compose ps --format 'table {{.Service}}\t{{.Status}}'
DOMAIN=$(grep '^DOMAIN=' .env | cut -d= -f2-)
echo "Готово: https://$DOMAIN"
}
main "$@"
