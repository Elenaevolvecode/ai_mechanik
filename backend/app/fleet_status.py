"""B3: сводка по парку для главного механика — норма / требует внимания / карантин, приоритетный список."""
from . import db, fleet
from .config import settings
from .history import vehicle_history

ORDER = {"quarantine": 0, "attention": 1, "ok": 2}
TITLES = {"quarantine": "Карантин", "attention": "Требует внимания", "ok": "Норма"}


def vehicle_status(v: dict) -> dict:
    last = v["sessions"][-1]
    h = vehicle_history(v["vehicle_id"], last["session_id"])
    c = h["checks"][-1]
    a_type, score, decision = c["anomaly_type"], c["anomaly_score"], c["decision"]
    title = f"{a_type} {c['anomaly_title']}" if a_type else ""
    if decision == "repair":
        high = a_type in settings.high_urgency_types or (score or 0) >= settings.high_urgency_score
        status = "quarantine" if high else "attention"
        reason = f"Отклонение {title}, балл {score:.2f}" + (" — высокий приоритет" if high else "")
    elif decision == "recheck":
        before = a_type in settings.recheck_before_trip_types
        status = "quarantine" if before else "attention"
        reason = f"Низкая уверенность: {title} — " + ("повторная диагностика ДО рейса" if before else "перепроверить на следующем заезде")
    elif decision == "not_applicable":
        status, reason = "attention", f"{title}: тип не подходит к двигателю — нужна дефектовка"
    elif decision == "failed":
        status, reason = "attention", "Сбой записи — повторить запись"
    else:
        status, reason = "ok", "Значимых отклонений нет"
    if h["trend"] == "рост" and status != "ok":
        reason += "; отклонение растёт"
    if h["repeated_type_sessions"] and status != "ok":
        reason += "; тип повторяется"
    return {**fleet.vehicle_card(v), "status": status, "status_title": TITLES[status], "reason": reason,
            "last_session_id": last["session_id"], "last_checked_at": last["checked_at"], "decision": decision,
            "anomaly_type": a_type, "anomaly_score": score, "trend": h["trend"],
            "scores": [x["anomaly_score"] for x in h["checks"]], "tickets": len(h["tickets"])}


def fleet_summary() -> dict:
    items = [vehicle_status(v) for v in fleet.vehicles()]
    items.sort(key=lambda x: (ORDER[x["status"]], -(x["anomaly_score"] or 0) if x["decision"] != "failed" else 0,
                              x["vehicle_id"]))
    counts = {k: sum(1 for x in items if x["status"] == k) for k in ORDER}
    tickets = db.query("SELECT count(*) AS n FROM tickets")[0]["n"]
    return {"counts": counts, "titles": TITLES, "vehicles": items, "tickets_total": tickets}
