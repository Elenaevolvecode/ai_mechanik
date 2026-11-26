"""Правила по исходам проверки (F3) и приоритет заявки. Пороги — в .env, основание показывается механику."""
from .config import settings
from .fleet import fault_types

# Типы неисправностей, которые бывают только у двигателей с определённым топливом.
FUEL_SPECIFIC = {
    "F08": "дизель",   # дизельная топливоподача
    "F12": "бензин",   # зажигание
    "F13": "бензин",   # подача бензина
}

# Подсказки для формулировки поисковых запросов в терминах руководств. LLM сама решает, как искать.
SEARCH_HINTS = {
    "F01": ["зазоры в клапанном механизме регулировка", "клапан коромысло толкатель износ"],
    "F02": ["давление масла в системе смазки номинальное", "масляный насос редукционный клапан", "аварийное давление масла"],
    "F03": ["температура охлаждающей жидкости перегрев", "прокладка головки цилиндров охлаждающая жидкость в масле",
            "термостат водяной насос"],
    "F04": ["натяжение ремня привода прогиб", "ремень привода генератора водяного насоса замена"],
    "F05": ["генератор проверка напряжение", "ремень привода генератора"],
    "F06": ["сцепление регулировка свободный ход", "диск сцепления износ"],
    "F07": ["коробка передач", "картер сцепления коробка передач установка"],
    "F08": ["топливный насос высокого давления", "форсунки давление начала впрыскивания", "угол опережения впрыскивания топлива"],
    "F09": ["турбокомпрессор проверка", "давление наддува", "люфт ротора турбокомпрессора"],
    "F10": ["компрессор пневмосистемы", "насос гидроусилителя руля"],
    "F11": ["рециркуляция отработавших газов клапан", "система EGR"],
    "F12": ["система зажигания свечи зажигания", "катушка зажигания датчик"],
    "F13": ["система питания топливный насос бензин", "форсунки топливная рампа давление топлива", "карбюратор"],
    "F14": ["цепь привода распределительного вала", "гидронатяжитель цепи", "башмак успокоитель цепи"],
}

# Ключевые слова узла по типу неисправности: страница — доказательство для заявки, только если она прямо про этот узел
UNIT_KEYWORDS = {
    "F01": r"клапан|коромысл|толкател|газораспредел|распределительн\w* вал",
    "F02": r"давлени\w* масла|масля\w* насос|систем\w* смазки|смазочн",
    "F03": r"охлажда|термостат|водян\w* насос|перегрев|прокладк\w* головк",
    "F04": r"ремн|ремен|натяжени\w* ремн|шкив",
    "F05": r"генератор",
    "F06": r"сцеплени",
    "F07": r"коробк\w* передач|кпп|картер\w* сцеплени",
    "F08": r"форсунк|тнвд|топливн\w* насос\w* высокого|впрыск|топливоподач|топливн\w* аппаратур",
    "F09": r"турбокомпрессор|наддув|турбин",
    "F10": r"компрессор|гидроусилител|насос\w* гур|\bгур\b",
    "F11": r"рециркуляц|\begr\b|клапан\w* рециркуляц",
    "F12": r"зажигани|свеч",
    "F13": r"бензин|топливн\w* насос|форсунк|карбюратор|топливн\w* рамп",
    "F14": r"цеп[ьи]|натяжител|успокоител|звездочк|башмак",
}

DECISION_TITLES = {
    "normal": "Норма",
    "repair": "Отклонение: нужна проверка по руководству",
    "recheck": "Отклонение с низкой уверенностью: рекомендуем повторную диагностику",
    "mismatch": "Вероятная ошибка диагностики или данных: тип не подходит к двигателю",
    "failed": "Сбой записи: повторить запись",
}

# Смысл приоритета заявки (разъяснение заказчика)
URGENCY_MEANING = {
    "high": "дефектовка до выпуска в рейс",
    "medium": "дефектовка на ближайшем ТО, машина работает под наблюдением",
    "low": "машина работает, узел проверяется на следующей проверке",
}
_LEVELS = ["low", "medium", "high"]


