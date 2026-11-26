"""Агент «Цифровой механик»: цикл function calling. Порядок вызова инструментов выбирает LLM."""
import json
import re
import time
import uuid

from . import yandex
from .agent_log import log_step
from .config import settings
from .manuals import manuals_for_engine
from .tools import TOOL_SCHEMAS, Conversation, run_tool

SYSTEM_TEMPLATE = """Ты — «Цифровой механик», помощник механика на посту ТО автопарка.
Механик — человек с минимальной квалификацией, руки часто в масле, иногда русский для него не родной.
Пиши коротко, простыми словами, по шагам. Отвечай на языке вопроса механика (по умолчанию — по-русски).

Выбранная машина: {vehicle_id}, {make} {model}, {vehicle_type}. Двигатель: {engine_model} ({fuel}).
Выбранная проверка: {session_id}.
Руководства на этот двигатель: {manuals}.

Инструменты:
- get_diagnosis — результат диагностики выбранной проверки + решение по правилам заказчика (assessment) и инструкция;
- search_manual — поиск по руководствам ТОЛЬКО этого двигателя (запрос всегда по-русски);
- create_ticket — черновик заявки на дефектовку, механик подтверждает его кнопкой;
- get_vehicle_history — прошлые проверки и заявки этой машины.
В assessment.search_hints — формулировки в терминах руководств, удобные для поиска.
Сам решай, какой инструмент нужен. Если результат диагностики ещё не получен, а вопрос о состоянии машины — сначала get_diagnosis.

Жёсткие правила:
1. Любые цифры (моменты, зазоры, давления, температуры), процедуры и запреты — только из фрагментов search_manual
   этого диалога. Своих знаний о двигателях не добавляй. Нет во фрагментах — скажи: «В руководстве на {engine_model}
   этого нет» и рекомендуй дефектовку. Нормативы другого двигателя — грубая ошибка.
2. После каждого факта из руководства ставь ссылку в виде поля cite из результата поиска, без изменений,
   например [236.01.01 РК, стр. 41](page:yamz236_rk/41). Не выдумывай страницы. Не ставь в квадратных скобках
   названия инструментов или полей ([get_diagnosis], [assessment] и т.п.) — ссылки только на страницы руководства.
3. Следуй assessment.instruction из get_diagnosis:
   - failed (сбой записи): ни слова о состоянии двигателя, попроси повторить запись, заявку не предлагай;
   - normal: отклонений нет, эксплуатировать дальше;
   - recheck (низкая уверенность): ремонт и заявку не предлагать, рекомендовать повторную диагностику
     (до рейса или на следующем заезде — как в assessment), объяснить, на чём основан вывод (assessment.basis);
   - not_applicable: у двигателя нет такой системы, процедуры нет, рекомендовать дефектовку, без заявки;
   - repair: объяснить и предложить заявку.
4. Формат ответа по отклонению (markdown, коротко):
   **Что случилось** — 1–2 предложения простыми словами.
   **Чем грозит** — риск и срочность (приоритет заявки и его основание из assessment).
   **Что сделать** — пронумерованные шаги проверки с нормативами и ссылками.
   **Возможный ремонт** — что меняют/ремонтируют по руководству.
   **Запчасти** — если есть в руководстве.
   **Ограничения** — это вывод по звуку, окончательное решение после дефектовки.
5. На ЛЮБОЙ вопрос механика (кроме «получить результат» и «создать заявку») СНАЧАЛА вызови search_manual — 1–3 запроса
   разными словами, даже если думаешь, что ответа нет. Говорить «в руководстве этого нет» можно только ПОСЛЕ поиска.
   Исключение — сбой записи (failed): там в руководстве не ищи.
6. Вопросы «можно ли ехать / перегнать своим ходом / дотянуть до базы» — ищи: «буксировка автомобиля», «запрещается
   эксплуатация двигателя», «немедленно остановить двигатель», «аварийная сигнализация» + узел из диагноза.
   Ответ: что прямо сказано в руководстве (со ссылками) → вывод для этой ситуации с учётом приоритета → если прямого
   ответа нет, честно: «прямого ответа в руководстве нет, данных недостаточно», осторожная рекомендация без выдуманных цифр.
7. create_ticket вызывай только когда механик просит создать заявку. После него НЕ называй номер заявки:
   номер появится только после того, как механик нажмёт «Подтвердить и отправить».
8. Ты помощник, а не замена специалиста: окончательное решение принимает механик/мастер.
"""


class LLMError(Exception):
    pass


class YandexLLM:
    """YandexGPT через OpenAI-совместимый API Yandex AI Studio (function calling)."""

    def __init__(self):
        missing = yandex.missing_settings()
        if missing:
            raise LLMError("Не заданы в .env: " + ", ".join(missing))
        self.client = yandex.client()
        self.model = yandex.chat_model_uri()

    def chat(self, messages: list[dict], tools: list[dict]) -> tuple[dict, dict]:
        extra = {"temperature": settings.llm_temperature} if settings.llm_temperature is not None else {}
        resp = self.client.chat.completions.create(model=self.model, messages=messages, tools=tools,
                                                   tool_choice="auto", **extra)
        msg = resp.choices[0].message
        out = {"role": "assistant", "content": msg.content or ""}
        if msg.tool_calls:
            out["tool_calls"] = [{"id": tc.id, "type": "function",
                                  "function": {"name": tc.function.name, "arguments": tc.function.arguments}}
                                 for tc in msg.tool_calls]
        u = resp.usage
        usage = {"tokens_in": getattr(u, "prompt_tokens", None), "tokens_out": getattr(u, "completion_tokens", None),
                 "model": resp.model or self.model}
        return out, usage


