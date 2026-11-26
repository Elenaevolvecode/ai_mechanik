"""Инструменты агента. LLM сама решает, какой вызвать (F5).

Внутри инструментов — только валидация и защиты, а не сценарий:
* машину, проверку и двигатель подставляет бэкенд из выбранного механиком ТС;
* get_diagnosis помечает непригодную запись: «выводов не делать»;
* create_ticket проверяет допустимость заявки и ссылки, создаёт ЧЕРНОВИК; в ТОиР он уходит
  только после подтверждения механиком (submit_draft).
"""
import json
import logging
import re
import uuid

from . import db, fleet, services, yandex
from .agent_log import log_step
from .history import vehicle_history
from .manuals import BY_DESIGNATION, BY_ID, manuals_for_engine
from .policy import assess
from .rag import get_index

log = logging.getLogger(__name__)

TOOL_SCHEMAS = [
    {"type": "function", "function": {
        "name": "get_diagnosis",
        "description": ("Получить результат акустической диагностики двигателя от ML-сервиса для машины и проверки, "
                        "которые выбрал механик. Вызывай, когда механик просит результат диагностики или когда без "
                        "результата проверки нельзя ответить. Возвращает вердикт, решение по правилам и инструкцию."),
        "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
    }},
    {"type": "function", "function": {
        "name": "search_manual",
        "description": ("Поиск по руководствам на двигатель выбранной машины (руководства других двигателей недоступны). "
                        "Возвращает фрагменты с обозначением документа, номером страницы PDF и готовой ссылкой cite. "
                        "Пиши запрос по-русски техническими словами, как в руководстве (например «момент затяжки болтов "
                        "крышек коренных подшипников», «давление масла номинальное», «буксировка»). Можно вызывать "
                        "несколько раз с разными формулировками."),
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string", "description": "Поисковый запрос на русском языке"},
        }, "required": ["query"], "additionalProperties": False},
    }},
    {"type": "function", "function": {
        "name": "create_ticket",
        "description": ("Подготовить заявку на дефектовку в ТОиР. Вызывай только по просьбе механика создать заявку и только "
                        "после get_diagnosis и search_manual. Машина, проверка, тип неисправности и приоритет подставляются "
                        "автоматически. Заявка НЕ отправляется сразу: механику показывается черновик с кнопкой "
                        "подтверждения. Работы и запчасти бери только из найденных фрагментов руководства, ссылки — только на "
                        "найденные страницы."),
        "parameters": {"type": "object", "properties": {
            "conclusion": {"type": "string", "description": "Диагноз простыми словами, 1–2 предложения"},
            "operations": {"type": "array", "items": {"type": "string"},
                           "description": "Работы по дефектовке и ремонту из руководства, по шагам"},
            "spare_parts": {"type": "array", "items": {"type": "string"},
                            "description": "Запчасти из руководства, может быть пустым"},
            "references": {"type": "array", "description": "Источники: документ и страница PDF из результатов search_manual",
                           "items": {"type": "object", "properties": {
                               "manual": {"type": "string", "description": "Поле manual из результата поиска"},
                               "pdf_page": {"type": "integer"}},
                               "required": ["manual", "pdf_page"], "additionalProperties": False}},
        }, "required": ["conclusion", "operations", "spare_parts", "references"], "additionalProperties": False},
    }},
    {"type": "function", "function": {
        "name": "get_vehicle_history",
        "description": ("История этой машины: прошлые проверки (статус, тип, anomaly_score, дата), динамика anomaly_score, "
                        "повторы того же типа и созданные ранее заявки. Вызывай после get_diagnosis при отклонении или "
                        "передиагностике, чтобы сравнить с прошлыми проверками, и когда механик спрашивает об истории."),
        "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
    }},
]


class ToolError(Exception):
    pass


