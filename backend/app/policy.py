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

DECISION_TITLES = {
    "normal": "Норма",
    "repair": "Отклонение: нужна проверка и ремонт",
    "recheck": "Отклонение с низкой уверенностью: нужна повторная диагностика",
    "not_applicable": "Тип отклонения не подходит к этому двигателю: нужна дефектовка",
    "failed": "Сбой записи: повторить запись",
}


def assess(diag: dict, vehicle: dict) -> dict:
    """Решение по результату /diagnose. Возвращает decision, правила и основание."""
    status = diag.get("status")
    a_type = diag.get("anomaly_type")
    conf = diag.get("confidence")
    score = diag.get("anomaly_score")
    quality = diag.get("signal_quality")
    thr = settings.low_confidence_threshold
    basis: list[str] = []
    res = {"decision": None, "ticket_allowed": False, "urgency": None, "urgency_basis": None,
           "recheck_before_trip": None, "basis": basis}

    if status == "check_failed" or quality == "bad":
        basis.append("Запись непригодна (status = check_failed или signal_quality = bad): выводов о двигателе не делаем.")
        res["decision"] = "failed"
        res["instruction"] = ("ВЫВОДОВ О ДВИГАТЕЛЕ НЕ ДЕЛАТЬ. Сообщить, что запись не удалась, и попросить повторить запись "
                              "звука на посту. Заявку не создавать, в руководстве не искать.")
    elif status == "normal":
        basis.append("Модель не нашла значимых отклонений.")
        res["decision"] = "normal"
        res["instruction"] = "Сообщить, что значимых отклонений нет, машину можно эксплуатировать дальше. Заявка не нужна."
    else:
        need_fuel = FUEL_SPECIFIC.get(a_type)
        low = quality == "warning" or (conf is not None and conf < thr)
        if need_fuel and vehicle.get("fuel") != need_fuel:
            basis.append(f"Тип {a_type} «{fault_types().get(a_type, '')}» бывает только у двигателей на топливе «{need_fuel}», "
                         f"а {vehicle['engine_model']} работает на топливе «{vehicle.get('fuel')}». Такой системы на двигателе нет.")
            res["decision"] = "not_applicable"
            res["instruction"] = (f"Честно сказать, что у двигателя {vehicle['engine_model']} нет такой системы и в руководстве на него "
                                  "этой процедуры нет. Нормативы не приводить. Рекомендовать дефектовку (осмотр специалистом) и, "
                                  "при необходимости, повторную запись. Заявку на ремонт не создавать.")
        elif low:
            if quality == "warning":
                basis.append("Запись с помехами (signal_quality = warning): уверенность модели снижена.")
            if conf is not None and conf < thr:
                basis.append(f"Уверенность модели {conf:.2f} ниже порога {thr:.2f}.")
            before_trip = a_type in settings.recheck_before_trip_types
            basis.append("Ремонт по неуверенному результату дороже повторной диагностики, поэтому сначала передиагностика.")
            if before_trip:
                basis.append(f"{a_type} входит в список опасных типов ({', '.join(settings.recheck_before_trip_types)}): "
                             "передиагностика до выпуска в рейс.")
            else:
                basis.append("Тип не входит в список опасных: можно выпустить в рейс и перепроверить на следующем заезде.")
            res.update(decision="recheck", recheck_before_trip=before_trip)
            res["instruction"] = ("Объяснить, что модель не уверена, ремонт не проводить и заявку не создавать. Рекомендовать "
                                  "повторную диагностику " + ("ДО выпуска в рейс." if before_trip else
                                                             "на следующем заезде, в рейс выпустить можно.")
                                  + " Одной фразой скажи о динамике из history.summary. Можно кратко сказать, что проверить "
                                  "при повторном заезде, со ссылкой на руководство.")
        else:
            urgency, ubasis = urgency_for(a_type, score)
            basis.append(f"Уверенное отклонение: confidence {conf:.2f} ≥ {thr:.2f}, запись без помех.")
            res.update(decision="repair", ticket_allowed=True, urgency=urgency, urgency_basis=ubasis)
            res["instruction"] = ("Найти в руководстве на этот двигатель (search_manual) проверки и нормативы. Ответ: что случилось "
                                  "простыми словами → чем грозит и насколько срочно → пошаговые проверки с нормативами → "
                                  "возможный ремонт → источник (ссылки cite) → ограничения. В «Чем грозит» одной фразой скажи о динамике "
                                  "из history.summary (растёт ли отклонение, повторяется ли тип). Предложить создать заявку.")
    if res["decision"] in ("repair", "recheck") and a_type in SEARCH_HINTS:
        res["search_hints"] = SEARCH_HINTS[a_type]
    res["title"] = DECISION_TITLES[res["decision"]]
    return res


def urgency_for(a_type: str | None, score: float | None) -> tuple[str, str]:
    s = score or 0
    if a_type in settings.high_urgency_types:
        return "high", f"{a_type} входит в список критичных типов ({', '.join(settings.high_urgency_types)})"
    if s >= settings.high_urgency_score:
        return "high", f"anomaly_score {s:.2f} ≥ {settings.high_urgency_score:.2f}"
    if s < settings.low_urgency_score:
        return "low", f"anomaly_score {s:.2f} < {settings.low_urgency_score:.2f}"
    return "medium", f"уверенное отклонение, anomaly_score {s:.2f}"
