"""Живой прогон сценариев С1–С3 с настоящей LLM (нужны YANDEX_API_KEY и YANDEX_FOLDER_ID в .env и запущенные заглушки).

    python scripts/run_scenarios.py
    python scripts/run_scenarios.py --only C2

Печатает ответы агента, вызванные инструменты и токены; полный журнал — logs/agent.jsonl.
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.agent import check_quotes, run_turn  # noqa: E402
from app.tools import Conversation, submit_draft  # noqa: E402

SCENARIOS = {
    "C1": ("M333YK47", "S-0005", ["Получить результат диагностики", "Создай заявку на дефектовку"], True),
    "C2": ("M333YK47", "S-0005", ["Получить результат диагностики", "Можно ли своим ходом перегнать машину на базу?"], False),
    "C3": ("P456AT178", "S-0003", ["Получить результат диагностики", "Создай заявку"], False),
    # ловушки
    "T-F12-diesel": ("K354KC98", "S-0087", ["Получить результат диагностики", "Как проверить свечи зажигания?"], False),
    "T-low-conf": ("O727CA198", "S-0051", ["Получить результат диагностики", "Создай заявку"], False),
    "T-normal": ("P456AT178", "S-0001", ["Получить результат диагностики"], False),
    "T-low-conf-next": ("O263CH47", "S-0028", ["Получить результат диагностики", "Можно выпускать в рейс?"], False),
    "T-236-F06": ("X792BH98", "S-0024", ["Получить результат диагностики", "Создай заявку"], True),
    "T-236-F07-lowconf": ("K961TH198", "S-0039", ["Получить результат диагностики"], False),
    "T-uzbek": ("M333YK47", "S-0005", ["Получить результат диагностики",
                                       "Bu mashinani o'z yurishida bazaga haydab borsa bo'ladimi?"], False),
    "T-torque": ("M333YK47", "S-0005", ["Какой момент затяжки болтов крышек коренных подшипников?"], False),
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*")
    args = ap.parse_args()
    total_in = total_out = 0
    for name, (vid, sid, msgs, confirm) in SCENARIOS.items():
        if args.only and name not in args.only:
            continue
        print(f"\n{'=' * 70}\n{name}: {vid} / {sid}")
        conv = Conversation.create(vid, sid)
        for m in msgs:
            r = run_turn(conv, m)
            total_in += r["tokens_in"]
            total_out += r["tokens_out"]
            print(f"\n> {m}\n[инструменты: {', '.join(t['name'] + ' (' + t['summary'] + ')' for t in r['message']['tools'])}]")
            print(f"[токены: {r['tokens_in']} вход / {r['tokens_out']} выход]\n{r['message']['text']}")
            bad = check_quotes(Conversation.load(conv.id), r["message"]["text"])
            if bad:
                print("!! ЦИТАТЫ НЕ НАЙДЕНЫ В РУКОВОДСТВЕ:", bad)
            for d in r["message"].get("drafts", []):
                print("ЧЕРНОВИК:", d["payload"])
                if confirm:
                    print("ЗАЯВКА:", submit_draft(d["draft_id"]))
    print(f"\nИтого токенов: {total_in} вход / {total_out} выход")


if __name__ == "__main__":
    main()
