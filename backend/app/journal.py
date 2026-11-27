"""Журнал ремонта по машине: ремонт идёт несколько дней, механики меняются — новый продолжает с того же места.

Источники: диалоги (кто и когда спрашивал), шаги «Что сделать» из карточки вердикта с отметками «выполнено»
(кто и когда), заявки в ТОиР и запросы в техподдержку.
"""
import json
import re

from . import db
from .card import split_sections

_STEP = re.compile(r"^\s*(\d+)[.)]\s+(.+)$")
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
                steps[-1] += " " + line.strip()
        return [_plain(s)[:400] for s in steps]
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


def vehicle_journal(vehicle_id: str) -> dict:
    convs = []
    for r in db.query("SELECT conversation_id, created_at, updated_at, session_id, state_json FROM conversations "
                      "WHERE vehicle_id = ? ORDER BY updated_at DESC", (vehicle_id,)):
        st = json.loads(r["state_json"])
        ui = st.get("ui", [])
        questions = [{"text": m["text"][:200], "mechanic": m.get("mechanic"), "ts": m.get("ts")}
                     for m in ui if m.get("role") == "user"]
        if not questions:
            continue  # пустой диалог (машину открыли и сразу закрыли)
        steps = {x["idx"]: x for x in db.query("SELECT idx, done, done_by, done_at FROM repair_steps WHERE conversation_id = ?",
                                                (r["conversation_id"],))}
        n_steps = len(steps_from_ui(ui))
        a = st.get("assessment") or {}
        convs.append({"conversation_id": r["conversation_id"], "session_id": r["session_id"], "created_at": r["created_at"],
                      "updated_at": r["updated_at"], "title": a.get("title"), "decision": a.get("decision"),
                      "mechanics": sorted({q["mechanic"] for q in questions if q["mechanic"]}),
                      "questions": questions[-6:], "questions_total": len(questions),
                      "steps_total": n_steps, "steps_done": sum(1 for x in steps.values() if x["done"])})
    tickets = db.query("SELECT ticket_id, created_at, session_id, anomaly_type, urgency, mechanic, conversation_id FROM tickets "
                       "WHERE vehicle_id = ? ORDER BY id DESC", (vehicle_id,))
    support = db.query("SELECT number, created_at, session_id, mechanic, question, status, conversation_id FROM support_requests "
                       "WHERE vehicle_id = ? ORDER BY id DESC", (vehicle_id,))
    steps = db.query("SELECT conversation_id, session_id, text, done_by, done_at FROM repair_steps "
                     "WHERE vehicle_id = ? AND done = 1 ORDER BY done_at DESC", (vehicle_id,))
    events = ([{"ts": q["ts"] or c["created_at"], "kind": "question", "who": q["mechanic"], "text": q["text"],
                "session_id": c["session_id"], "conversation_id": c["conversation_id"]} for c in convs for q in c["questions"]]
              + [{"ts": s["done_at"], "kind": "step", "who": s["done_by"], "text": s["text"], "session_id": s["session_id"],
                  "conversation_id": s["conversation_id"]} for s in steps]
              + [{"ts": t["created_at"], "kind": "ticket", "who": t["mechanic"], "text": f"Заявка {t['ticket_id']} ({t['anomaly_type']})",
                  "session_id": t["session_id"], "conversation_id": t["conversation_id"]} for t in tickets]
              + [{"ts": s["created_at"], "kind": "support", "who": s["mechanic"], "text": f"Запрос в техподдержку {s['number']}",
                  "session_id": s["session_id"], "conversation_id": s["conversation_id"]} for s in support])
    events.sort(key=lambda e: e["ts"] or "", reverse=True)
    return {"vehicle_id": vehicle_id, "conversations": convs, "tickets": tickets, "support_requests": support,
            "events": events[:50]}
