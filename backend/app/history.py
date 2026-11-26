"""B1/B2: история проверок машины, динамика anomaly_score и прошлые заявки (общее для агента и интерфейса)."""
from . import db, fleet
from .policy import assess

TREND_DELTA = 0.1  # изменение anomaly_score, которое считаем ростом/снижением

FIELDS = ("session_id", "checked_at", "status", "anomaly_type", "anomaly_title", "anomaly_score", "confidence",
          "signal_quality")


def _trend(scores: list[float]) -> tuple[str, str]:
    if len(scores) < 2:
        return "нет данных", "Для оценки динамики нужно хотя бы две успешные проверки."
    d = scores[-1] - scores[-2]
    if d >= TREND_DELTA:
        return "рост", f"Отклонение выросло с {scores[-2] * 100:.0f} % до {scores[-1] * 100:.0f} % по сравнению с прошлой проверкой."
    if d <= -TREND_DELTA:
        return "снижение", f"Отклонение снизилось с {scores[-2] * 100:.0f} % до {scores[-1] * 100:.0f} %."
    return "стабильно", f"Отклонение почти не изменилось: {scores[-2] * 100:.0f} % → {scores[-1] * 100:.0f} %."


def vehicle_history(vehicle_id: str, session_id: str | None = None) -> dict:
    v = fleet.get_vehicle(vehicle_id)
    if not v:
        raise KeyError(vehicle_id)
    sessions = list(v["sessions"])
    current = next((s for s in sessions if s["session_id"] == session_id), None)
    if current:  # история — проверки до выбранной включительно (будущих проверок механик ещё не делал)
        sessions = [s for s in sessions if s["checked_at"] <= current["checked_at"]]
    checks = []
    for s in sessions:
        a = assess(s, v)
        checks.append({**{k: s.get(k) for k in FIELDS}, "decision": a["decision"], "decision_title": a["title"],
                       "current": s["session_id"] == session_id})
    scores = [c["anomaly_score"] for c in checks if c["status"] != "check_failed" and c["anomaly_score"] is not None]
    trend, trend_text = _trend(scores)
    cur = checks[-1] if checks else None
    same_type = []
    if cur and cur["anomaly_type"]:
        same_type = [c["session_id"] for c in checks[:-1] if c["anomaly_type"] == cur["anomaly_type"]]
    tickets = db.query("SELECT ticket_id, created_at, session_id, anomaly_type, urgency FROM tickets "
                       "WHERE vehicle_id = ? ORDER BY created_at", (vehicle_id,))
    notes = [trend_text]
    if same_type:
        notes.append(f"Та же неисправность («{cur['anomaly_title']}») уже была на проверках {', '.join(same_type)} — отклонение повторяется.")
    failed = sum(1 for c in checks if c["status"] == "check_failed")
    if failed:
        notes.append(f"Сбоев записи в истории: {failed}.")
    if tickets:
        notes.append("Ранее созданные заявки: " + ", ".join(f"{t['ticket_id']} (проверка {t['session_id']})"
                                                          for t in tickets) + ".")
    return {"vehicle": fleet.vehicle_card(v), "checks": checks, "trend": trend, "summary": " ".join(notes),
            "repeated_type_sessions": same_type, "tickets": tickets}
