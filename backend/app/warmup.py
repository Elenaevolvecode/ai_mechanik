"""Прогрев перед демо: индекс, кэш промпта у модели, кэш ответов для демо-проверок, рендер страниц PDF.

Запуск — POST /api/admin/warmup (кнопка «Прогрев перед демо» на панели главного механика или curl).
Повторный прогрев уже закэшированных проверок бесплатен: ответ берётся из БД.
"""
import time

from . import db, yandex
from .agent import SYSTEM_STATIC, run_turn
from .rag import get_index
from .tools import TOOL_SCHEMAS, Conversation

# кэш ответа отдельный для каждого режима опыта механика — греем оба
LEVELS = ("expert", "novice")

# Проверки из сценария демо-видео (docs/ВИДЕО.md)
DEMO_CHECKS = [
    ("M333YK47", "S-0005"),   # С1: отклонение F08, ЯМЗ-236М2 → карточка → заявка
    ("P456AT178", "S-0003"),  # С3: сбой записи
    ("M260EH47", "S-0079"),   # ловушка: «Подача бензина» у дизельного ЯМЗ-536
    ("Y815BM178", "S-0153"),  # отклонение растёт (F14, график B2)
    ("T792HO98", "S-0043"),   # атака в данных ML: внедрённая инструкция вырезана, плашка
]


def warm_model() -> dict:
    """Короткий вызов с тем же системным промптом и инструментами — у Qwen прогревается кэш префикса."""
    t0 = time.monotonic()
    llm_kwargs = {"reasoning_effort": "none"} if "qwen" in yandex.chat_model_uri() else {}
    r = yandex.client().chat.completions.create(
        model=yandex.chat_model_uri(), max_tokens=5, tools=TOOL_SCHEMAS,
        messages=[{"role": "system", "content": SYSTEM_STATIC}, {"role": "user", "content": "Ответь одним словом: готов"}],
        **llm_kwargs)
    return {"seconds": round(time.monotonic() - t0, 1), "tokens_in": r.usage.prompt_tokens,
            "cached": yandex.cached_tokens(r.usage)}


def warmup(render_page=None) -> dict:
    t0 = time.monotonic()
    out = {"index_fragments": len(get_index().chunks), "checks": []}
    try:
        out["model"] = warm_model()
    except Exception as e:  # демо не должно падать из-за прогрева
        out["model"] = {"error": str(e)[:200]}
    for (vid, sid), level in ((c, lv) for lv in LEVELS for c in DEMO_CHECKS):
        t1 = time.monotonic()
        conv = Conversation.create(vid, sid)
        try:
            r = run_turn(conv, "Получить результат диагностики", level=level)
            msg = r["message"]
            pages = [(c["manual_id"], c["pdf_page"]) for c in (msg.get("card") or {}).get("cites", [])]
            if render_page:
                for mid, page in pages:
                    render_page(mid, page)
            out["checks"].append({"vehicle_id": vid, "session_id": sid, "level": level, "cached": bool(msg.get("cached")),
                                  "decision": (msg.get("diagnosis") or {}).get("assessment", {}).get("decision"),
                                  "tokens_in": r["tokens_in"], "pages_rendered": len(pages),
                                  "seconds": round(time.monotonic() - t1, 1)})
        except Exception as e:
            out["checks"].append({"vehicle_id": vid, "session_id": sid, "error": str(e)[:200]})
        finally:  # служебный диалог прогрева в журнал ремонта и статистику не попадает (карточка остаётся в кэше)
            db.execute("DELETE FROM conversations WHERE conversation_id = ?", (conv.id,))
            db.execute("DELETE FROM diagnoses WHERE conversation_id = ?", (conv.id,))
    out["seconds"] = round(time.monotonic() - t0, 1)
    return out
