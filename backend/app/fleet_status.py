"""B3: сводка по парку для главного механика — норма / требует внимания / карантин, приоритетный список."""
from . import db, fleet
from .history import vehicle_history
from .policy import assess

ORDER = {"quarantine": 0, "attention": 1, "ok": 2}
TITLES = {"quarantine": "Карантин", "attention": "Требует внимания", "ok": "Норма"}


def vehicle_status(v: dict) -> dict:
    last = v["sessions"][-1]
    h = vehicle_history(v["vehicle_id"], last["session_id"])
    c = h["checks"][-1]
    a_type, score, decision = c["anomaly_type"], c["anomaly_score"], c["decision"]
    title = f"{a_type} {c['anomaly_title']}" if a_type else ""
    a = assess(last, v)
    if decision == "repair":
        status = "quarantine" if a["urgency"] == "high" else "attention"
        lvl = {"low": "низкий", "medium": "средний", "high": "высокий"}[a["urgency"]]
        reason = f"{c['anomaly_title']}: отклонение {score * 100:.0f} % — приоритет {lvl}, {a['urgency_meaning']}"
    elif decision == "recheck":
        status = "attention"
        reason = (f"Низкая уверенность: {c['anomaly_title']} — рекомендуем повторную диагностику "
                  + ("до выпуска в рейс" if a["recheck_timing"] == "before_trip" else "на следующем заезде"))
    elif decision == "mismatch":
        status, reason = "attention", f"«{c['anomaly_title']}» не подходит к двигателю — вероятная ошибка данных, повторить диагностику"
    elif decision == "failed":
        status, reason = "attention", "Сбой записи — повторить запись"
    else:
        status, reason = "ok", "Значимых отклонений нет"
    if h["trend"] == "рост" and status != "ok":
        reason += "; отклонение растёт"
    if h["repeated_type_sessions"] and status != "ok":
        reason += "; неисправность повторяется"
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
