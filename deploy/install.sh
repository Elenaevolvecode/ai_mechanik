#!/usr/bin/env bash
# Установка стенда «Цифровой механик» на чистый сервер Ubuntu 22.04/24.04 одной командой.
#
#   curl -fsSL https://raw.githubusercontent.com/Elenaevolvecode/ai_mechanik/main/deploy/install.sh -o install.sh
#   bash install.sh
#
# Скрипт спросит: токен GitHub (чтение приватного репозитория с PDF), API-ключ Yandex AI Studio и ID каталога.
# Можно передать заранее переменными окружения: GITHUB_TOKEN, YANDEX_API_KEY, YANDEX_FOLDER_ID, DOMAIN.
# Повторный запуск безопасен: обновит код, пересоберёт и перезапустит, уже введённое не спрашивает.
set -euo pipefail

BASE="${INSTALL_DIR:-/opt}"
APP_DIR="$BASE/ai_mechanik"
MAN_DIR="$BASE/ai_mech"
APP_REPO="https://github.com/Elenaevolvecode/ai_mechanik.git"
APP_BRANCH="${APP_BRANCH:-main}"
MAN_REPO="github.com/Elenaevolvecode/ai_mech.git"

say()  { printf '\n\033[1;34m==> %s\033[0m\n' "$*"; }
fail() { printf '\n\033[1;31mОШИБКА: %s\033[0m\n' "$*"; exit 1; }

[ "$(id -u)" -eq 0 ] || fail "Запустите от root: sudo bash install.sh"

say "1/7 Системные пакеты"
if ! command -v git >/dev/null || ! command -v curl >/dev/null; then
  apt-get update -qq && apt-get install -y -qq git curl ca-certificates >/dev/null
fi

say "2/7 Docker"
if ! command -v docker >/dev/null; then
  curl -fsSL https://get.docker.com | sh >/dev/null
fi
docker compose version >/dev/null 2>&1 || fail "Не установился docker compose"

say "3/7 Код приложения ($APP_DIR)"
if [ -d "$APP_DIR/.git" ]; then
  git -C "$APP_DIR" fetch -q origin "$APP_BRANCH" && git -C "$APP_DIR" reset -q --hard FETCH_HEAD
else
  git clone -q --branch "$APP_BRANCH" "$APP_REPO" "$APP_DIR"
fi

say "4/7 PDF руководств из приватного репозитория ($MAN_DIR)"
if [ -d "$MAN_DIR/.git" ] && ls "$MAN_DIR"/*.pdf >/dev/null 2>&1; then
  echo "Уже скачаны: $(ls "$MAN_DIR"/*.pdf | wc -l) PDF"
else
  if [ -z "${GITHUB_TOKEN:-}" ]; then
    echo "Нужен токен GitHub с доступом на чтение к репозиторию ai_mech (как получить — docs/ДЕПЛОЙ.md, шаг 2)."
    read -rsp "Вставьте токен GitHub (символы не отображаются) и нажмите Enter: " GITHUB_TOKEN; echo
  fi
  [ -n "$GITHUB_TOKEN" ] || fail "Токен не введён"
  rm -rf "$MAN_DIR"
  git clone -q --depth 1 "https://x-access-token:${GITHUB_TOKEN}@${MAN_REPO}" "$MAN_DIR" \
    || fail "Не удалось скачать ai_mech: проверьте токен и что у него есть доступ к репозиторию ai_mech"
  git -C "$MAN_DIR" remote set-url origin "https://${MAN_REPO}"   # токен на диске не храним
  unset GITHUB_TOKEN
  echo "Скачано PDF: $(ls "$MAN_DIR"/*.pdf | wc -l)"
fi

say "5/7 Настройки (.env)"
ENV_FILE="$APP_DIR/.env"
if [ ! -f "$ENV_FILE" ] || ! grep -q '^YANDEX_API_KEY=.\+' "$ENV_FILE" || grep -q '^YANDEX_API_KEY=ваш_' "$ENV_FILE"; then
  if [ -z "${YANDEX_API_KEY:-}" ]; then
    read -rsp "Вставьте API-ключ Yandex AI Studio (символы не отображаются) и нажмите Enter: " YANDEX_API_KEY; echo
  fi
  if [ -z "${YANDEX_FOLDER_ID:-}" ]; then
    read -rp "Введите ID каталога Yandex Cloud (b1g...): " YANDEX_FOLDER_ID
  fi
  [ -n "$YANDEX_API_KEY" ] && [ -n "$YANDEX_FOLDER_ID" ] || fail "Ключ или ID каталога не введены"
  cp "$APP_DIR/.env.example" "$ENV_FILE"
  sed -i "s|^YANDEX_API_KEY=.*|YANDEX_API_KEY=${YANDEX_API_KEY}|; s|^YANDEX_FOLDER_ID=.*|YANDEX_FOLDER_ID=${YANDEX_FOLDER_ID}|" "$ENV_FILE"
  chmod 600 "$ENV_FILE"
  unset YANDEX_API_KEY
else
  echo "Уже заполнен: $ENV_FILE"
fi

DEPLOY_ENV="$APP_DIR/deploy/.env"
if [ -z "${DOMAIN:-}" ] && [ -f "$DEPLOY_ENV" ]; then DOMAIN=$(grep '^DOMAIN=' "$DEPLOY_ENV" | cut -d= -f2- || true); fi
if [ -z "${DOMAIN:-}" ]; then
  IP=$(curl -fsS -4 https://ifconfig.me || curl -fsS -4 https://api.ipify.org) || fail "Не удалось узнать IP сервера"
  DOMAIN="${IP//./-}.sslip.io"
fi
printf 'DOMAIN=%s\nMANUALS_HOST_DIR=%s\n' "$DOMAIN" "$MAN_DIR" > "$DEPLOY_ENV"

cd "$APP_DIR/deploy"
mkdir -p "$APP_DIR/data" "$APP_DIR/logs"

say "6/7 Сборка (3–5 минут)"
docker compose build -q

if [ ! -f "$APP_DIR/data/index/embeddings.npy" ] || [ "${REINDEX:-0}" = "1" ]; then
  say "Индекс руководств (5–8 минут: эмбеддинги Яндекса)"
  docker compose run --rm --no-deps app python scripts/build_index.py
fi

say "7/7 Запуск"
docker compose up -d
sleep 5
docker compose ps --format 'table {{.Service}}\t{{.Status}}'

echo
echo "Проверка: curl -s https://$DOMAIN/api/health"
for i in $(seq 1 24); do
  if curl -fsS "https://$DOMAIN/api/health" >/dev/null 2>&1; then OK=1; break; fi
  sleep 5
done
if [ "${OK:-0}" = "1" ]; then
  printf '\n\033[1;32mГотово! Стенд: https://%s\033[0m\n' "$DOMAIN"
else
  printf '\n\033[1;33mСайт запущен, но HTTPS ещё не ответил (сертификат может выпускаться пару минут).\n'
  printf 'Откройте https://%s через 2–3 минуты. Если не открывается — docs/ДЕПЛОЙ.md, раздел «Если что-то не так».\033[0m\n' "$DOMAIN"
fi