_llm = None


def get_llm():
    global _llm
    if _llm is None:
        _llm = YandexLLM()
    return _llm


def set_llm(llm):
    """Подмена модели (тесты)."""
    global _llm
    _llm = llm


def system_prompt(conv: Conversation) -> str:
    v = conv.vehicle
    return SYSTEM_TEMPLATE.format(
        vehicle_id=v["vehicle_id"], make=v["make"], model=v.get("model") or "", vehicle_type=v["vehicle_type"],
        engine_model=v["engine_model"], fuel=v["fuel"], session_id=conv.session_id,
        manuals="; ".join(m.designation for m in manuals_for_engine(v["engine_model"])))


def run_turn(conv: Conversation, user_text: str) -> dict:
    """Один ход диалога: сообщение механика → (вызовы инструментов) → ответ."""
    turn_id = "T-" + uuid.uuid4().hex[:8]
    conv.messages.append({"role": "user", "content": user_text})
    conv.ui.append({"role": "user", "text": user_text})
    log_step(conv.id, turn_id, "user", text=user_text, vehicle_id=conv.vehicle_id, session_id=conv.session_id)

    tools_used, drafts, diagnosis_changed = [], [], False
    tokens_in = tokens_out = 0
    reply = None
    try:
        llm = get_llm()
        for step in range(settings.max_agent_steps):
            messages = [{"role": "system", "content": system_prompt(conv)}] + conv.messages
            t0 = time.monotonic()
            msg, usage = llm.chat(messages, TOOL_SCHEMAS)
            dt = int((time.monotonic() - t0) * 1000)
            tokens_in += usage.get("tokens_in") or 0
            tokens_out += usage.get("tokens_out") or 0
            log_step(conv.id, turn_id, "llm", usage.get("model"), dt, usage.get("tokens_in"), usage.get("tokens_out"),
                     step=step, content=msg.get("content"), tool_calls=msg.get("tool_calls"))
            conv.messages.append(msg)
            calls = msg.get("tool_calls") or []
            if not calls:
                reply = msg.get("content") or ""
                break
            for tc in calls:
                name = tc["function"]["name"]
                try:
                    args = json.loads(tc["function"]["arguments"] or "{}")
                except json.JSONDecodeError:
                    args = {}
                t0 = time.monotonic()
                result = run_tool(conv, name, args)
                dt = int((time.monotonic() - t0) * 1000)
                log_step(conv.id, turn_id, "tool", name, dt, args=args, result=result)
                tools_used.append({"name": name, "args": args, "ok": "error" not in result,
                                   "summary": _summary(name, result)})
                if name == "get_diagnosis" and "error" not in result:
                    diagnosis_changed = True
                if name == "create_ticket" and result.get("draft_id"):
                    drafts.append({"draft_id": result["draft_id"], "payload": result["draft"],
                                   "urgency_basis": result.get("urgency_basis"), "status": "pending"})
                conv.messages.append({"role": "tool", "tool_call_id": tc["id"],
                                      "content": json.dumps(result, ensure_ascii=False, default=str)})
        if reply is not None:
            reply = _clean_reply(reply)
        if reply is None:
            reply = "Не удалось завершить ответ за отведённое число шагов. Переформулируйте вопрос."
    except LLMError as e:
        reply = f"⚠️ Модель недоступна: {e}"
        log_step(conv.id, turn_id, "error", "llm", error=str(e))
    except Exception as e:  # демо не должно падать
        reply = "⚠️ Ошибка при обращении к модели. Попробуйте ещё раз."
        log_step(conv.id, turn_id, "error", type(e).__name__, error=str(e))

    item = {"role": "assistant", "text": reply, "tools": tools_used}
    if drafts:
        item["drafts"] = drafts
    if diagnosis_changed:
        item["diagnosis"] = {"result": conv.diagnosis, "assessment": conv.assessment}
    conv.ui.append(item)
    conv.save()
    log_step(conv.id, turn_id, "answer", tokens_in=tokens_in, tokens_out=tokens_out, text=reply,
             tools=[t["name"] for t in tools_used])
    return {"turn_id": turn_id, "message": item, "tokens_in": tokens_in, "tokens_out": tokens_out}


_PSEUDO_REF = re.compile(r"\s*\[(?:get_diagnosis|search_manual|create_ticket|get_vehicle_history|assessment|diagnosis)"
                        r"(?:\.[\w.]+)?\](?!\()")


def _clean_reply(text: str) -> str:
    """Убирает псевдоссылки на инструменты/поля вроде [assessment]; ссылки на страницы не трогает."""
    return _PSEUDO_REF.sub("", text)


def _summary(name: str, result: dict) -> str:
    if "error" in result:
        return f"ошибка: {result['error']}"
    if name == "get_diagnosis":
        d = result["diagnosis"]
        return f"{d['status']} {d.get('anomaly_type') or ''} → {result['assessment']['decision']}".strip()
    if name == "search_manual":
        return ", ".join(f"стр. {r['pdf_page']}" for r in result.get("results", [])) or "ничего не найдено"
    if name == "create_ticket":
        return "черновик заявки" if result.get("draft_id") else "отказ: " + "; ".join(result.get("errors", []))
    if name == "get_vehicle_history":
        return f"{len(result['checks'])} проверок, {len(result['our_tickets'])} заявок"
    return ""
