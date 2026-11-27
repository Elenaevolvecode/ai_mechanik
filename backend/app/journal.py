"""Журнал ремонта по машине: ремонт идёт несколько дней, механики меняются — новый продолжает с того же места.

Источники: диалоги (кто и когда спрашивал), шаги «Что сделать» из карточки вердикта с отметками «выполнено»
(кто и когда), заявки в ТОиР и запросы в техподдержку.
"""
import json
import re

from . import db
from .card import split_sections

_STEP = re.compile(r"^\s*(\d+)[.)]\s+(.+)$")
_BULLET = re.compile(r"^\s*(?:[-*•–]\s+)+")
_LINK = re.compile(r"\s*\[([^\]]*)\]\(page:[^)]*\)")


def _plain(t: str) -> str:
    t = _LINK.sub(lambda m: f" ({m.group(1)})", t)
    return re.sub(r"\*+|__", "", t).strip()


def short_title(text: str) -> str:
    """Название шага для журнала: без цитат «…», ссылок «(документ, стр. N)» и разметки, до первого двоеточия."""
    t = re.sub(r"\*+|__", "", text or "")
    t = re.sub(r"«[^»]*»", "", t)
    t = re.sub(r"\((?:[^()]*стр\.[^()]*)\)", "", t)
    t = t.split(":")[0].split(";")[0]
    return re.sub(r"\s{2,}", " ", t).strip(" .,;—-")[:120] or (text or "")[:80]


_PAGE = re.compile(r"\[([^\]]*)\]\(page:([\w-]+)/(\d+)\)")
RESULT_TITLE = {"ok": "в норме", "fail": "не в норме"}


def step_items_from_ui(ui: list[dict]) -> list[dict]:
    """Шаги из блока «Что сделать» последней карточки: заголовок, подпункты списком, ссылки на страницы шага."""
    for m in reversed(ui):
        if m.get("role") != "assistant" or not m.get("diagnosis"):
            continue
        text = ((m.get("card") or {}).get("sections") or {}).get("todo") or split_sections(m.get("text_ru") or m.get("text", ""))[0].get("todo", "")
        steps = []
        for line in (text or "").splitlines():
            mm = _STEP.match(line)
            if mm:
                steps.append({"raw": [mm.group(2)]})
            elif steps and line.strip() and not line.strip().startswith("**") and not line.strip().endswith("?"):
                steps[-1]["raw"].append(_BULLET.sub("", line.strip()))   # вопрос агента («Создать заявку?») — не подпункт
        out = []
        for st in steps:
            raw = st["raw"]
            cites = [{"label": lb, "manual_id": mid, "pdf_page": int(pg)} for r in raw for lb, mid, pg in _PAGE.findall(r)]
            title = _plain(_BULLET.sub("", raw[0])).strip(" ;")
            items = [_plain(x).strip(" ;") for x in raw[1:] if _plain(x).strip(" ;")]
            out.append({"title": title, "items": items, "cites": cites})
        return out
    return []


def _step_text(st: dict) -> str:
    """Шаг одной строкой (для журнала и агента): заголовок и подпункты без склейки «:;»."""
    if not st["items"]:
        return st["title"]
    return st["title"].rstrip(" :") + ": " + "; ".join(st["items"])


def steps_from_ui(ui: list[dict]) -> list[str]:
    return [_step_text(st) for st in step_items_from_ui(ui)]


def conversation_steps(conv) -> list[dict]:
    rows = {r["idx"]: r for r in db.query("SELECT * FROM repair_steps WHERE conversation_id = ?", (conv.id,))}
    out = []
    for i, st in enumerate(step_items_from_ui(conv.ui)):
        r = rows.get(i, {})
        result = r.get("result") or ("ok" if r.get("done") else None)
        out.append({"idx": i, "text": _step_text(st), "title": st["title"], "items": st["items"], "cites": st["cites"],
                    "result": result, "comment": r.get("comment"), "done": bool(result),
                    "done_by": r.get("done_by"), "done_at": r.get("done_at")})
    return out


