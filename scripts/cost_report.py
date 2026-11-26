"""Расчёт стоимости по журналу шагов агента (требование заказчика).

    python scripts/cost_report.py --runs run.json --log logs/agent.jsonl [--runs other.json --log other.jsonl ...]
                                  [--measure-index] [--out docs/СТОИМОСТЬ.md]

Сценарий = от получения диагностики до ответа механику или заявки: суммируются все вызовы модели агента, эмбеддинги
поисковых запросов и вызовы перевода в ходах этого диалога. Цены — backend/app/pricing.py (₽ за 1000 токенов).
"""
import argparse
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app import fleet  # noqa: E402
from app.config import settings  # noqa: E402
from app.policy import assess  # noqa: E402
from app.pricing import PRICES, cost, model_key  # noqa: E402

COST_KINDS = ("llm", "embed", "translate_query", "translate_reply")
STEP_TITLES = {"llm": "вызов модели агента", "embed": "эмбеддинг поискового запроса",
               "translate_query": "перевод запроса на русский", "translate_reply": "перевод ответа механику"}


def load_log(paths):
    recs = []
    for p in paths:
        recs += [json.loads(line) for line in open(p, encoding="utf-8")]
    return recs


def turn_costs(recs, conv_id):
    """[(turn_id, [шаги]), ...] по порядку."""
    turns = defaultdict(list)
    order = []
    for r in recs:
        if r["conversation_id"] != conv_id or r["kind"] not in COST_KINDS + ("user", "cache_hit"):
            continue
        tid = r["turn_id"]
        if tid not in turns:
            order.append(tid)
        if r["kind"] in COST_KINDS:
            cached = (r.get("data") or {}).get("cached", 0) or 0
            turns[tid].append({"kind": r["kind"], "model": r["name"], "in": r["tokens_in"] or 0, "out": r["tokens_out"] or 0,
                               "cached": cached, "rub": cost(r["name"], r["tokens_in"] or 0, r["tokens_out"] or 0, cached),
                               "step": (r.get("data") or {}).get("step")})
        elif r["kind"] == "user":
            turns[tid].insert(0, {"kind": "user", "text": r["data"].get("text")})
    return [(t, turns[t]) for t in order]


def summarize(steps):
    s = [x for x in steps if x["kind"] in COST_KINDS]
    return {"in": sum(x["in"] for x in s), "out": sum(x["out"] for x in s), "cached": sum(x["cached"] for x in s),
            "rub": sum(x["rub"] for x in s), "llm_calls": sum(1 for x in s if x["kind"] == "llm")}


def fmt(x, nd=2):
    return f"{x:.{nd}f}".replace(".", ",")


