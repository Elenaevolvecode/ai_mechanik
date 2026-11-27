from app.history import vehicle_history


def test_history_until_current_with_trend():
    h = vehicle_history("A101AA01", "S-1002")
    assert h["checks"][-1]["session_id"] == "S-1002" and h["checks"][-1]["current"]
    assert all(c["checked_at"] <= h["checks"][-1]["checked_at"] for c in h["checks"])
    assert h["trend"] in ("рост", "снижение", "стабильно", "нет данных") and h["summary"]


def test_repeated_type_detected():
    h = vehicle_history("A105AA01", "S-1042")  # F14 после F14 на S-1041
    assert "S-1041" in h["repeated_type_sessions"] and "повторяется" in h["summary"]