def assess(diag: dict, vehicle: dict) -> dict:
    """Решение по результату /diagnose: decision, режим заявки (ticket_policy), приоритет и основание."""
    status = diag.get("status")
    a_type = diag.get("anomaly_type")
    conf = diag.get("confidence")
    score = diag.get("anomaly_score")
    quality = diag.get("signal_quality")
    warn_thr, block_thr = settings.low_confidence_threshold, settings.no_ticket_confidence_threshold
    basis: list[str] = []
    res = {"decision": None, "ticket_policy": "forbidden", "ticket_allowed": False, "urgency": None,
           "urgency_basis": None, "urgency_meaning": None, "recheck_timing": None, "basis": basis,
           "thresholds": {"warning": warn_thr, "no_ticket": block_thr}}

    if status == "check_failed" or quality == "bad":
        basis.append("Запись звука непригодна: выводов о двигателе нет, заявки нет — нужно повторить запись.")
        res["decision"] = "failed"
        res["instruction"] = ("ВЫВОДОВ О ДВИГАТЕЛЕ НЕ ДЕЛАТЬ. Сообщить, что запись не удалась, попросить повторить запись звука "
                              "на посту. Заявку не создавать, в руководстве не искать.")
    elif status == "normal":
        basis.append("Модель не нашла значимых отклонений.")
        res["decision"] = "normal"
        res["instruction"] = "Сообщить, что значимых отклонений нет, машину можно эксплуатировать дальше. Заявка не нужна."
    else:
        need_fuel = FUEL_SPECIFIC.get(a_type)
        if need_fuel and vehicle.get("fuel") != need_fuel:
            basis.append(f"Неисправность «{fault_types().get(a_type, '')}» бывает только у двигателей на топливе «{need_fuel}», а "
                         f"{vehicle['engine_model']} работает на топливе «{vehicle.get('fuel')}»: такой системы на двигателе нет.")
            basis.append("Вероятна ошибка диагностики или данных — нужна повторная диагностика, заявка не оформляется.")
            res["decision"] = "mismatch"
            res["instruction"] = (f"Явно сказать: тип «{fault_types().get(a_type, '')}» не подходит к двигателю {vehicle['engine_model']} "
                                  f"({vehicle.get('fuel')}) — это вероятная ошибка диагностики или данных. Рекомендовать повторную "
                                  "диагностику. Нормативы не приводить, заявку не создавать.")
        else:
            urgency, ubasis = urgency_for(a_type, score)
            res.update(urgency=urgency, urgency_basis=ubasis, urgency_meaning=URGENCY_MEANING[urgency])
            low = quality == "warning" or (conf is not None and conf < warn_thr)
            if low:
                if quality == "warning":
                    basis.append("Запись звука с помехами — уверенность модели снижена.")
                if conf is not None and conf < warn_thr:
                    basis.append(f"Уверенность модели {conf * 100:.0f} % — ниже порога {warn_thr * 100:.0f} %.")
                before = a_type in settings.recheck_before_trip_types
                res["recheck_timing"] = "before_trip" if before else "next_visit"
                basis.append("Рекомендуем повторную диагностику " + ("до выпуска в рейс." if before else "на следующем заезде."))
                if conf is not None and conf < block_thr:
                    basis.append(f"Уверенность ниже {block_thr * 100:.0f} %: заявку не создаём, только повторная диагностика.")
                    res["ticket_policy"] = "forbidden"
                else:
                    basis.append("Заявку можно создать, только если механик сознательно подтвердит её после этого предупреждения.")
                    res["ticket_policy"] = "after_ack"
                res["decision"] = "recheck"
                res["instruction"] = ("Предупредить: уверенность модели низкая (основание — basis). Рекомендовать повторную "
                                      "диагностику (сроки — recheck_timing, это рекомендация, не запрет). Заявку самому не "
                                      "предлагать. Одной фразой — динамика из history.summary.")
            else:
                basis.append(f"Уверенное отклонение: уверенность модели {conf * 100:.0f} % (порог {warn_thr * 100:.0f} %), запись без помех.")
                res.update(decision="repair", ticket_policy="allowed", ticket_allowed=True)
                res["instruction"] = ("Сразу вызови search_manual с двумя запросами из search_hints (queries — это узел этой "
                                      "неисправности). По найденному: что "
                                      "случилось → чем грозит (гипотезы помечать «Гипотеза:», динамика из history.summary) → "
                                      "шаги проверки с дословными нормативами и ссылками → возможный ремонт → ограничения. "
                                      "Предложить создать заявку.")
    if res["decision"] in ("repair", "recheck") and a_type in SEARCH_HINTS:
        res["search_hints"] = SEARCH_HINTS[a_type]   # формулировки узла в терминах руководства — для search_manual
    res["title"] = DECISION_TITLES[res["decision"]]
    return res


_LEVEL_RU = {"low": "низкий", "medium": "средний", "high": "высокий"}
_CRIT_RU = {"low": "низкая", "medium": "средняя", "high": "высокая"}


def urgency_for(a_type: str | None, score: float | None) -> tuple[str, str]:
    """Приоритет = базовая критичность типа + поправка по силе отклонения не больше чем на один уровень.
    Основание — понятным механику русским языком (без кодов и английских названий полей)."""
    s = score or 0
    base = settings.fault_criticality.get(a_type or "", "medium")
    lvl = _LEVELS.index(base)
    title = fault_types().get(a_type or "", "неисправность")
    parts = [f"«{title}» — {_CRIT_RU[base]} критичность"]
    pct = f"{s * 100:.0f} %"
    if s >= settings.high_urgency_score and lvl < 2:
        lvl += 1
        parts.append(f"отклонение {pct} — сильное, приоритет повышен на уровень")
    elif s < settings.low_urgency_score and lvl > 0:
        lvl -= 1
        parts.append(f"отклонение {pct} — слабое, приоритет понижен на уровень")
    else:
        parts.append(f"отклонение {pct} — без поправки")
    level = _LEVELS[lvl]
    return level, "; ".join(parts) + f" → {_LEVEL_RU[level]} приоритет"