def measure_index_tokens():
    """Токены разовой индексации: доля токенов на символ по выборке × все символы фрагментов."""
    from app import yandex
    chunks = [json.loads(line) for line in open(settings.index_dir / "chunks.jsonl", encoding="utf-8")]
    sample = random.Random(1).sample(chunks, 25)
    tok = chars = 0
    for c in sample:
        text = f"{c['manual']}, стр. {c['pdf_page']}\n{c['text']}"
        resp = yandex.client().embeddings.create(model=yandex.embed_model_name("doc"), input=[text], encoding_format="float")
        tok += resp.usage.prompt_tokens
        chars += len(text)
    total_chars = sum(len(f"{c['manual']}, стр. {c['pdf_page']}\n{c['text']}") for c in chunks)
    return int(total_chars * tok / chars), len(chunks), tok / chars


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", action="append", required=True, help="JSON из run_scenarios.py --json")
    ap.add_argument("--log", action="append", required=True, help="журнал шагов агента (JSON Lines)")
    ap.add_argument("--measure-index", action="store_true", help="замерить токены индексации на выборке (≈25 запросов)")
    ap.add_argument("--index-tokens", type=int, help="уже замеренные токены индексации (без вызовов API)")
    ap.add_argument("--questions", type=float, default=5, help="вопросов механика на проверку (основное допущение)")
    ap.add_argument("--sensitivity", default="2.5,10", help="варианты числа вопросов для чувствительности")
    ap.add_argument("--server-rub", type=float, default=1500, help="сервер стенда, ₽ в месяц (docs/ДЕПЛОЙ.md: 1000–1500)")
    ap.add_argument("--server-rub-min", type=float, default=1000, help="нижняя граница цены сервера, ₽ в месяц")
    ap.add_argument("--baseline-log", help="журнал до оптимизации — для колонки «до»")
    ap.add_argument("--out")
    args = ap.parse_args()
    recs = load_log(args.log)
    out = []
    w = out.append

    w("# Стоимость сценариев «Цифрового механика»\n")
    w("Сценарий — от получения диагностики до ответа механику или заявки: все вызовы модели агента, эмбеддинги поисковых "
      "запросов и перевод. Цены, ₽ за 1000 токенов (вход / выход / кэш): " + "; ".join(
          f"{k} {fmt(v[0])} / {fmt(v[1])} / {fmt(v[2])}" for k, v in PRICES.items()) + ".\n")
    w("Цены — из детализации Yandex Cloud (28.11); переопределяются в `LLM_PRICES` в `.env`.\n")

    all_runs = []
    for path in args.runs:
        runs = json.loads(Path(path).read_text(encoding="utf-8"))
        model = model_key(runs[0]["model"]) if runs else "?"
        rows = []
        for r in runs:
            tcs = turn_costs(recs, r["conversation_id"])
            steps = [s for _, st in tcs for s in st]
            sm = summarize(steps)
            rows.append({**r, "sum": sm, "turn_costs": tcs, "model_key": model})
        all_runs.append((path, model, rows))

    # --- сводка по моделям ---
    w("\n## Модели: токены и стоимость сценария\n")
    w("| Прогон | Модель | Сценариев без проблем | Вход, тыс. | из них кэш | Выход, тыс. | ₽ на все сценарии | ₽ на сценарий (сред.) | ₽ С1 | ₽ С2 | ₽ С3 |")
    w("|---|---|---|---|---|---|---|---|---|---|---|")
    for path, model, rows in all_runs:
        tin = sum(r["sum"]["in"] for r in rows)
        tca = sum(r["sum"]["cached"] for r in rows)
        tout = sum(r["sum"]["out"] for r in rows)
        rub = sum(r["sum"]["rub"] for r in rows)
        by = {r["name"]: r["sum"]["rub"] for r in rows}
        ok = sum(1 for r in rows if not r["problems"])
        w(f"| {Path(path).stem} | {model} | {ok}/{len(rows)} | {fmt(tin / 1000, 1)} | {fmt(tca / 1000, 1)} | {fmt(tout / 1000, 1)} | "
          f"{fmt(rub)} | {fmt(rub / max(1, len(rows)))} | {fmt(by.get('C1', 0))} | {fmt(by.get('C2', 0))} | {fmt(by.get('C3', 0))} |")

    # --- по сценариям и шагам для каждого прогона ---
    for path, model, rows in all_runs:
        w(f"\n## Прогон {Path(path).stem} ({model})\n")
        w("| Сценарий | Решение | Заявка | Проблемы | Вход | Выход | Вызовов модели | ₽ |")
        w("|---|---|---|---|---|---|---|---|")
        for r in rows:
            sm = r["sum"]
            w(f"| {r['name']} | {r['decision']} | {r['ticket'] or ('отказ' if r['refusal'] else '—')} | "
              f"{'; '.join(r['problems']) or 'нет'} | {sm['in']} | {sm['out']} | {sm['llm_calls']} | {fmt(sm['rub'])} |")
        for r in rows:
            if r["name"] not in ("C1", "C2", "C3"):
                continue
            w(f"\n**{r['name']}, разбивка по шагам**\n")
            w("| Ход | Шаг | Модель | Вход | из них кэш | Выход | ₽ |")
            w("|---|---|---|---|---|---|---|")
            for i, (tid, steps) in enumerate(r["turn_costs"], 1):
                q = next((s["text"] for s in steps if s["kind"] == "user"), "")
                for s in steps:
                    if s["kind"] == "user":
                        continue
                    title = STEP_TITLES[s["kind"]] + (f" №{s['step'] + 1}" if s["kind"] == "llm" and s["step"] is not None else "")
                    w(f"| {i}. «{q[:40]}» | {title} | {model_key(s['model'])} | {s['in']} | {s['cached']} | {s['out']} | {fmt(s['rub'], 3)} |")
                w(f"| {i} | **итого за ход** | | {summarize(steps)['in']} | {summarize(steps)['cached']} | {summarize(steps)['out']} | **{fmt(summarize(steps)['rub'], 3)}** |")

    # --- до оптимизации ---
    if args.baseline_log:
        w("\n## До оптимизации (журнал на прежнем промпте, YandexGPT 5.1)\n")
        w("Средние по всем ходам прежних прогонов: прежний промпт ~5 тыс. символов, 6 фрагментов целиком, полные результаты "
          "инструментов в истории, до 3 поисков на вопрос.\n")
        brecs = load_log([args.baseline_log])
        dec_of_conv = {}
        for r in brecs:
            if r["kind"] == "tool" and r["name"] == "get_diagnosis":
                a = (r["data"].get("result") or {}).get("assessment") or {}
                dec_of_conv.setdefault(r["conversation_id"], a.get("decision"))
        cats = defaultdict(list)
        convs = {r["conversation_id"] for r in brecs if r["kind"] == "user"}
        for cid in convs:
            for tid, steps in turn_costs(brecs, cid):
                q = next((x["text"] for x in steps if x["kind"] == "user"), "") or ""
                sm = summarize(steps)
                if not sm["llm_calls"]:
                    continue
                k = ("diag:" + str(dec_of_conv.get(cid))) if q.lower().startswith("получить") else \
                    ("ticket" if "заявк" in q.lower() else "question")
                cats[k].append(sm)
        w("| Тип хода | Ходов | Вход (сред.) | Выход (сред.) | Вызовов модели | ₽ (сред.) |")
        w("|---|---|---|---|---|---|")
        base = {}
        for k in sorted(cats):
            v = cats[k]
            n = len(v)
            base[k] = sum(x["rub"] for x in v) / n
            w(f"| {k} | {n} | {sum(x['in'] for x in v) // n} | {sum(x['out'] for x in v) // n} | "
              f"{fmt(sum(x['llm_calls'] for x in v) / n, 1)} | {fmt(base[k])} |")
        c1 = base.get("diag:repair", 0) + base.get("ticket", 0)
        c2 = base.get("diag:repair", 0) + base.get("question", 0)
        c3 = 2 * base.get("diag:failed", 0)  # второй ход («Создай заявку» при сбое) — такой же короткий отказ
        w(f"\nОценка «до» по сценариям: С1 ≈ {fmt(c1)} ₽, С2 ≈ {fmt(c2)} ₽, С3 ≈ {fmt(c3)} ₽ (сумма средних ходов).\n")

    # --- разовые затраты ---
    w("\n## Разовые затраты: индексация руководств и OCR\n")
    ocr_path = settings.index_dir / "ocr_pages.jsonl"
    ocr = [json.loads(line) for line in open(ocr_path, encoding="utf-8")] if ocr_path.exists() else []
    ocr_ok = [o for o in ocr if o.get("text")]
    ocr_in = sum(o.get("tokens_in", 0) for o in ocr_ok)
    ocr_out = sum(o.get("tokens_out", 0) for o in ocr_ok)
    ocr_rub = cost(settings.yandex_vision_model, ocr_in, ocr_out)
    idx_rub = 0.0
    w("| Работа | Объём | Токены вход / выход | ₽ |")
    w("|---|---|---|---|")
    if args.measure_index or args.index_tokens:
        if args.index_tokens:
            idx_tok, ratio = args.index_tokens, None
            n_chunks = sum(1 for _ in open(settings.index_dir / "chunks.jsonl", encoding="utf-8"))
        else:
            idx_tok, n_chunks, ratio = measure_index_tokens()
        idx_rub = cost(settings.yandex_embed_doc_model, idx_tok, 0)
        w(f"| Эмбеддинги фрагментов (`{model_key(settings.yandex_embed_doc_model)}`) | {n_chunks} фрагментов | "
          f"≈{idx_tok} / 0" + (f" (замер: {fmt(ratio, 3)} токена на символ по 25 фрагментам)" if ratio else
                                " (замер 27.11: 0,304 токена на символ по 25 фрагментам)") + f" | {fmt(idx_rub)} |")
    w(f"| OCR страниц без текста (`{model_key(settings.yandex_vision_model)}`) | {len(ocr_ok)} страниц | {ocr_in} / {ocr_out} | {fmt(ocr_rub)} |")
    w("\nИндексация повторяется только при смене руководств или модели эмбеддингов; разбор PDF и BM25 — локально, бесплатно.\n")

    # --- пересчёт на парк ---
    best = min(all_runs, key=lambda x: sum(r["sum"]["rub"] for r in x[2]) if all(not r["problems"] for r in x[2]) else 1e9)
    path, model, rows = best
    first_by_dec = defaultdict(list)
    question_costs, ticket_costs = [], []
    for r in rows:
        for i, (tid, steps) in enumerate(r["turn_costs"]):
            q = next((s["text"] for s in steps if s["kind"] == "user"), "")
            c = summarize(steps)["rub"]
            if q.lower().startswith("получить результат"):
                first_by_dec[r["decision"]].append(c)
            elif "заявк" in q.lower():
                if r["draft"]:
                    ticket_costs.append(c)
            else:
                question_costs.append(c)
    avg = lambda xs: sum(xs) / len(xs) if xs else 0.0  # noqa: E731
    mix = defaultdict(int)
    for v in fleet.vehicles():
        for s in v["sessions"]:
            mix[assess(s, v)["decision"]] += 1
    total = sum(mix.values())
    fallback = avg([c for xs in first_by_dec.values() for c in xs])
    diag_cost = sum(mix[d] / total * (avg(first_by_dec[d]) if first_by_dec[d] else fallback) for d in mix)
    q_cost = avg(question_costs)
    t_cost = avg(ticket_costs)
    repair_share = mix["repair"] / total
    checks_month = 50 * 30 / 14

    def per_check(q: float) -> float:
        return diag_cost + q * q_cost + repair_share * t_cost

    main_q = args.questions
    variants = [float(x) for x in args.sensitivity.split(",") if x.strip()]
    model_month = per_check(main_q) * checks_month
    w(f"\n## Пересчёт на парк (по прогону {Path(path).stem}, модель {model})\n")
    w("Допущения:\n")
    w("- 50 машин, проверка раз в две недели → " + fmt(checks_month, 1) + " проверок в месяц (30 дней / 14 × 50);")
    w(f"- **основное допущение — {fmt(main_q, 0)} вопросов механика на проверку**: наш пользователь — механик с минимальной "
      "квалификацией, он будет спрашивать больше, чем в примере заказчика (2–3 вопроса); варианты 2,5 и 10 вопросов — "
      "в таблице чувствительности;")
    w(f"- заявка — при каждом уверенном отклонении (доля таких проверок в данных заказчика {fmt(repair_share * 100, 0)} %);")
    w("- исходы проверок распределены как в vehicles.json: " + ", ".join(f"{k} {v}" for k, v in sorted(mix.items())) + f" из {total};")
    w("- стоимость каждого шага — среднее по нашим прогонам этого исхода (вопрос — среднее по вопросам из сценариев);")
    w("- повторное открытие той же проверки бесплатно (ответ из БД), сбой записи — один короткий вызов модели.\n")
    w("| Статья | ₽ |")
    w("|---|---|")
    w(f"| Получение диагностики (средневзвешенно по исходам) | {fmt(diag_cost)} |")
    w(f"| Один вопрос механика (среднее) | {fmt(q_cost)} |")
    w(f"| Создание заявки (среднее) | {fmt(t_cost)} |")
    w(f"| **Одна проверка** (диагностика + {fmt(main_q, 0)} вопросов + заявка с долей {fmt(repair_share * 100, 0)} %) | **{fmt(per_check(main_q))}** |")
    w(f"| **Модель: парк в месяц** ({fmt(checks_month, 1)} проверок) | **{fmt(model_month)}** |")
    w(f"| **Модель: парк в год** | **{fmt(model_month * 12, 0)}** |")

    w("\n### Чувствительность к числу вопросов механика\n")
    w("| Вопросов на проверку | ₽ за проверку | Модель, ₽ в месяц | Модель, ₽ в год |")
    w("|---|---|---|---|")
    for q in sorted(set(variants + [main_q])):
        label = f"{fmt(q, 1 if q % 1 else 0)}" + (" — основное допущение" if q == main_q else
                                                  " — пример заказчика (2–3)" if 2 <= q <= 3 else "")
        w(f"| {label} | {fmt(per_check(q))} | {fmt(per_check(q) * checks_month)} | {fmt(per_check(q) * checks_month * 12, 0)} |")

    w("\n## Полная стоимость владения в месяц\n")
    w(f"Сервер стенда — ВМ из `docs/ДЕПЛОЙ.md` (2 vCPU, 4 ГБ RAM, 40 ГБ NVMe; Timeweb Cloud, около "
      f"{fmt(args.server_rub_min, 0)}–{fmt(args.server_rub, 0)} ₽ в месяц); в расчёте — верхняя граница. На сервере работают "
      "приложение, заглушки, Caddy, индекс и SQLite; модели — по API Yandex AI Studio.\n")
    w("| Статья | ₽ в месяц |")
    w("|---|---|")
    w(f"| Модель (Yandex AI Studio), {fmt(main_q, 0)} вопросов на проверку | {fmt(model_month)} |")
    w(f"| Сервер стенда (ВМ) | {fmt(args.server_rub, 0)} |")
    w(f"| **Итого в месяц** | **{fmt(model_month + args.server_rub)}** |")
    w(f"| Итого в месяц при ВМ за {fmt(args.server_rub_min, 0)} ₽ | {fmt(model_month + args.server_rub_min)} |")
    w(f"| **Итого в год** | **{fmt((model_month + args.server_rub) * 12, 0)}** |")
    one_time = idx_rub + ocr_rub
    w(f"\nРазово (не входит в месяц): индексация руководств и OCR — {fmt(one_time)} ₽ (повторяются только при смене руководств "
      "или модели эмбеддингов).\n")
    w("| Вопросов на проверку | Модель, ₽ в месяц | Сервер, ₽ в месяц | Итого, ₽ в месяц |")
    w("|---|---|---|---|")
    for q in sorted(set(variants + [main_q])):
        m = per_check(q) * checks_month
        w(f"| {fmt(q, 1 if q % 1 else 0)} | {fmt(m)} | {fmt(args.server_rub, 0)} | {fmt(m + args.server_rub)} |")
    text = "\n".join(out) + "\n"
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
