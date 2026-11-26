import pytest

from app import tools
from app.rag import get_index
from app.tools import Conversation

pytestmark = pytest.mark.usefixtures("need_index")


def _conv(vid, sid, diagnose=True):
    c = Conversation.create(vid, sid)
    if diagnose:
        tools.get_diagnosis(c)
    return c


def test_search_filters_by_engine():
    for r in get_index().search("момент затяжки болтов крышек коренных подшипников", "ЯМЗ-536", k=10):
        assert r["manual"] in ("536.3902150 РЭ", "536.01.02 РК")


def test_failed_diagnosis_flag():
    c = Conversation.create("P456AT178", "S-0003")
    out = tools.get_diagnosis(c)
    assert out["do_not_conclude"] is True and out["assessment"]["decision"] == "failed"


def test_ticket_requires_diagnosis():
    c = _conv("M333YK47", "S-0005", diagnose=False)
    res = tools.create_ticket(c, "x", ["y"], [], [{"manual": "236.01.01 РК", "pdf_page": 41}])
    assert res["errors"]


def test_ticket_refused_for_failed_and_normal_and_recheck():
    for vid, sid in (("P456AT178", "S-0003"), ("P456AT178", "S-0001"), ("O727CA198", "S-0051")):
        c = _conv(vid, sid)
        res = tools.create_ticket(c, "x", ["y"], [], [{"manual": "236.01.01 РК", "pdf_page": 41}])
        assert "draft_id" not in res and res["errors"]


def test_ticket_refused_not_applicable():
    c = _conv("K354KC98", "S-0087")
    tools.search_manual(c, "система зажигания")
    p = c.seen_pages[0]
    res = tools.create_ticket(c, "x", ["y"], [], [{"manual": p[0], "pdf_page": p[1]}])
    assert "draft_id" not in res


def test_ticket_rejects_unseen_page_and_foreign_manual():
    c = _conv("M333YK47", "S-0005")
    tools.search_manual(c, "форсунка давление начала впрыскивания")
    seen = c.seen_pages[0]
    res = tools.create_ticket(c, "диагноз", ["проверить форсунки"], [],
                              [{"manual": seen[0], "pdf_page": seen[1]}, {"manual": "536.01.02 РК", "pdf_page": 10}])
    assert "draft_id" not in res and any("Невалидные ссылки" in e for e in res["errors"])
    res = tools.create_ticket(c, "диагноз", ["проверить форсунки"], [], [{"manual": seen[0], "pdf_page": 9999}])
    assert "draft_id" not in res


def test_ticket_requires_operations():
    c = _conv("M333YK47", "S-0005")
    tools.search_manual(c, "форсунка")
    s = c.seen_pages[0]
    res = tools.create_ticket(c, "диагноз", [], [], [{"manual": s[0], "pdf_page": s[1]}])
    assert "draft_id" not in res


def test_draft_then_submit_to_toir():
    c = _conv("M333YK47", "S-0005")
    tools.search_manual(c, "форсунка давление начала впрыскивания")
    s = c.seen_pages[0]
    res = tools.create_ticket(c, "Неисправность топливной аппаратуры", ["Проверить форсунки на стенде"], [],
                              [{"manual": s[0], "pdf_page": s[1]}])
    assert res["draft_id"] and res["draft"]["urgency"] == "medium" and res["draft"]["anomaly_type"] == "F08"
    c.save()  # в приложении состояние сохраняет агент в конце хода
    out = tools.submit_draft(res["draft_id"])
    assert out["ticket_id"].startswith("TKT-")
    again = tools.submit_draft(res["draft_id"])  # повторное нажатие не создаёт вторую заявку
    assert again["ticket_id"] == out["ticket_id"] and again["already_sent"]
    hist = tools.get_vehicle_history(Conversation.load(c.id))
    assert any(t["ticket_id"] == out["ticket_id"] for t in hist["tickets"])


def test_quote_check_detects_paraphrase():
    from app.agent import check_quotes
    c = _conv("M333YK47", "S-0005")
    tools.search_manual(c, "давление масла на прогретом двигателе")
    page = next(ch for ch in get_index().chunks
                if [ch["manual"], ch["pdf_page"]] in c.seen_pages and "давление масла" in ch["text"].lower())
    real = " ".join(page["text"].split()[5:15])
    assert check_quotes(c, f"«{real}»") == []
    assert check_quotes(c, "«эксплуатация с низким давлением масла категорически запрещается»")


def test_unseen_and_foreign_cites_are_removed():
    from app.agent import drop_unseen_cites
    c = _conv("M333YK47", "S-0005")
    tools.search_manual(c, "форсунки давление начала впрыскивания")
    m, p = c.seen_pages[0]
    mid = next(x.id for x in __import__("app.manuals", fromlist=["MANUALS"]).MANUALS if x.designation == m)
    ok = f"[{m}, стр. {p}](page:{mid}/{p})"
    text = f"Норма {ok}. Ещё [{m}, стр. 999](page:{mid}/999) и [536.01.02 РК, стр. 10](page:yamz536_rk/10)."
    out, removed = drop_unseen_cites(c, text)
    assert ok in out and "999" not in out and "yamz536" not in out and len(removed) == 2


def test_needs_translation():
    from app.tools import needs_translation
    assert not needs_translation("момент затяжки болтов крышек коренных подшипников")
    assert needs_translation("Bu mashinani o'z yurishida bazaga haydash mumkinmi?")
    assert needs_translation("Мошинро бо худаш ронда мешавад? ҷавоб диҳед")
    assert needs_translation("How to check injector pressure?")
