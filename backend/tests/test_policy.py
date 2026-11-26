from app import fleet
from app.policy import assess


def _a(vid, sid):
    return assess(fleet.get_session(vid, sid), fleet.get_vehicle(vid))


def test_failed():
    a = _a("P456AT178", "S-0003")
    assert a["decision"] == "failed" and not a["ticket_allowed"]


def test_normal():
    assert _a("P456AT178", "S-0001")["decision"] == "normal"


def test_confident_anomaly_medium():
    a = _a("M333YK47", "S-0005")  # F08, ЯМЗ-236М2, conf 0.73
    assert a["decision"] == "repair" and a["ticket_allowed"] and a["urgency"] == "medium"


def test_high_urgency_by_type():
    a = _a("Y815BM178", "S-0153")  # F14 → high
    assert a["urgency"] == "high" and "F14" in a["urgency_basis"]


def test_low_confidence_recheck_before_trip():
    a = _a("O727CA198", "S-0051")  # F03 warning → до рейса
    assert a["decision"] == "recheck" and a["recheck_before_trip"] is True and not a["ticket_allowed"]


def test_low_confidence_recheck_next_visit():
    a = _a("O819CY198", "S-0100")  # F04 warning
    assert a["decision"] == "recheck" and a["recheck_before_trip"] is False


def test_petrol_fault_on_diesel_is_not_applicable():
    assert _a("K354KC98", "S-0087")["decision"] == "not_applicable"  # F12 на ЯМЗ-536
    assert _a("M260EH47", "S-0079")["decision"] == "not_applicable"  # F13 на ЯМЗ-536


def test_diesel_fault_on_petrol_is_not_applicable():
    assert _a("Y652CK98", "S-0132")["decision"] == "not_applicable"  # F08 на ЗМЗ-5234.10


def test_counts_match_data():
    from collections import Counter
    c = Counter(assess(s, v)["decision"] for v in fleet.vehicles() for s in v["sessions"])
    assert c["failed"] == 15 and c["recheck"] == 17
