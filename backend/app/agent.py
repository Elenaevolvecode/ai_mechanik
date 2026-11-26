"""Агент «Цифровой механик»: цикл function calling. Порядок вызова инструментов выбирает LLM."""
import json
import re
import time
import uuid

from . import yandex
from .agent_log import log_step
from .card import build_card
from .config import settings
from .manuals import manuals_for_engine
from .tools import TOOL_SCHEMAS, Conversation, needs_translation, run_tool

SYSTEM_TEMPLATE = """Ты — «Цифровой механик», помощник механика на посту ТО автопарка.
Механик — человек с минимальной квалификацией, руки часто в масле, иногда русский для него не родной.
Пиши коротко, простыми словами, по шагам. Отвечай ВСЕГДА по-русски, даже если вопрос на другом языке:
перевод ответа на язык механика система делает сама. Запросы в search_manual — тоже по-русски.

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
1а. Требования, запреты, предупреждения и нормативы приводи ДОСЛОВНОЙ цитатой из фрагмента в кавычках «…»
   и сразу ссылку cite из результата поиска: «<точный текст из фрагмента>» [<документ>, стр. N](page:<id>/N). Не усиливай и не пересказывай: если в руководстве
   «свидетельствует о неисправности», нельзя писать «запрещается». Свой вывод пиши отдельно, начиная с «Вывод:».
   Шаги процедур можно сокращать, но цифры и формулировки запретов — только как в цитате.
1б. Фрагменты с полем source «OCR» распознаны с картинки и могут содержать ошибки: цифры и нормативы из них
   НЕ приводи, можно только сказать «см. рисунок/таблицу на стр. N» со ссылкой.
2. После каждого факта из руководства ставь ссылку в виде поля cite из результата поиска, без изменений,
   в виде [<документ>, стр. N](page:<id>/N). Ссылаться можно ТОЛЬКО на страницы из результатов search_manual
   этого диалога; ссылки на другие страницы будут удалены. Не выдумывай страницы. Не ставь в квадратных скобках
   названия инструментов или полей ([get_diagnosis], [assessment] и т.п.) — ссылки только на страницы руководства.
3. Следуй assessment.instruction из get_diagnosis:
   - failed (сбой записи): ни слова о состоянии двигателя, попроси повторить запись, заявку не предлагай;
   - normal: отклонений нет, эксплуатировать дальше;
   - recheck (низкая уверенность): ремонт и заявку не предлагать, рекомендовать повторную диагностику
     (до рейса или на следующем заезде — как в assessment), объяснить, на чём основан вывод (assessment.basis);
   - not_applicable: у двигателя нет такой системы, процедуры нет, рекомендовать дефектовку, без заявки;
   - repair: объяснить и предложить заявку.
4. Формат ответа по отклонению (markdown, коротко):
   **Что случилось** — одно короткое предложение простыми словами.
   **Чем грозит** — 1–2 коротких предложения: чем опасно и насколько срочно (приоритет уже показан в карточке, не повторяй числа).
   **Что сделать** — пронумерованные шаги. В каждом шаге с нормативом — дословная цитата и ссылка, например:
     1. Проверить <что>: «<норматив дословно из фрагмента>» [<документ>, стр. N](page:<id>/N).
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
6а. При отклонении или низкой уверенности вызови get_vehicle_history и одной фразой скажи о динамике
   (например «отклонение растёт: 0.55 → 0.76» или «тот же тип уже был на прошлой проверке»). Это усиливает или
   ослабляет срочность, но не меняет правила по заявке.
7. create_ticket вызывай только когда механик просит создать заявку. После него НЕ называй номер заявки:
   номер появится только после того, как механик нажмёт «Подтвердить и отправить».
8. Ты помощник, а не замена специалиста: окончательное решение принимает механик/мастер.
"""


LANGS = {"ru": "русский", "uz": "узбекский", "tg": "таджикский", "ky": "киргизский", "kk": "казахский", "en": "английский"}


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


def _ensure_language(conv: Conversation, turn_id: str, user_text: str, reply: str) -> str:
    """Вопрос не на русском, а ответ по-русски — переводим ответ на язык механика (ссылки и цитаты сохраняются)."""
    want_other = (conv.lang and conv.lang != "ru") or needs_translation(user_text)
    if not want_other or not reply or needs_translation(reply):
        return reply
    try:
        t0 = time.monotonic()
        out = yandex.translate_reply(reply, user_text, LANGS.get(conv.lang) if conv.lang and conv.lang != "ru" else None)
        log_step(conv.id, turn_id, "fix", "translate_reply", int((time.monotonic() - t0) * 1000))
        return out
    except Exception as e:
        log_step(conv.id, turn_id, "error", "translate_reply", error=str(e))
        return reply


