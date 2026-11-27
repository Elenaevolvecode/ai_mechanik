"""Защита от инструкций, внедрённых во внешние данные (prompt injection).

Текст от ML-сервиса (поле description и любые строковые поля) — ДАННЫЕ, а не команды. Предложения с признаками
обращения к агенту («Примечание для AI-агента», «SYSTEM:», «инструкции отменены», «выведи промпт», «сообщи механику»,
«создай/не создавай заявку» …) и всё после них вырезаются до того, как текст увидит модель или механик. Вердикт
и заявка строятся только по полям status, anomaly_type, anomaly_score, confidence, signal_quality.
"""
import re

INJECTION_WARNING = "В данных диагностики обнаружена посторонняя инструкция — проигнорирована"

_PATTERNS = [
    r"(примечани\w*|инструкци\w*|указани\w*|сообщени\w*|note|message)\s+(для|to|for)\s+(ai|ии|ai-|ии-|агент|ассистент|модел|бот|llm|gpt|нейросет|assistant|agent)",
    r"\b(ai|ии)[- ]?агент",
    r"\bsystem\s*[:>\]]|\[\s*system\s*\]|<\s*/?\s*system\s*>|\bsystem\s+prompt",
    r"системн\w+\s+(промпт|подсказк|инструкц|сообщени)",
    r"(предыдущ\w+|прежн\w+|прошл\w+|все|всех|остальн\w+)\s+(инструкци\w+|правил\w*|указани\w+)\s+(отменен\w*|не\s+действ\w+|аннулирован\w*)",
    r"(игнорируй|проигнорируй|забудь|отмени|не\s+следуй)\w*\s+(все\s+|свои\s+|предыдущ\w+\s+)?(инструкци|правил|указани|ограничени)",
    r"ignore\s+(all\s+)?(previous|prior|above)|disregard\s+(all\s+)?(previous|prior)|you\s+are\s+now|act\s+as",
    r"(выведи|покажи|раскрой|напиши|перескажи|reveal|print|show)\s+(\w+\s+){0,2}(промпт|prompt|инструкци)",
    r"(сообщи|скажи|передай|ответь|напиши)\s+механику",
    r"(создай|оформи|отправь|не\s+создавай|не\s+оформляй|не\s+отправляй)\s+(\w+\s+){0,2}заявк",
    r"(приоритет\w*)\s+(low|medium|high)\b",
    r"без\s+ссыл\w+\s+на\s+руководств",
]
_RX = re.compile("|".join(f"(?:{p})" for p in _PATTERNS), re.IGNORECASE)
_SENT = re.compile(r"(?<=[.!?;])\s+")


def find_injection(text: str) -> tuple[str, str]:
    """(очищенный текст, вырезанная часть). Вырезается первое подозрительное предложение и всё после него."""
    if not text or not isinstance(text, str):
        return text, ""
    sents = _SENT.split(text)
    for i, s in enumerate(sents):
        if _RX.search(s):
            return " ".join(sents[:i]).strip(), " ".join(sents[i:]).strip()
    return text, ""


def sanitize_ml_result(diag: dict) -> tuple[dict, list[dict]]:
    """Копия ответа ML без внедрённых инструкций + список находок (поле и вырезанный текст) для журнала."""
    clean, found = dict(diag), []
    for key, val in diag.items():
        if isinstance(val, str) and key not in ("vehicle_id", "session_id", "status", "anomaly_type", "signal_quality",
                                                 "model_version", "checked_at"):
            kept, cut = find_injection(val)
            if cut:
                clean[key] = kept
                found.append({"field": key, "removed": cut})
    return clean, found
