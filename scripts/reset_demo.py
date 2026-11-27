"""Очистка тестовых данных перед записью видео: диалоги, журнал ремонта, черновики и заявки, запросы в техподдержку,
статистика диагностик и журнал шагов агента в БД. Данные машин (mock/…/vehicles.json), руководства, индекс, кэш
ответов (прогрев) и входы механиков с согласиями не трогаются.

    python scripts/reset_demo.py            # показать, сколько записей будет удалено
    python scripts/reset_demo.py --yes      # удалить
    python scripts/reset_demo.py --yes --with-cache --with-mechanics   # заодно кэш ответов и входы механиков
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app import db  # noqa: E402
from app.config import settings  # noqa: E402

TABLES = ["conversations", "repair_steps", "drafts", "tickets", "support_requests", "diagnoses", "agent_log"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--yes", action="store_true", help="удалить (без флага — только показать)")
    ap.add_argument("--with-cache", action="store_true", help="также кэш ответов (после очистки нужен новый прогрев)")
    ap.add_argument("--with-mechanics", action="store_true", help="также входы механиков и журнал согласий")
    args = ap.parse_args()
    tables = TABLES + (["answer_cache"] if args.with_cache else []) + (["mechanics", "consents"] if args.with_mechanics else [])
    print(f"БД: {settings.db_path}")
    for t in tables:
        n = db.query(f"SELECT count(*) AS n FROM {t}")[0]["n"]
        print(f"  {t}: {n}")
        if args.yes:
            db.execute(f"DELETE FROM {t}")
    if args.yes:
        db.execute("DELETE FROM sqlite_sequence WHERE name IN ('tickets', 'support_requests', 'diagnoses', 'agent_log')")
        db.conn().execute("VACUUM")
        print("Удалено. Номера запросов в техподдержку начнутся с SR-0001; перезапустите заглушку ТОиР, чтобы заявки шли с TKT-0001.")
    else:
        print("Ничего не удалено: запустите с --yes")


if __name__ == "__main__":
    main()