def set_step(conv, idx: int, done: bool | None = None, mechanic: str | None = None, result: str | None = None,
             comment: str | None = None) -> list[dict]:
    """Результат осмотра по шагу: ok («в норме») / fail («не в норме») / None (снять) + необязательный комментарий."""
    steps = step_items_from_ui(conv.ui)
    if not 0 <= idx < len(steps):
        raise KeyError("Нет такого шага")
    if result is None and done is not None:
        result = "ok" if done else None
    if result not in (None, "ok", "fail"):
        raise ValueError("Результат: ok или fail")
    db.execute("INSERT OR REPLACE INTO repair_steps(conversation_id, idx, vehicle_id, session_id, text, done, done_by, done_at, "
               "result, comment) VALUES (?,?,?,?,?,?,?,?,?,?)",
               (conv.id, idx, conv.vehicle_id, conv.session_id, _step_text(steps[idx]), int(bool(result)), mechanic, db.now(),
                result, (comment or "").strip()[:500] or None))
    return conversation_steps(conv)


_URG_RU = {"high": "высокий", "medium": "средний", "low": "низкий"}


def repair_summary(conv) -> dict:
    """Сводка ремонта по проверке: сколько проверено, что не в норме, заявки, следующий шаг или финал."""
    steps = conversation_steps(conv)
    tickets = [r["ticket_id"] for r in db.query("SELECT ticket_id FROM tickets WHERE vehicle_id = ? AND session_id = ? "
                                                "ORDER BY id", (conv.vehicle_id, conv.session_id))]
    checked = [s for s in steps if s["result"]]
    fails = [s for s in steps if s["result"] == "fail"]
    nxt = next((s for s in steps if not s["result"]), None)
    complete = bool(steps) and nxt is None
    parts = [f"Проверено {len(checked)} из {len(steps)}"]
    if fails:
        parts.append(f"не в норме {len(fails)} → " + (f"заявка {', '.join(tickets)}" if tickets else "заявка не оформлена"))
    elif tickets:
        parts.append(f"заявка {', '.join(tickets)}")
    if nxt:
        parts.append(f"Следующий шаг: {nxt['idx'] + 1}. {short_title(nxt['title'])}")
    elif complete:
        parts.append("Осмотр завершён, ждёт повторной диагностики")
    from .agent import ticket_offer_allowed
    try:
        offer = complete and not tickets and ticket_offer_allowed(conv)
    except Exception:
        offer = False
    return {"ticket_offer": offer, "total": len(steps), "checked": len(checked), "fails": [{"idx": s["idx"], "title": short_title(s["title"])} for s in fails],
            "tickets": tickets, "next": ({"idx": nxt["idx"], "title": short_title(nxt["title"])} if nxt else None),
            "complete": complete, "status": "Осмотр завершён, ждёт повторной диагностики" if complete else
            ("Идёт осмотр" if checked else "Осмотр не начат"), "text": " · ".join(parts)}


def _step_with_links(st: dict) -> str:
    links = ", ".join(f"[{c['label']}](page:{c['manual_id']}/{c['pdf_page']})" for c in st["cites"])
    title = re.sub(r"\s*\((?:[^()]*стр\.[^()]*)\)", "", st["title"]).rstrip(" :.") if links else st["title"].rstrip(" :")
    return f"{st['idx'] + 1}. {title}" + (f" — {links}" if links else "") + \
        ("".join(f"\n   - {it}" for it in st["items"]) if st["items"] else "")


def next_step_text(conv) -> str:
    """«Следующий шаг — …» (после результата осмотра) или финал, если все шаги проверены."""
    summ = repair_summary(conv)
    if summ["next"]:
        st = conversation_steps(conv)[summ["next"]["idx"]]
        return f"➡️ **Следующий шаг:** {_step_with_links(st)}\n\n_{summ['text']}_"
    return final_text(conv, summ)


def final_text(conv, summ: dict | None = None) -> str:
    summ = summ or repair_summary(conv)
    if not summ["complete"]:
        return ""
    a = conv.assessment or {}
    if summ["fails"]:
        found = "; ".join(f"шаг {f['idx'] + 1} «{f['title']}»" for f in summ["fails"])
        tick = (f"Оформлены заявки: {', '.join(summ['tickets'])}." if summ["tickets"] else
                "Заявка ещё не оформлена — нажмите «Создать заявку» ниже.")
        head = f"🏁 **Осмотр завершён.** Не в норме: {found}. {tick}"
    else:
        head = (f"🏁 **Осмотр завершён:** все {summ['total']} шагов в норме, а отклонение по диагностике остаётся. "
                f"Рекомендация: дефектовка узла (приоритет {_URG_RU.get(a.get('urgency'), 'по карточке')})."
                + (f" Оформлены заявки: {', '.join(summ['tickets'])}." if summ["tickets"] else ""))
    return head + "\n\nПосле ремонта сделайте повторную запись диагностики, чтобы подтвердить результат."


