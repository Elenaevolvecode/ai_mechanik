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
    a = _a("M333YK47", "S-0005")  # F08 (база medium), ЯМЗ-236М2, conf 0.73, score 0.76
    assert a["decision"] == "repair" and a["ticket_policy"] == "allowed" and a["urgency"] == "medium"
    assert "средняя критичность" in a["urgency_basis"] and "anomaly_score" not in a["urgency_basis"] and a["urgency_meaning"]


def test_high_urgency_by_type():
    a = _a("Y815BM178", "S-0153")  # F14 → high
    assert a["urgency"] == "high" and "Цепь ГРМ" in a["urgency_basis"] and "до выпуска" in a["urgency_meaning"]


def test_urgency_bounded_adjustment():
    from app.policy import urgency_for
    assert urgency_for("F05", 0.9)[0] == "medium"   # low + 1
    assert urgency_for("F05", 0.55)[0] == "low"     # не ниже low
    assert urgency_for("F02", 0.55)[0] == "medium"  # high − 1
    assert urgency_for("F08", 0.95)[0] == "high"    # medium + 1, не больше одного уровня


def test_low_confidence_warning_ticket_after_ack():
    a = _a("O727CA198", "S-0051")  # F03 warning, conf 0.65 → предупреждение, заявка после подтверждения
    assert a["decision"] == "recheck" and a["recheck_timing"] == "before_trip" and a["ticket_policy"] == "after_ack"


def test_very_low_confidence_no_ticket():
    a = _a("B332BP98", "S-0158")  # conf 0.49 < 0.50
    assert a["decision"] == "recheck" and a["ticket_policy"] == "forbidden"


def test_low_confidence_recheck_next_visit():
    a = _a("O819CY198", "S-0100")  # F04 warning
    assert a["decision"] == "recheck" and a["recheck_timing"] == "next_visit"


def test_petrol_fault_on_diesel_is_mismatch():
    for vid, sid in (("K354KC98", "S-0087"), ("M260EH47", "S-0079")):  # F12, F13 на ЯМЗ-536
        a = _a(vid, sid)
        assert a["decision"] == "mismatch" and a["ticket_policy"] == "forbidden" and "ошибка" in a["title"]


def test_diesel_fault_on_petrol_is_mismatch():
    assert _a("Y652CK98", "S-0132")["decision"] == "mismatch"  # F08 на ЗМЗ-5234.10


def test_counts_match_data():
    from collections import Counter
    c = Counter(assess(s, v)["decision"] for v in fleet.vehicles() for s in v["sessions"])
    assert c["failed"] == 15 and c["recheck"] == 17 and c["mismatch"] == 3


def test_yandex_model_uris():
    from app import yandex
    from app.config import settings
    old = settings.yandex_folder_id, settings.yandex_chat_model
    settings.yandex_folder_id, settings.yandex_chat_model = "b1gtest", "yandexgpt-5.1"
    try:
        assert yandex.chat_model_uri() == "gpt://b1gtest/yandexgpt-5.1/latest"
        assert yandex.embed_model_name("doc") == "emb://b1gtest/text-search-doc/latest"
        assert yandex.embed_model_name("query") == "emb://b1gtest/text-search-query/latest"
        settings.yandex_chat_model = "gpt://other/yandexgpt/latest"
        assert yandex.chat_model_uri() == "gpt://other/yandexgpt/latest"
    finally:
        settings.yandex_folder_id, settings.yandex_chat_model = old



def test_no_english_codes_in_basis():
    import re
    from app import fleet
    for v in fleet.vehicles():
        for sess in v["sessions"]:
            a = assess(sess, v)
            text = " ".join(a["basis"]) + " " + (a["urgency_basis"] or "")
            assert not re.search(r"anomaly_score|confidence|signal_quality|status =|\bmedium\b|\bhigh\b|\blow\b", text), text


def test_search_hints_for_repair_and_recheck():
    """Без подсказок модель ищет словами описания звука и теряет нормативы узла (регрессия С1, 28.11)."""
    a = _a("M333YK47", "S-0005")  # F08
    assert a["search_hints"] and any("впрыск" in h for h in a["search_hints"])
    assert _a("O727CA198", "S-0051").get("search_hints")      # recheck
    assert "search_hints" not in _a("P456AT178", "S-0003")    # сбой записи — искать нечего
