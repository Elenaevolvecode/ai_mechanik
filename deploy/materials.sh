#!/usr/bin/env bash
# Материалы задачи (данные заглушек vehicles.json и fault_types.json) в публичный репозиторий не входят.
# Источник задаётся переменной MATERIALS_URL (в окружении или в deploy/.env):
#   - не задана — берутся из приватного репозитория ai_mech, папка materials/ (обновляется вместе с PDF);
#   - ссылка на .zip / .tar.gz / .json — скачивается в /opt/materials (в архиве файлы могут лежать в любой папке).
# Результат: в deploy/.env записывается MATERIALS_HOST_DIR — папка, которую видят приложение и заглушки.
# Вызывается из install.sh и update.sh; можно запустить отдельно: bash deploy/materials.sh
set -euo pipefail

materials_main() {
APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BASE="$(dirname "$APP_DIR")"
DEPLOY_ENV="$APP_DIR/deploy/.env"
touch "$DEPLOY_ENV"
URL="${MATERIALS_URL:-$(grep '^MATERIALS_URL=' "$DEPLOY_ENV" | cut -d= -f2- || true)}"
MAN_DIR="$(grep '^MANUALS_HOST_DIR=' "$DEPLOY_ENV" | cut -d= -f2- || true)"
MAN_DIR="${MAN_DIR:-$BASE/ai_mech}"

if [ -n "$URL" ]; then
  DEST="$BASE/materials"
  TMP="$(mktemp -d)"
  echo "Материалы задачи: скачиваю по ссылке из MATERIALS_URL"
  curl -fsSL "$URL" -o "$TMP/pkg" || { echo "ОШИБКА: не удалось скачать MATERIALS_URL"; exit 1; }
  mkdir -p "$TMP/x"
  case "$URL" in
    *.zip|*.zip\?*) (command -v unzip >/dev/null || apt-get install -y -qq unzip >/dev/null) && unzip -qo "$TMP/pkg" -d "$TMP/x" ;;
    *.tar.gz|*.tgz|*.tar.gz\?*) tar -xzf "$TMP/pkg" -C "$TMP/x" ;;
    *) cp "$TMP/pkg" "$TMP/x/vehicles.json" ;;
  esac
  mkdir -p "$DEST"
  for f in vehicles.json fault_types.json; do
    src="$(find "$TMP/x" -name "$f" -type f | head -1)"
    [ -n "$src" ] && cp "$src" "$DEST/$f"
  done
  rm -rf "$TMP"
  SRC="$DEST"
else
  SRC="$MAN_DIR/materials"
fi

for f in vehicles.json fault_types.json; do
  [ -f "$SRC/$f" ] || { echo "ОШИБКА: нет $SRC/$f. Положите данные заглушек в приватный ai_mech (папка materials/) или задайте MATERIALS_URL в $DEPLOY_ENV (docs/ДЕПЛОЙ.md)"; exit 1; }
done
grep -v '^MATERIALS_HOST_DIR=' "$DEPLOY_ENV" > "$DEPLOY_ENV.tmp" || true
echo "MATERIALS_HOST_DIR=$SRC" >> "$DEPLOY_ENV.tmp"
mv "$DEPLOY_ENV.tmp" "$DEPLOY_ENV"
echo "Материалы задачи: $SRC ($(python3 -c "import json,sys;print(len(json.load(open(sys.argv[1]))['vehicles']))" "$SRC/vehicles.json" 2>/dev/null || echo '?') ТС)"
}
materials_main "$@"
