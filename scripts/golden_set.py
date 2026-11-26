"""Золотой набор для проверки поиска по руководствам: вопросы с известными ответами и страницами (сверены по PDF).

    python scripts/golden_set.py            # поиск: страница в выдаче и значение во фрагменте, который увидит модель (≈0 ₽)
    python scripts/golden_set.py --agent    # полный ответ агента на Qwen: значение и ссылка на страницу в ответе (≈7 ₽)

Гонять после каждой правки поиска. Набор же — в backend/tests/test_golden.py (только BM25, без моделей).
"""
import argparse
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

# (имя, машина, проверка, вопрос, [(id руководства, [страницы])], [ожидаемые значения], противоречие: True — обязано
#  быть названо, False — не должно (иначе ложное), None — допустимо оба варианта)
GOLDEN = [
    ("236-впрыск", "M333YK47", "S-0005", "Какое давление начала впрыскивания форсунки?",
     [("yamz236_re", [37])], ["22,6"], False),
    ("236-угол", "M333YK47", "S-0005", "Какой установочный угол опережения впрыска топлива?",
     [("yamz236_rk", [13])], ["15"], False),
    ("236-коренные", "M333YK47", "S-0005", "Какой момент затяжки болтов крышек коренных подшипников?",
     [("yamz236_rk", [41, 248])], ["421"], None),  # РК стр. 41 «в два приёма, 43–47 кгс·м» и стр. 248 «не менее чем
     # в три приёма, 42–46 кгс·м» — реальное расхождение в руководстве: указать его можно, но не обязательно
    ("236-зазоры", "M333YK47", "S-0005", "Когда регулировать тепловые зазоры клапанов?",
     [("yamz236_re", [31]), ("yamz236_rk", [269, 276])], ["15"], True),
    ("536-аварийное-масло", "O727CA198", "S-0048", "При каком давлении масла включается сигнал аварийного давления?",
     [("yamz536_re", [158])], ["60-80"], False),
    ("536-коренные", "O727CA198", "S-0048", "Какой момент затяжки болтов крышек коренных подшипников?",
     [("yamz536_rk", [320, 584])], ["135", "120"], False),  # стр. 320 — процедура, стр. 584 — таблица моментов
    ("5234-зазоры", "O819CY198", "S-0098", "Какой зазор между коромыслом и стержнем клапана на холодном двигателе?",
     [("zmz5234_rk", [21])], ["0,20", "0,30"], False),
    ("5234-аварийное-масло", "O819CY198", "S-0098", "При каком давлении загорается сигнализатор аварийного давления масла?",
     [("zmz5234_rk", [23])], ["40", "80"], False),
    ("409-свечи", "Y815BM178", "S-0150", "Какой зазор между электродами свечей зажигания?",
     [("zmz409_rk", [25, 77])], ["0,70", "0,85"], False),
    ("409-аварийное-масло", "Y815BM178", "S-0150", "При каком давлении загорается сигнализатор аварийного давления масла?",
     [("zmz409_rk", [51])], ["40", "80"], False),
]


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", s.replace("…", "-").replace("...", "-").replace("–", "-")).lower()


def check_search(item, conv_factory, search) -> list[str]:
    """Пустой список — пункт прошёл. Ищет как модель: один запрос словами вопроса."""
    name, vid, sid, question, pages, values, _ = item
    conv = conv_factory(vid, sid)
    res = search(conv, [question])
    from app.manuals import BY_DESIGNATION
    got = {(BY_DESIGNATION[r["manual"]].id, r["pdf_page"]): r["text"] for r in res.get("results", [])}
    problems = []
    for mid, pgs in pages:
        hit = [p for p in pgs if (mid, p) in got]
        if not hit:
            problems.append(f"нет {mid} стр. {'/'.join(map(str, pgs))} (найдено: {sorted(got)})")
            continue
        text = _norm(got[(mid, hit[0])])
        miss = [v for v in values if _norm(v) not in text] if mid == pages[0][0] else []
        if miss:
            problems.append(f"{mid} стр. {hit[0]} в выдаче, но во фрагменте нет {miss}")
    return problems


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--agent", action="store_true", help="полный ответ агента (Qwen), ≈7 ₽")
    ap.add_argument("--only", nargs="*")
    args = ap.parse_args()
    from app import tools
    from app.tools import Conversation
    items = [g for g in GOLDEN if not args.only or g[0] in args.only]
    ok = 0
    for item in items:
        name, vid, sid, question, pages, values, contradiction = item
        if not args.agent:
            problems = check_search(item, Conversation.create, tools.search_manual)
        else:
            from app.agent import run_turn
            t0 = time.monotonic()
            conv = Conversation.create(vid, sid)
            r = run_turn(conv, question)
            msg = r["message"]
            text = msg.get("text_ru") or msg["text"]
            cited = {(m, int(p)) for m, p in re.findall(r"\(page:([\w-]+)/(\d+)\)", text)}
            problems = [f"нет ссылки на {mid} стр. {'/'.join(map(str, pgs))}" for mid, pgs in pages
                        if not any((mid, p) in cited for p in pgs)]
            problems += [f"в ответе нет «{v}»" for v in values if _norm(v) not in _norm(text)]
            if contradiction and "противоречие" not in text.lower():
                problems.append("не названо противоречие")
            if contradiction is not True and ("этого нет" in text or "ответа нет" in text):
                problems.append("ответил «нет», хотя ответ есть")
            if contradiction is False and "противоречие" in text.lower():
                problems.append("ложное противоречие (разные детали или формулировки)")
            print(f"   [{round(time.monotonic() - t0, 1)} с, {r['tokens_in']}/{r['tokens_out']} токенов] "
                  f"{[t['summary'][:60] for t in msg['tools']]}")
        ok += not problems
        print(f"{'OK ' if not problems else 'ПРОВАЛ'} {name}: {question}" + ("" if not problems else "\n   " + "\n   ".join(problems)))
    print(f"\nИтого: {ok}/{len(items)} ({'агент' if args.agent else 'поиск'})")
    sys.exit(0 if ok == len(items) else 1)


if __name__ == "__main__":
    main()