class Conversation:
    """Состояние диалога по одной машине и проверке. Хранится в SQLite."""

    def __init__(self, conversation_id: str, vehicle_id: str, session_id: str, state: dict | None = None):
        self.id, self.vehicle_id, self.session_id = conversation_id, vehicle_id, session_id
        s = state or {}
        self.messages: list[dict] = s.get("messages", [])
        self.diagnosis: dict | None = s.get("diagnosis")
        self.assessment: dict | None = s.get("assessment")
        self.seen_pages: list[list] = s.get("seen_pages", [])   # [[designation, page], ...]
        self.ui: list[dict] = s.get("ui", [])                     # что показываем в чате
        self.lang: str | None = s.get("lang")                     # язык механика (голосовой ввод)

    @property
    def vehicle(self) -> dict:
        return fleet.get_vehicle(self.vehicle_id)

    @classmethod
    def create(cls, vehicle_id: str, session_id: str) -> "Conversation":
        c = cls("C-" + uuid.uuid4().hex[:12], vehicle_id, session_id)
        db.execute("INSERT INTO conversations(conversation_id, created_at, updated_at, vehicle_id, session_id, state_json) "
                   "VALUES (?,?,?,?,?,?)", (c.id, db.now(), db.now(), vehicle_id, session_id, db.dumps(c.state())))
        return c

    @classmethod
    def load(cls, conversation_id: str) -> "Conversation | None":
        rows = db.query("SELECT * FROM conversations WHERE conversation_id = ?", (conversation_id,))
        if not rows:
            return None
        r = rows[0]
        return cls(r["conversation_id"], r["vehicle_id"], r["session_id"], json.loads(r["state_json"]))

    def state(self) -> dict:
        return {"messages": self.messages, "diagnosis": self.diagnosis, "assessment": self.assessment,
                "seen_pages": self.seen_pages, "ui": self.ui, "lang": self.lang}

    def save(self):
        db.execute("UPDATE conversations SET state_json = ?, updated_at = ? WHERE conversation_id = ?",
                   (db.dumps(self.state()), db.now(), self.id))


# ---------- реализации ----------

def get_diagnosis(conv: Conversation) -> dict:
    v = conv.vehicle
    diag = services.diagnose(conv.vehicle_id, conv.session_id)
    a = assess(diag, v)
    conv.diagnosis, conv.assessment = diag, a
    db.execute(
        "INSERT INTO diagnoses(created_at, conversation_id, vehicle_id, session_id, status, anomaly_type, anomaly_score, "
        "confidence, signal_quality, decision, urgency, raw_json) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (db.now(), conv.id, conv.vehicle_id, conv.session_id, diag.get("status"), diag.get("anomaly_type"),
         diag.get("anomaly_score"), diag.get("confidence"), diag.get("signal_quality"), a["decision"], a["urgency"],
         db.dumps(diag)))
    out = {"diagnosis": diag, "vehicle": fleet.vehicle_card(v), "assessment": a}
    if a["decision"] != "failed":  # B1: память по машине — динамика и прошлые заявки сразу в результате
        h = vehicle_history(conv.vehicle_id, conv.session_id)
        out["history"] = {"trend": h["trend"], "summary": h["summary"],
                          "previous_checks": [f"{c['checked_at'][:10]} {c['session_id']}: {c['decision_title']}"
                                              + (f", {c['anomaly_type']}, балл {c['anomaly_score']}" if c["anomaly_type"] else "")
                                              for c in h["checks"][:-1]]}
    if a["decision"] == "failed":
        out["do_not_conclude"] = True
        out["note"] = "Запись непригодна. Выводов о двигателе не делать, попросить повторить запись."
    return out


_NON_RU_CYR = set("ўқғҳӣҷӯөүңәіұһ")  # узбекская, таджикская, киргизская, казахская кириллица


def needs_translation(query: str) -> bool:
    """Запрос не на русском: мало кириллицы или есть буквы других кириллических алфавитов."""
    letters = [c for c in query.lower() if c.isalpha()]
    if not letters:
        return False
    cyr = sum(1 for c in letters if "а" <= c <= "я" or c == "ё" or c in _NON_RU_CYR)
    return cyr / len(letters) < 0.6 or any(c in _NON_RU_CYR for c in letters)