def result_turn_text(conv, idx: int, procedure: list | None = None) -> tuple[str, str]:
    """(текст в чате, указание агенту) после результата осмотра: «не в норме» → предложить заявку по этому шагу;
    «в норме» → следующая возможная причина, отклонение не закрывать; все в норме → дефектовка узла."""
    steps = conversation_steps(conv)
    st = steps[idx]
    res = RESULT_TITLE.get(st["result"], "снята отметка")
    comment = f" — {st['comment']}" if st["comment"] else ""
    shown = f"📋 Шаг {idx + 1} «{short_title(st['title'])}»: {res}{comment}"
    cites = ", ".join(f"[{c['label']}](page:{c['manual_id']}/{c['pdf_page']})" for c in st["cites"]) or "страница этого шага в карточке"
    rest = [s for s in steps if not s["result"]]
    if procedure:
        from .manuals import BY_DESIGNATION
        proc = ", ".join(f"[{m}, стр. {p}](page:{BY_DESIGNATION[m].id}/{p})" for m, p in procedure if m in BY_DESIGNATION)
        cites = f"процедура: {proc}; норма: {cites}"
    if st["result"] == "fail":
        note = (f"[Результат осмотра записан в журнал ремонта. Шаг «{st['text'][:300]}» НЕ В НОРМЕ{comment}. Коротко: что это "
                f"значит для узла, какая работа нужна по руководству (только цифры и работы из найденных страниц), источник — "
                f"{cites}. В конце одной строкой: «Нужна заявка на <работа> — кнопка «Создать заявку» появится в итоге осмотра; "
                f"оформить сразу — напишите «Создай заявку»». Сам create_ticket не вызывай. Про другие шаги не пиши — "
                f"следующий шаг покажет система.]")
    elif st["result"] == "ok":
        if rest:
            note = (f"[Результат осмотра записан в журнал ремонта. Шаг «{st['text'][:300]}» В НОРМЕ{comment}. Отклонение по "
                    "диагностике остаётся — не говори, что двигатель или узел исправен. Назови следующую возможную причину "
                    "по руководству этого двигателя (если нужно — search_manual) и как её проверить; не повторяй уже "
                    f"проверенные шаги. Непроверенные шаги карточки: {'; '.join(s['title'][:80] for s in rest)}.]")
        else:
            note = (f"[Результат осмотра записан в журнал ремонта. Шаг «{st['text'][:300]}» В НОРМЕ{comment}. ВСЕ шаги карточки "
                    "проверены и в норме, а отклонение по диагностике остаётся: не говори «исправен». Рекомендуй дефектовку "
                    "узла (по приоритету assessment) и предложи оформить заявку на дефектовку по команде механика.]")
    else:
        note = "[Механик снял отметку с шага — результат осмотра отменён. Коротко подтверди.]"
    return shown, note


def steps_summary_for_prompt(conv) -> str:
    """Результаты осмотра по этой проверке (для агента): новый механик продолжает с того же места."""
    rows = db.query("SELECT text, done_by, done_at, result, comment FROM repair_steps WHERE vehicle_id = ? AND session_id = ? "
                    "AND (result IS NOT NULL OR done = 1) ORDER BY done_at", (conv.vehicle_id, conv.session_id))
    if not rows:
        return ""
    items = "; ".join(f"«{d['text'][:120]}» — {RESULT_TITLE.get(d['result'] or 'ok')}"
                      f"{(' (' + d['comment'][:100] + ')') if d['comment'] else ''} [{d['done_by'] or 'механик'}, "
                      f"{d['done_at'][:16].replace('T', ' ')}]" for d in rows)
    return (f"\nЖурнал ремонта по этой проверке — результаты осмотра: {items}. Не предлагай эти шаги заново. «В норме» не "
            "означает, что двигатель исправен: отклонение по диагностике остаётся. По шагу «не в норме» — предлагай заявку на "
            "эту работу со ссылкой на страницу шага.")


_AUTO = re.compile(r"^\s*получить результат диагностики\s*$|^\s*всё равно создать заявку|^я понимаю, что уверенность", re.I)