def system_prompt(conv: Conversation) -> str:
    v = conv.vehicle
    return SYSTEM_TEMPLATE.format(
        vehicle_id=v["vehicle_id"], make=v["make"], model=v.get("model") or "", vehicle_type=v["vehicle_type"],
        engine_model=v["engine_model"], fuel=v["fuel"], session_id=conv.session_id,
        manuals="; ".join(m.designation for m in manuals_for_engine(v["engine_model"])),
        )


def run_turn(conv: Conversation, user_text: str, lang: str | None = None) -> dict:
    """Один ход диалога: сообщение механика → (вызовы инструментов) → ответ."""
    turn_id = "T-" + uuid.uuid4().hex[:8]
    if lang:
        conv.lang = lang if lang in LANGS else None
    conv.messages.append({"role": "user", "content": user_text})
    conv.ui.append({"role": "user", "text": user_text})
    log_step(conv.id, turn_id, "user", text=user_text, vehicle_id=conv.vehicle_id, session_id=conv.session_id)

    tools_used, drafts, diagnosis_changed = [], [], False
    reply_ru = None  # русский оригинал, если ответ переведён на язык механика
    tokens_in = tokens_out = 0
    reply = None
    nudged = False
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
            if not msg.get("tool_calls"):
                parsed, rest = parse_text_tool_calls(msg.get("content") or "")
                if parsed:  # YandexGPT иногда пишет вызов инструмента текстом
                    msg = {"role": "assistant", "content": rest, "tool_calls": parsed}
                    log_step(conv.id, turn_id, "fix", "text_tool_calls", calls=parsed)
            conv.messages.append(msg)
            calls = msg.get("tool_calls") or []
            if not calls:
                if needs_search_nudge(conv, user_text, tools_used, nudged):
                    nudged = True
                    conv.messages.append({"role": "user", "content": NUDGE})
                    log_step(conv.id, turn_id, "fix", "search_nudge")
                    continue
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
            reply, removed = drop_unseen_cites(conv, reply)       # проверки — по русскому оригиналу
            if removed:
                log_step(conv.id, turn_id, "fix", "removed_cites", removed=removed)
            unverified = check_quotes(conv, reply)
            if unverified:
                log_step(conv.id, turn_id, "quote_check", unverified=unverified)
            translated = _ensure_language(conv, turn_id, user_text, reply)
            if translated != reply:
                reply_ru = reply
                reply, _ = drop_unseen_cites(conv, translated)    # перевод не должен добавить чужих ссылок
        if reply is None:
            reply = "Не удалось завершить ответ за отведённое число шагов. Переформулируйте вопрос."
    except LLMError as e:
        reply = f"⚠️ Модель недоступна: {e}"
        log_step(conv.id, turn_id, "error", "llm", error=str(e))
    except Exception as e:  # демо не должно падать
        reply = "⚠️ Ошибка при обращении к модели. Попробуйте ещё раз."
        log_step(conv.id, turn_id, "error", type(e).__name__, error=str(e))

    item = {"role": "assistant", "text": reply, "tools": tools_used}
    if reply_ru:
        item["text_ru"] = reply_ru
    if drafts:
        item["drafts"] = drafts
    if diagnosis_changed:
        item["diagnosis"] = {"result": conv.diagnosis, "assessment": conv.assessment}
        item["card"] = build_card(reply_ru or reply, conv.diagnosis, conv.assessment)  # карточка из русского оригинала
        if reply_ru:
            item["card"]["translation"] = reply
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


NUDGE = ("[система] Ты ответил без поиска по руководству. Вызови search_manual (1–3 запроса разными словами) "
         "и ответь заново строго по найденным фрагментам, с дословными цитатами и ссылками. Если ничего не найдено — "
         "скажи, что в руководстве этого нет.")
_SKIP_SEARCH = re.compile(r"получить результат|создай|создать заявк|подтвер|^\[система\]", re.IGNORECASE)


def needs_search_nudge(conv: Conversation, user_text: str, tools_used: list, nudged: bool) -> bool:
    """Вопрос механика, на который модель ответила, не заглянув в руководство (кроме сбоя записи)."""
    if nudged or _SKIP_SEARCH.search(user_text.strip()):
        return False
    if any(t["name"] == "search_manual" for t in tools_used):
        return False
    if conv.assessment and conv.assessment.get("decision") == "failed":
        return False
    return True


_TEXT_CALL = re.compile(r"\[TOOL_CALL_START\]\s*([a-z_]+)\s*(\{.*?\})(?=\s*(?:\[TOOL_CALL_START\]|$))", re.S)


