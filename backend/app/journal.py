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
    return re.sub(r"\*\*|__", "", t).strip()


def steps_from_ui(ui: list[dict]) -> list[str]:
    """Шаги из блока «Что сделать» последней карточки вердикта (или нумерованный список ответа по отклонению)."""
    for m in reversed(ui):
        if m.get("role") != "assistant" or not m.get("diagnosis"):
            continue
        text = ((m.get("card") or {}).get("sections") or {}).get("todo") or split_sections(m.get("text_ru") or m.get("text", ""))[0].get("todo", "")
        steps, cur = [], None
        for line in (text or "").splitlines():
            mm = _STEP.match(line)
            if mm:
                cur = mm.group(2)
                steps.append(cur)
            elif cur is not None and line.strip() and not line.strip().startswith(("**",)):
                steps[-1] += "; " + _BULLET.sub("", line.strip())
        return [_plain(_BULLET.sub("", s)).strip(" ;") for s in steps]   # целиком: длинный пункт сворачивает интерфейс
    return []


def conversation_steps(conv) -> list[dict]:
    rows = {r["idx"]: r for r in db.query("SELECT * FROM repair_steps WHERE conversation_id = ?", (conv.id,))}
    return [{"idx": i, "text": t, "done": bool(rows.get(i, {}).get("done")), "done_by": rows.get(i, {}).get("done_by"),
             "done_at": rows.get(i, {}).get("done_at")} for i, t in enumerate(steps_from_ui(conv.ui))]


def set_step(conv, idx: int, done: bool, mechanic: str | None) -> list[dict]:
    steps = steps_from_ui(conv.ui)
    if not 0 <= idx < len(steps):
        raise KeyError("Нет такого шага")
    db.execute("INSERT OR REPLACE INTO repair_steps(conversation_id, idx, vehicle_id, session_id, text, done, done_by, done_at) "
               "VALUES (?,?,?,?,?,?,?,?)", (conv.id, idx, conv.vehicle_id, conv.session_id, steps[idx], int(done),
                                            mechanic, db.now()))
    return conversation_steps(conv)


def steps_summary_for_prompt(conv) -> str:
    """Что уже сделано по этой проверке (для агента): новый механик продолжает с того же места."""
    done = db.query("SELECT text, done_by, done_at FROM repair_steps WHERE vehicle_id = ? AND session_id = ? AND done = 1 "
                    "ORDER BY done_at", (conv.vehicle_id, conv.session_id))
    if not done:
        return ""
    items = "; ".join(f"«{d['text'][:120]}» ({d['done_by'] or 'механик'}, {d['done_at'][:16].replace('T', ' ')})" for d in done)
    return f"\nЖурнал ремонта по этой проверке — уже выполнено: {items}. Не предлагай эти шаги заново, продолжай со следующего."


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
    for s_ in db.query("SELECT conversation_id, session_id, idx, text, done, done_by, done_at FROM repair_steps "
                       "WHERE vehicle_id = ? ORDER BY done_at", (vehicle_id,)):
        e = entry(s_["session_id"])
        e["activity"].append({"ts": s_["done_at"], "who": s_["done_by"], "kind": "step" if s_["done"] else "step_undo",
                              "text": s_["text"]})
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
        people: dict[str, dict] = {}
        for x in e["activity"]:
            p = people.setdefault(x["who"] or "механик не указан", {"name": x["who"] or "механик не указан", "questions": 0,
                                                                    "steps": 0, "tickets": 0, "support": 0,
                                                                    "first": x["ts"], "last": x["ts"]})
            key = {"question": "questions", "step": "steps", "ticket": "tickets", "support": "support"}.get(x["kind"])
            if key:
                p[key] += 1
            p["last"] = x["ts"]
        e["mechanics"] = list(people.values())
        e.pop("steps_conv", None)
        out.append(e)
    out.sort(key=lambda e: e["updated_at"], reverse=True)
    return {"vehicle_id": vehicle_id, "sessions": out, "tickets": tickets, "support_requests": support}


_URG = {"high": "высокий", "medium": "средний", "low": "низкий"}
