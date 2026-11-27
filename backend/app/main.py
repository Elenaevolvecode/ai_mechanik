"""HTTP API «Цифрового механика». Запуск из папки backend: uvicorn app.main:app --port 8000"""
from functools import lru_cache

import pymupdf
import json
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import db, fleet, services, yandex
from .agent import run_turn
from .agent_log import log_step
from .config import settings
from .policy import URGENCY_MEANING
from .fleet_status import fleet_summary
from .history import vehicle_history
from .journal import (conversation_steps, final_text, repair_summary, result_turn_text, set_step,
                      vehicle_journal)
from .manuals import BY_ID, MANUALS, manual_path, manuals_for_engine
from .tools import Conversation, ToolError, cancel_draft, create_support_request, submit_draft

app = FastAPI(title="Цифровой механик", version="0.1")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


class StartRequest(BaseModel):
    vehicle_id: str = Field(min_length=1)
    session_id: str = Field(min_length=1)


class MessageRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    lang: str | None = Field(default=None, max_length=5)  # язык механика (ru, uz, tg, ky, kk, en)
    voice: bool = False                                   # текст надиктован голосом (возможны ошибки распознавания)


@app.get("/api/health")
def health():
    index_ok = (settings.index_dir / "chunks.jsonl").exists()
    vfile = Path(__file__).with_name("VERSION")
    return {"status": "ok", "version": vfile.read_text().strip() if vfile.exists() else "dev",
            "conversations": db.query("SELECT count(*) AS n FROM conversations")[0]["n"],
            "answer_cache": db.query("SELECT count(*) AS n FROM answer_cache")[0]["n"],
            "materials": settings.vehicles_path.exists(), "index": index_ok, "llm_configured": not yandex.missing_settings(),
            "chat_model": yandex.chat_model_uri(), "yandex_base_url": settings.yandex_base_url,
            "ml_url": settings.ml_url, "toir_url": settings.toir_url}


@app.get("/api/config")
def config():
    return {"low_confidence_threshold": settings.low_confidence_threshold,
            "no_ticket_confidence_threshold": settings.no_ticket_confidence_threshold,
            "recheck_before_trip_types": settings.recheck_before_trip_types,
            "fault_criticality": settings.fault_criticality, "urgency_meaning": URGENCY_MEANING,
            "high_urgency_score": settings.high_urgency_score, "low_urgency_score": settings.low_urgency_score,
            "fault_types": fleet.fault_types(),
            "manuals": [{"id": m.id, "designation": m.designation, "engines": m.engines} for m in MANUALS]}


@app.get("/api/vehicles")
def list_vehicles():
    out = []
    for v in fleet.vehicles():
        card = fleet.vehicle_card(v)
        card["sessions"] = [{"session_id": s["session_id"], "checked_at": s["checked_at"]} for s in v["sessions"]]
        out.append(card)
    return out


@app.get("/api/vehicles/{vehicle_id}")
def vehicle(vehicle_id: str):
    v = fleet.get_vehicle(vehicle_id)
    if not v:
        raise HTTPException(404, "Машина не найдена")
    card = fleet.vehicle_card(v)
    card["sessions"] = [{"session_id": s["session_id"], "checked_at": s["checked_at"]} for s in v["sessions"]]
    card["manuals"] = [{"id": m.id, "designation": m.designation} for m in manuals_for_engine(v["engine_model"])]
    card["tickets"] = db.query("SELECT ticket_id, created_at, session_id, anomaly_type, urgency FROM tickets "
                               "WHERE vehicle_id = ? ORDER BY created_at DESC", (vehicle_id,))
    return card


@app.get("/api/vehicles/{vehicle_id}/history")
def history(vehicle_id: str, session_id: str | None = None):
    try:
        return vehicle_history(vehicle_id, session_id)
    except KeyError:
        raise HTTPException(404, "Машина не найдена")


@app.get("/api/fleet")
def fleet_overview():
    """B3: сводка по парку для главного механика."""
    return fleet_summary()


