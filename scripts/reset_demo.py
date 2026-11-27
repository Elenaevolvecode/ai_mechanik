"""Очистка тестовых данных перед записью видео: диалоги, журнал ремонта, черновики и заявки, запросы в техподдержку,
статистика диагностик, журнал шагов агента и сохранённые карточки (кэш ответов) — после очистки каждая карточка
строится заново по текущему промпту (нажмите «Прогрев перед демо»). Данные машин, руководства и индекс не трогаются.

    python scripts/reset_demo.py            # показать, сколько записей будет удалено
    python scripts/reset_demo.py --yes      # удалить (включая кэш ответов)
    python scripts/reset_demo.py --yes --keep-cache       # оставить сохранённые карточки прогрева
    python scripts/reset_demo.py --yes --with-mechanics   # заодно входы механиков и журнал согласий

На стенде:  cd /opt/ai_mechanik/deploy && docker compose exec app python scripts/reset_demo.py --yes
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app import db  # noqa: E402
from app.config import settings  # noqa: E402

TABLES = ["conversations", "repair_steps", "drafts", "tickets", "support_requests", "diagnoses", "agent_log", "answer_cache"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--yes", action="store_true", help="удалить (без флага — только показать)")
    ap.add_argument("--keep-cache", action="store_true", help="не удалять сохранённые карточки (кэш ответов прогрева)")
    ap.add_argument("--with-mechanics", action="store_true", help="также входы механиков и журнал согласий")
    args = ap.parse_args()
    tables = [t for t in TABLES if not (args.keep_cache and t == "answer_cache")] + \
        (["mechanics", "consents"] if args.with_mechanics else [])
    print(f"БД: {settings.db_path}")
    for t in tables:
        n = db.query(f"SELECT count(*) AS n FROM {t}")[0]["n"]
        print(f"  {t}: {n}")
        if args.yes:
            db.execute(f"DELETE FROM {t}")
    if args.yes:
        db.execute("DELETE FROM sqlite_sequence WHERE name IN ('tickets', 'support_requests', 'diagnoses', 'agent_log')")
        try:
            db.conn().execute("VACUUM")
        except Exception as e:  # приложение держит БД — не страшно, место освободится позже
            print(f"(VACUUM пропущен: {e})")
        left = {t: db.query(f"SELECT count(*) AS n FROM {t}")[0]["n"] for t in tables}
        print("Проверка после очистки:", ", ".join(f"{t} {n}" for t, n in left.items()))
        if any(left.values()):
            print("ВНИМАНИЕ: удалено не всё — проверьте, что команда запущена в контейнере app и БД та же, что в /api/health")
            sys.exit(1)
        print("Удалено. Номера запросов в техподдержку начнутся с SR-0001; перезапустите заглушку ТОиР, чтобы заявки шли с TKT-0001.\n"
              "Карточки построятся заново по текущему промпту — нажмите «Прогрев перед демо» на панели главного механика.")
    else:
        print("Ничего не удалено: запустите с --yes")


if __name__ == "__main__":
    main()
