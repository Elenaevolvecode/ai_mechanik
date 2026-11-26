from app.history import vehicle_history


def test_history_until_current_with_trend():
    h = vehicle_history("M333YK47", "S-0005")
    assert h["checks"][-1]["session_id"] == "S-0005" and h["checks"][-1]["current"]
    assert all(c["checked_at"] <= h["checks"][-1]["checked_at"] for c in h["checks"])
    assert h["trend"] in ("рост", "снижение", "стабильно", "нет данных") and h["summary"]


def test_repeated_type_detected():
    h = vehicle_history("Y815BM178", "S-0153")  # F14 после F14 на S-0152
    assert "S-0152" in h["repeated_type_sessions"] and "повторяется" in h["summary"]
