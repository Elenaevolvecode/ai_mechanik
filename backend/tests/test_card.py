from app.card import build_card, split_sections

REPLY = """**Что случилось**
Жёсткая работа двигателя.

**Чем грозит:** средний приоритет.

**Что сделать**
1. Проверить форсунки: «отрегулировать на давление 22,6+0,8 МПа» [236-3902150-Б РЭ, стр. 37](page:yamz236_re/37).
2. Проверить угол [236.01.01 РК, стр. 13](page:yamz236_rk/13).

**Возможный ремонт**
- Регулировка [236-3902150-Б РЭ, стр. 37](page:yamz236_re/37).

**Запчасти**
- Форсунки.

**Ограничения**
Вывод по звуку.
"""


def test_sections_and_cites():
    s, intro = split_sections(REPLY)
    assert set(s) == {"what", "risk", "todo", "repair", "parts", "limits"}
    assert s["risk"] == "средний приоритет." and "22,6" in s["todo"]
    card = build_card(REPLY, {"status": "anomaly"}, {"decision": "repair"})
    assert [(c["manual_id"], c["pdf_page"]) for c in card["cites"]] == [("yamz236_re", 37), ("yamz236_rk", 13)]


def test_plain_answer_goes_to_intro():
    card = build_card("Запись не удалась, повторите запись.", {"status": "check_failed"}, {"decision": "failed"})
    assert card["sections"] == {} and card["intro"].startswith("Запись")