@app.post("/api/conversations")
def start_conversation(req: StartRequest):
    if not fleet.get_session(req.vehicle_id, req.session_id):
        raise HTTPException(404, "Неизвестная машина или проверка")
    conv = Conversation.create(req.vehicle_id, req.session_id)
    return {"conversation_id": conv.id, "vehicle": fleet.vehicle_card(conv.vehicle), "session_id": conv.session_id}


def _conv(conversation_id: str) -> Conversation:
    conv = Conversation.load(conversation_id)
    if not conv:
        raise HTTPException(404, "Диалог не найден")
    return conv


def _ui_with_draft_status(conv: Conversation) -> list[dict]:
    ids = [d["draft_id"] for m in conv.ui for d in m.get("drafts", [])]
    if not ids:
        return conv.ui
    rows = db.query(f"SELECT draft_id, status, ticket_id FROM drafts WHERE draft_id IN ({','.join('?' * len(ids))})",
                    tuple(ids))
    st = {r["draft_id"]: r for r in rows}
    for m in conv.ui:
        for d in m.get("drafts", []):
            if d["draft_id"] in st:
                d["status"], d["ticket_id"] = st[d["draft_id"]]["status"], st[d["draft_id"]]["ticket_id"]
    return conv.ui


@app.get("/api/conversations/{conversation_id}")
def get_conversation(conversation_id: str):
    conv = _conv(conversation_id)
    return {"conversation_id": conv.id, "vehicle": fleet.vehicle_card(conv.vehicle), "session_id": conv.session_id,
            "messages": _ui_with_draft_status(conv),
            "diagnosis": {"result": conv.diagnosis, "assessment": conv.assessment} if conv.diagnosis else None}


@app.post("/api/conversations/{conversation_id}/messages")
def post_message(conversation_id: str, req: MessageRequest, x_mechanic: str | None = Header(default=None)):
    conv = _conv(conversation_id)
    name = _mechanic_name(x_mechanic)
    row = _mechanic_row(name) if name else None
    return run_turn(conv, req.text.strip(), req.lang, req.voice, mechanic=name, level=(row or {}).get("level"))


@app.post("/api/conversations/{conversation_id}/ack_low_confidence")
def ack_low_confidence(conversation_id: str):
    """Механик сознательно подтвердил заявку после предупреждения о низкой уверенности («Всё равно создать заявку»)."""
    conv = _conv(conversation_id)
    if not conv.assessment or conv.assessment.get("ticket_policy") != "after_ack":
        raise HTTPException(409, "Для этой проверки подтверждение не предусмотрено")
    conv.low_conf_ack = True
    conv.save()
    log_step(conv.id, None, "ack", "low_confidence", decision=conv.assessment.get("decision"))
    return run_turn(conv, "Я понимаю, что уверенность модели низкая, и всё равно прошу создать заявку на дефектовку.")


POLICY_VERSION = "demo-2026-11-28"


class LoginRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    policy_ack: bool = False      # «Ознакомлен с политикой»
    pd_consent: bool = False      # «Согласен на обработку персональных данных»


def _mechanic_row(name: str) -> dict | None:
    rows = db.query("SELECT name, created_at, last_login_at, policy_ack_at, pd_consent_at, policy_version, level "
                    "FROM mechanics WHERE name = ?", (name,))
    return rows[0] if rows else None


@app.post("/api/login")
def login(req: LoginRequest):
    """Вход механика без пароля (демо: любое имя). Без обоих согласий войти нельзя; время согласия хранится в БД."""
    name = req.name.strip()
    if not name:
        raise HTTPException(400, "Введите имя или табельный номер")
    if not (req.policy_ack and req.pd_consent):
        raise HTTPException(400, "Нужно отметить обе галочки: ознакомление с политикой и согласие на обработку персональных данных")
    now = db.now()
    db.execute("INSERT INTO consents(ts, name, policy_version, policy_ack, pd_consent) VALUES (?,?,?,1,1)",
               (now, name, POLICY_VERSION))
    if _mechanic_row(name):
        db.execute("UPDATE mechanics SET last_login_at = ?, policy_ack_at = ?, pd_consent_at = ?, policy_version = ? "
                   "WHERE name = ?", (now, now, now, POLICY_VERSION, name))
    else:
        db.execute("INSERT INTO mechanics(name, created_at, last_login_at, policy_ack_at, pd_consent_at, policy_version) "
                   "VALUES (?,?,?,?,?,?)", (name, now, now, now, now, POLICY_VERSION))
    return _mechanic_row(name)