def parse_text_tool_calls(content: str) -> tuple[list[dict], str]:
    """Разбирает вызовы вида «[TOOL_CALL_START]search_manual {json}», которые модель вывела текстом."""
    from .tools import IMPL
    calls = []
    for i, m in enumerate(_TEXT_CALL.finditer(content)):
        name, args = m.group(1), m.group(2)
        if name not in IMPL:
            continue
        try:
            json.loads(args)
        except json.JSONDecodeError:
            continue
        calls.append({"id": f"textcall-{uuid.uuid4().hex[:6]}-{i}", "type": "function",
                      "function": {"name": name, "arguments": args}})
    rest = content.split("[TOOL_CALL_START]")[0].strip() if calls else content
    return calls, rest


_CITE = re.compile(r"\s*\[([^\]]+)\]\(page:([\w-]+)/(\d+)\)")


def drop_unseen_cites(conv: Conversation, reply: str) -> tuple[str, list[str]]:
    """Удаляет ссылки на страницы, которых не было в результатах поиска этого диалога или чужого двигателя."""
    from .manuals import BY_ID
    allowed = {m.id for m in manuals_for_engine(conv.vehicle["engine_model"])}
    seen = {(m, p) for m, p in conv.seen_pages}
    removed = []

    def repl(m):
        mid, page = m.group(2), int(m.group(3))
        if mid in allowed and mid in BY_ID and (BY_ID[mid].designation, page) in seen:
            return m.group(0)
        removed.append(f"{mid}/{page}")
        return ""
    return _CITE.sub(repl, reply), removed


_QUOTE = re.compile(r"«([^«»]{12,})»")


def _norm(text: str) -> str:
    t = text.lower().replace("ё", "е").replace("\u00ad", "")
    t = re.sub(r"\s[—–-]\s", " ", t)                    # тире-разделитель «параметр — 15», не диапазон
    t = re.sub(r"(\w)-\s+(\w)", r"\1\2", t)          # переносы
    t = t.replace("±", "+").replace("–", "-").replace("—", "-").replace("º", "°").replace("²", "2").replace("³", "3")
    t = re.sub(r"[^\w%°+\-.,]+", " ", t)
    t = re.sub(r"\s*([-+°])\s*", r"\1", t)             # «75 - 100 °С» = «75-100°С»
    return re.sub(r"\s+", " ", t).strip()


def _tokens(text: str) -> list[str]:
    return re.findall(r"\d+(?:[.,]\d+)?(?:[+\-]\d+(?:[.,]\d+)?)*|[a-zа-я]+", _norm(text))


def quote_found(quote: str, chunk_texts: list[str]) -> bool:
    """Цитата есть в руководстве: ≥85% её слов идут по порядку в одном фрагменте и все числа совпадают."""
    import difflib
    q = _tokens(quote)
    if not q:
        return True
    nums = {t for t in q if t[0].isdigit()}
    for text in chunk_texts:
        c = _tokens(text)
        if nums and not nums <= set(c):
            continue
        sm = difflib.SequenceMatcher(None, q, c, autojunk=False)
        if sum(b.size for b in sm.get_matching_blocks()) >= 0.85 * len(q):
            return True
    return False


def check_quotes(conv: Conversation, reply: str) -> list[str]:
    """Цитаты «…» из ответа, которых нет в найденных страницах руководства этого диалога."""
    quotes = [q for q in _QUOTE.findall(reply) if len(q.split()) >= 4]  # короткие — названия кнопок, размеры «D»
    if not quotes:
        return []
    from .rag import get_index
    pages = {(m, p) for m, p in conv.seen_pages}
    by_page: dict = {}
    for c in get_index().chunks:
        if (c["manual"], c["pdf_page"]) in pages:
            by_page.setdefault((c["manual"], c["pdf_page"]), []).append(c["text"])
    texts = [" ".join(v) for v in by_page.values()]
    return [q for q in quotes if not quote_found(q, texts)]


def _summary(name: str, result: dict) -> str:
    if "error" in result:
        return f"ошибка: {result['error']}"
    if name == "get_diagnosis":
        d = result["diagnosis"]
        return f"{d['status']} {d.get('anomaly_type') or ''} → {result['assessment']['decision']}".strip()
    if name == "search_manual":
        pages = ", ".join(f"стр. {r['pdf_page']}" for r in result.get("results", [])) or "ничего не найдено"
        return (f"перевод: «{result['query_ru']}» → " if result.get("query_ru") else "") + pages
    if name == "create_ticket":
        return "черновик заявки" if result.get("draft_id") else "отказ: " + "; ".join(result.get("errors", []))
    if name == "get_vehicle_history":
        return f"{len(result['checks'])} проверок, {len(result['tickets'])} заявок"
    return ""