def vehicle_journal(vehicle_id: str) -> dict:
    """Одна запись на проверку (последняя активность сверху). Внутри — все механики, работавшие над ней: кто спрашивал,
    кто и когда отметил шаги, кто подтвердил заявку, кто отправил запрос в техподдержку."""
    by_session: dict[str, dict] = {}

    def entry(sid: str) -> dict:
        return by_session.setdefault(sid, {"session_id": sid, "conversations": [], "activity": [], "updated_at": "",
                                           "decision": None, "title": None, "steps": [], "resume_id": None})

    for r in db.query("SELECT conversation_id, created_at, updated_at, session_id, state_json FROM conversations "
                      "WHERE vehicle_id = ? ORDER BY updated_at", (vehicle_id,)):
        st = json.loads(r["state_json"])
        ui = st.get("ui", [])
        questions = [m for m in ui if m.get("role") == "user" and not _AUTO.match(m.get("text", ""))]
        e = entry(r["session_id"])
        a = st.get("assessment") or {}
        if a:
            e["decision"], e["title"] = a.get("decision"), a.get("title")
        for q in questions:
            e["activity"].append({"ts": q.get("ts") or r["updated_at"], "who": q.get("mechanic"), "kind": "question",
                                  "text": q["text"][:200]})
        if questions or steps_from_ui(ui):
            e["conversations"].append(r["conversation_id"])
            e["resume_id"] = r["conversation_id"]          # продолжать — с последнего диалога по проверке
            e["updated_at"] = max(e["updated_at"], r["updated_at"])
        if steps_from_ui(ui):
            e["steps_conv"] = r["conversation_id"]
    for s_ in db.query("SELECT conversation_id, session_id, idx, text, done, done_by, done_at, result, comment FROM repair_steps "
                       "WHERE vehicle_id = ? ORDER BY done_at", (vehicle_id,)):
        e = entry(s_["session_id"])
        res = s_["result"] or ("ok" if s_["done"] else None)
        e["activity"].append({"ts": s_["done_at"], "who": s_["done_by"],
                              "kind": {"ok": "step_ok", "fail": "step_fail"}.get(res, "step_undo"),
                              "text": short_title(s_["text"]) + (f" — {s_['comment']}" if s_["comment"] else "")})
        e["updated_at"] = max(e["updated_at"], s_["done_at"] or "")
    tickets = db.query("SELECT ticket_id, created_at, session_id, anomaly_type, urgency, mechanic, conversation_id FROM tickets "
                       "WHERE vehicle_id = ? ORDER BY id", (vehicle_id,))
    for t in tickets:
        e = entry(t["session_id"])
        e["activity"].append({"ts": t["created_at"], "who": t["mechanic"], "kind": "ticket",
                              "text": f"Подтвердил заявку {t['ticket_id']} (приоритет {_URG.get(t['urgency'], t['urgency'])})"})
        e["updated_at"] = max(e["updated_at"], t["created_at"])
    support = db.query("SELECT number, created_at, session_id, mechanic, question, status, conversation_id FROM support_requests "
                       "WHERE vehicle_id = ? ORDER BY id", (vehicle_id,))
    for q in support:
        e = entry(q["session_id"])
        e["activity"].append({"ts": q["created_at"], "who": q["mechanic"], "kind": "support",
                              "text": f"Запрос в техподдержку {q['number']}"})
        e["updated_at"] = max(e["updated_at"], q["created_at"])
    out = []
    for e in by_session.values():
        if not e["activity"]:
            continue  # открывали, но не работали: без вопросов, шагов и заявок не показываем
        e["activity"].sort(key=lambda x: x["ts"] or "")
        if e.get("steps_conv"):
            from .tools import Conversation
            c = Conversation.load(e["steps_conv"])
            e["steps"] = conversation_steps(c) if c else []
            if c:
                e["summary"] = repair_summary(c)
        people: dict[str, dict] = {}
        for x in e["activity"]:
            p = people.setdefault(x["who"] or "механик не указан", {"name": x["who"] or "механик не указан", "questions": 0,
                                                                    "steps": 0, "tickets": 0, "support": 0,
                                                                    "first": x["ts"], "last": x["ts"]})
            key = {"question": "questions", "step_ok": "steps", "step_fail": "steps", "ticket": "tickets",
                   "support": "support"}.get(x["kind"])
            if key:
                p[key] += 1
            p["last"] = x["ts"]
        e["mechanics"] = list(people.values())
        e.pop("steps_conv", None)
        out.append(e)
    out.sort(key=lambda e: e["updated_at"], reverse=True)
    return {"vehicle_id": vehicle_id, "sessions": out, "tickets": tickets, "support_requests": support}


_URG = {"high": "высокий", "medium": "средний", "low": "низкий"}