@app.get("/api/mechanics/me")
def me(x_mechanic: str | None = Header(default=None)):
    name = _mechanic_name(x_mechanic)
    row = _mechanic_row(name) if name else None
    if not row or not row["pd_consent_at"]:
        raise HTTPException(401, "Нужен вход")
    return row


class LevelRequest(BaseModel):
    level: str = Field(pattern="^(expert|novice)$")


@app.post("/api/mechanics/me/level")
def set_level(req: LevelRequest, x_mechanic: str | None = Header(default=None)):
    """Режим опыта: «Опытный — только главное» или «Новичок — подробно на каждом шаге»."""
    name = _mechanic_name(x_mechanic)
    if not name or not _mechanic_row(name):
        raise HTTPException(401, "Нужен вход")
    db.execute("UPDATE mechanics SET level = ? WHERE name = ?", (req.level, name))
    return _mechanic_row(name)


@app.get("/api/vehicles/{vehicle_id}/journal")
def journal(vehicle_id: str):
    """Журнал ремонта: прошлые диалоги, выполненные шаги, заявки и запросы в техподдержку — кто и когда."""
    if not fleet.get_vehicle(vehicle_id):
        raise HTTPException(404, "Машина не найдена")
    return vehicle_journal(vehicle_id)


@app.get("/api/conversations/{conversation_id}/steps")
def steps(conversation_id: str):
    return conversation_steps(_conv(conversation_id))


class StepRequest(BaseModel):
    done: bool = True


class StepResultRequest(BaseModel):
    result: str | None = Field(default=None, pattern="^(ok|fail)$")   # «В норме» / «Не в норме»; None — снять
    comment: str | None = Field(default=None, max_length=500)          # необязательно, можно голосом
    lang: str | None = Field(default=None, max_length=5)