def search_manual(conv: Conversation, query: str) -> dict:
    engine = conv.vehicle["engine_model"]
    original = query
    if needs_translation(query):  # руководства на русском: сначала переводим запрос
        try:
            query = yandex.translate_to_russian(query)
        except Exception as e:  # без перевода ищем как есть
            log.warning("Перевод запроса не удался: %s", e)
    results = get_index().search(query, engine, k=6)
    for r in results:
        key = [r["manual"], r["pdf_page"]]
        if key not in conv.seen_pages:
            conv.seen_pages.append(key)
    docs = [m.designation for m in manuals_for_engine(engine)]
    tr = {"query_original": original, "query_ru": query} if query != original else {}
    if not results:
        return {**tr, "engine_model": engine, "manuals": docs, "results": [],
                "note": f"В руководствах на {engine} ничего не найдено по этому запросу."}
    return {**tr, "engine_model": engine, "manuals": docs,
            "results": [{**{k: r[k] for k in ("manual", "pdf_page", "cite", "text")},
                         **({"source": "OCR: распознано с изображения страницы, цифры могут быть ошибочны — "
                                       "нормативы отсюда не брать, только сослаться на рисунок"} if r.get("ocr") else {})}
                        for r in results],
            "note": "Цифры и процедуры бери только из этих фрагментов. Если ответа в них нет — так и скажи."}


def _normalize_manual(name: str) -> str | None:
    name = (name or "").strip()
    if name in BY_DESIGNATION:
        return name
    if name in BY_ID:
        return BY_ID[name].designation
    for d in BY_DESIGNATION:  # допускаем небольшое расхождение в написании
        if name and (name.lower() in d.lower() or d.lower() in name.lower()):
            return d
    return None


_MD_LINK = re.compile(r"\s*\[([^\]]*)\]\((?:page:)[^)]*\)")


def _plain(text: str) -> str:
    """Убирает из текста заявки markdown-ссылки на страницы: источники передаются в references."""
    return re.sub(r"\s{2,}", " ", _MD_LINK.sub("", text)).strip(" ;,")


def validate_ticket(conv: Conversation, conclusion: str, operations: list, spare_parts: list,
                    references: list) -> tuple[dict, list[str]]:
    """Проверка заявки. Возвращает (payload, ошибки). При ошибках заявку не отправляем."""
    errors: list[str] = []
    a, d = conv.assessment, conv.diagnosis
    if not d or not a:
        return {}, ["Сначала нужно получить результат диагностики (get_diagnosis)."]
    if d.get("status") != "anomaly":
        errors.append(f"Статус проверки «{d.get('status')}», а заявка создаётся только при отклонении (anomaly).")
    elif a["decision"] == "recheck":
        errors.append("Уверенность модели низкая: по правилам нужна повторная диагностика, а не ремонт. Заявку не создаём.")
    elif a["decision"] == "not_applicable":
        errors.append("Тип неисправности не подходит к этому двигателю, процедуры в руководстве нет: нужна дефектовка без заявки.")
    conclusion = _plain(conclusion or "")
    operations = [_plain(str(o)) for o in (operations or []) if _plain(str(o))]
    spare_parts = [_plain(str(p)) for p in (spare_parts or []) if _plain(str(p))]
    if not conclusion:
        errors.append("Пустой диагноз (conclusion).")
    if not operations:
        errors.append("Нет работ (operations).")
    allowed = {m.designation for m in manuals_for_engine(conv.vehicle["engine_model"])}
    refs, bad = [], []
    for r in references or []:
        manual = _normalize_manual(r.get("manual", "") if isinstance(r, dict) else "")
        try:
            page = int(r.get("pdf_page"))
        except (TypeError, ValueError, AttributeError):
            page = None
        if not manual or manual not in allowed:
            bad.append(f"{r}: документ не относится к руководствам двигателя {conv.vehicle['engine_model']}")
        elif page is None or [manual, page] not in conv.seen_pages:
            bad.append(f"{manual}, стр. {page}: этой страницы не было среди найденных фрагментов")
        elif {"manual": manual, "pdf_page": page} not in refs:
            refs.append({"manual": manual, "pdf_page": page})
    if bad:
        errors.append("Невалидные ссылки: " + "; ".join(bad))
    if not refs:
        errors.append("Нет ни одной валидной ссылки на руководство (references).")
    payload = {
        "vehicle_id": conv.vehicle_id, "session_id": conv.session_id, "anomaly_type": d.get("anomaly_type"),
        "conclusion": conclusion, "urgency": a.get("urgency"), "operations": operations,
        "spare_parts": spare_parts, "references": refs,
    }
    return payload, errors