@app.post("/api/conversations/{conversation_id}/steps/{idx}/result")
def step_result(conversation_id: str, idx: int, req: StepResultRequest, x_mechanic: str | None = Header(default=None)):
    """Результат осмотра по шагу «Хода ремонта»: сохраняется в журнал и сразу передаётся агенту (ход диалога)."""
    conv = _conv(conversation_id)
    name = _mechanic_name(x_mechanic)
    row = _mechanic_row(name) if name else None
    if (row or {}).get("level") == "novice" and req.result:   # новичок — строго по порядку шагов
        cur = conversation_steps(conv)
        first_open = next((s_["idx"] for s_ in cur if not s_["result"]), None)
        if first_open is not None and idx > first_open and not (idx < len(cur) and cur[idx]["result"]):
            raise HTTPException(409, f"Сначала отметьте шаг {first_open + 1}")
    try:
        set_step(conv, idx, mechanic=name, result=req.result, comment=req.comment)
    except KeyError as e:
        raise HTTPException(404, str(e))
    log_step(conv.id, None, "repair_step", str(idx), result=req.result, comment=req.comment, mechanic=name)
    procedure = []
    if req.result == "fail":  # страница с процедурой регулировки этого узла — для заявки (таблица нормы — второй ссылкой)
        from .tools import find_procedure_pages
        st = conversation_steps(conv)[idx]
        excl = [[c_["label"].rsplit(", стр.", 1)[0], c_["pdf_page"]] for c_ in st["cites"]]
        try:
            procedure = find_procedure_pages(conv, st["title"], req.comment, exclude=excl)
        except Exception as e:  # поиск не обязателен для сохранения результата
            log_step(conv.id, None, "error", "find_procedure_pages", error=str(e))
        conv.procedure_refs = procedure
        conv.save()
    shown, note = result_turn_text(conv, idx, procedure)
    if req.result != "fail":
        # «В норме» (или снятая отметка): заявку не предлагаем, ведём к следующему непроверенному шагу или к итогу —
        # детерминированно, без вызова модели
        turn = _scripted_turn(conv, shown, note, name)
    else:
        turn = run_turn(conv, shown, req.lang, mechanic=name, level=(row or {}).get("level"), agent_note=note)
        conv = Conversation.load(conv.id)
        # следующий шаг — кнопкой под ответом (не текстом); в тексте — только итог, если осмотр завершён
        tail = final_text(conv) if repair_summary(conv)["complete"] else ""
        if tail and conv.ui and conv.ui[-1].get("role") == "assistant" and conv.ui[-1].get("text") == turn["message"].get("text"):
            item = conv.ui[-1]
            item["text"] = item["text"].rstrip() + "\n\n" + tail
            if item.get("text_ru"):
                item["text_ru"] = item["text_ru"].rstrip() + "\n\n" + tail
            conv.save()
            turn["message"] = item
        conv = Conversation.load(conv.id)
        if conv.ui and conv.ui[-1].get("role") == "assistant":   # кнопка заявки — только в итоге осмотра
            item = conv.ui[-1]
            item["step_result"] = True
            summ_ = repair_summary(conv)
            item["offer_ticket"] = summ_["ticket_offer"]
            if summ_["next"]:
                item["next_step"] = summ_["next"]
            conv.save()
            turn["message"] = item
    conv = Conversation.load(conv.id)
    return {"steps": conversation_steps(conv), "summary": repair_summary(conv), "user_text": shown, **turn}


def _scripted_turn(conv: Conversation, shown: str, note: str, mechanic: str | None) -> dict:
    """Ответ без модели после «в норме»: записано → следующий шаг (или итог осмотра: всё в норме → дефектовка)."""
    st_text = shown.replace("📋 ", "")
    summ = repair_summary(conv)
    if summ["complete"]:
        text = f"✅ Записано в журнал: {st_text}.\n\n" + final_text(conv, summ)
    else:
        text = f"✅ Записано в журнал: {st_text}. Отклонение по диагностике остаётся — проверяем дальше по руководству."
    item = {"role": "assistant", "text": text, "tools": [], "scripted": True, "step_result": True}
    if summ["next"]:
        item["next_step"] = summ["next"]   # кнопка «➡️ Следующий шаг N: …» → к «Ходу ремонта»
    if summ["ticket_offer"]:
        item["offer_ticket"] = True        # итог осмотра: заявка по шагам «не в норме» или на дефектовку узла
    conv.ui += [{"role": "user", "text": shown, "mechanic": mechanic, "ts": db.now()}, item]
    conv.messages += [{"role": "user", "content": shown + "\n" + note}, {"role": "assistant", "content": text}]
    conv.save()
    log_step(conv.id, None, "answer", "scripted_step_result", text=text)
    return {"turn_id": "scripted", "message": item, "tokens_in": 0, "tokens_out": 0}


@app.get("/api/conversations/{conversation_id}/summary")
def summary(conversation_id: str):
    """Сводка ремонта: проверено X из N, не в норме, заявки, следующий шаг или «осмотр завершён»."""
    return repair_summary(_conv(conversation_id))


@app.post("/api/conversations/{conversation_id}/steps/{idx}")
def mark_step(conversation_id: str, idx: int, req: StepRequest, x_mechanic: str | None = Header(default=None)):
    conv = _conv(conversation_id)
    try:
        out = set_step(conv, idx, req.done, _mechanic_name(x_mechanic))  # совместимость: галочка = «в норме»
    except KeyError as e:
        raise HTTPException(404, str(e))
    log_step(conv.id, None, "repair_step", str(idx), done=req.done, mechanic=_mechanic_name(x_mechanic))
    return out


class SupportRequest(BaseModel):
    message_index: int | None = None


@app.post("/api/conversations/{conversation_id}/support_requests")
def support_request(conversation_id: str, req: SupportRequest | None = None,
                    x_mechanic: str | None = Header(default=None)):
    """«Запрос в техподдержку» по неразрешимому противоречию в руководствах."""
    conv = _conv(conversation_id)
    try:
        return create_support_request(conv, req.message_index if req else None, _mechanic_name(x_mechanic))
    except ToolError as e:
        raise HTTPException(409, str(e))


@app.get("/api/support_requests")
def support_requests(vehicle_id: str | None = None):
    rows = db.query("SELECT * FROM support_requests" + (" WHERE vehicle_id = ?" if vehicle_id else "") +
                    " ORDER BY id DESC", (vehicle_id,) if vehicle_id else ())
    for r in rows:
        r["payload"] = json.loads(r.pop("payload_json") or "{}")
    return rows


def _mechanic_name(x: str | None) -> str | None:
    from urllib.parse import unquote
    return unquote(x).strip()[:80] or None if x else None


@app.post("/api/admin/warmup")
def admin_warmup(token: str | None = None):
    """Прогрев перед демо (кнопка на панели главного механика). Если задан ADMIN_TOKEN — нужен ?token=."""
    if settings.admin_token and token != settings.admin_token:
        raise HTTPException(403, "Нужен токен администратора")
    from .warmup import warmup
    return warmup(render_page=lambda mid, page: _render(mid, page, 1.6))


class ConfirmRequest(BaseModel):
    urgency: str | None = Field(default=None, pattern="^(low|medium|high)$")  # приоритет, выбранный механиком


@app.post("/api/drafts/{draft_id}/confirm")
def confirm_draft(draft_id: str, req: ConfirmRequest | None = None, x_mechanic: str | None = Header(default=None)):
    try:
        return submit_draft(draft_id, (req.urgency if req else None), _mechanic_name(x_mechanic))
    except ToolError as e:
        raise HTTPException(409, str(e))
    except services.ServiceError as e:
        raise HTTPException(502, e.message)


@app.post("/api/drafts/{draft_id}/cancel")
def cancel(draft_id: str):
    cancel_draft(draft_id)
    return {"status": "cancelled"}


@app.get("/api/stats/vehicles/{vehicle_id}")
def vehicle_stats(vehicle_id: str):
    return {"diagnoses": db.query("SELECT created_at, session_id, status, anomaly_type, anomaly_score, confidence, "
                                  "decision, urgency FROM diagnoses WHERE vehicle_id = ? ORDER BY id", (vehicle_id,)),
            "tickets": db.query("SELECT * FROM tickets WHERE vehicle_id = ? ORDER BY id", (vehicle_id,))}


@lru_cache(maxsize=8)
def _doc(manual_id: str):
    return pymupdf.open(manual_path(BY_ID[manual_id]))


@lru_cache(maxsize=64)
def _render(manual_id: str, page: int, zoom: float) -> bytes:
    pix = _doc(manual_id)[page - 1].get_pixmap(matrix=pymupdf.Matrix(zoom, zoom))
    return pix.tobytes("png")


@app.get("/api/manuals/{manual_id}/pages/{page}.png")
def page_png(manual_id: str, page: int, zoom: float = 1.6):
    if manual_id not in BY_ID:
        raise HTTPException(404, "Руководство не найдено")
    if not 1 <= page <= _doc(manual_id).page_count:
        raise HTTPException(404, "Нет такой страницы")
    zoom = min(max(zoom, 0.5), 3.0)
    return Response(_render(manual_id, page, zoom), media_type="image/png",
                    headers={"Cache-Control": "public, max-age=86400"})


# Собранный фронт (frontend/dist) раздаётся тем же сервером
if settings.frontend_dist.exists():
    app.mount("/assets", StaticFiles(directory=settings.frontend_dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        f = settings.frontend_dist / path
        if path and f.is_file():
            return FileResponse(f)
        return FileResponse(settings.frontend_dist / "index.html")