def create_ticket(conv: Conversation, conclusion: str, operations: list, spare_parts: list, references: list) -> dict:
    payload, errors = validate_ticket(conv, conclusion, operations, spare_parts, references)
    if errors:
        return {"created": False, "errors": errors,
                "note": "Заявка не подготовлена. Объясни механику причину простыми словами."}
    draft_id = "D-" + uuid.uuid4().hex[:10]
    db.execute("INSERT INTO drafts(draft_id, created_at, conversation_id, vehicle_id, session_id, payload_json, "
               "urgency_basis, status) VALUES (?,?,?,?,?,?,?, 'pending')",
               (draft_id, db.now(), conv.id, conv.vehicle_id, conv.session_id, db.dumps(payload),
                conv.assessment.get("urgency_basis")))
    return {"created": False, "draft_id": draft_id, "draft": payload, "urgency_basis": conv.assessment.get("urgency_basis"),
            "note": ("Черновик показан механику с кнопкой «Подтвердить и отправить». В ТОиР он ещё НЕ отправлен. "
                     "Коротко скажи механику проверить черновик и нажать кнопку. Номер заявки не выдумывай.")}


def get_vehicle_history(conv: Conversation) -> dict:
    h = vehicle_history(conv.vehicle_id, conv.session_id)
    h["note"] = ("Используй summary: скажи механику коротко о динамике (растёт ли отклонение, повторяется ли тип, "
                 "были ли заявки). Будущие проверки не показываются.")
    return h


def submit_draft(draft_id: str) -> dict:
    """Отправка подтверждённого механиком черновика в ТОиР (повторная проверка перед отправкой)."""
    rows = db.query("SELECT * FROM drafts WHERE draft_id = ?", (draft_id,))
    if not rows:
        raise ToolError("Черновик не найден")
    d = rows[0]
    if d["status"] == "sent":
        return {"ticket_id": d["ticket_id"], "status": "created", "already_sent": True}
    if d["status"] != "pending":
        raise ToolError(f"Черновик в статусе {d['status']}, отправить нельзя")
    conv = Conversation.load(d["conversation_id"])
    p = json.loads(d["payload_json"])
    payload, errors = validate_ticket(conv, p["conclusion"], p["operations"], p["spare_parts"], p["references"])
    if errors:
        raise ToolError("; ".join(errors))
    resp = services.create_ticket(payload)
    ticket_id = resp["ticket_id"]
    db.execute("UPDATE drafts SET status = 'sent', ticket_id = ? WHERE draft_id = ?", (ticket_id, draft_id))
    db.execute("INSERT INTO tickets(created_at, ticket_id, draft_id, conversation_id, vehicle_id, session_id, anomaly_type, "
               "urgency, payload_json) VALUES (?,?,?,?,?,?,?,?,?)",
               (db.now(), ticket_id, draft_id, conv.id, conv.vehicle_id, conv.session_id, payload["anomaly_type"],
                payload["urgency"], db.dumps(payload)))
    note = f"Механик подтвердил черновик {draft_id}. Заявка отправлена в ТОиР, номер {ticket_id}."
    conv.messages.append({"role": "user", "content": f"[система] {note}"})
    conv.ui.append({"role": "system", "kind": "ticket", "text": f"✅ Заявка {ticket_id} создана", "ticket_id": ticket_id})
    conv.save()
    log_step(conv.id, None, "ticket", "submit_draft", draft_id=draft_id, ticket_id=ticket_id, payload=payload)
    return {"ticket_id": ticket_id, "status": resp.get("status", "created")}


def cancel_draft(draft_id: str):
    db.execute("UPDATE drafts SET status = 'cancelled' WHERE draft_id = ? AND status = 'pending'", (draft_id,))


IMPL = {
    "get_diagnosis": get_diagnosis,
    "search_manual": search_manual,
    "create_ticket": create_ticket,
    "get_vehicle_history": get_vehicle_history,
}


def run_tool(conv: Conversation, name: str, args: dict) -> dict:
    fn = IMPL.get(name)
    if fn is None:
        return {"error": f"Неизвестный инструмент {name}"}
    try:
        return fn(conv, **args)
    except services.ServiceError as e:
        return {"error": e.message, "service": e.service,
                "note": "Внешний сервис вернул ошибку. Сообщи механику, выводов не делай."}
    except TypeError as e:
        return {"error": f"Неверные аргументы: {e}"}
