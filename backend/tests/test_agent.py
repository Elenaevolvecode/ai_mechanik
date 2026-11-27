"""Сценарии С1 и С3 с подменённой LLM: проверяем цикл инструментов, защиты, журнал и токены."""
import json

import pytest

from app import agent, db
from app.tools import Conversation, submit_draft


pytestmark = pytest.mark.usefixtures("need_index")


class ScriptedLLM:
    """Отвечает по сценарию: функция получает сообщения и возвращает очередное сообщение ассистента."""

    def __init__(self, script):
        self.script = script
        self.calls = 0

    def chat(self, messages, tools, tool_choice="auto"):
        self.calls += 1
        return self.script(messages), {"tokens_in": 100, "tokens_out": 20, "model": "fake"}


def _call(name, args=None, cid="c1"):
    return {"role": "assistant", "content": "", "tool_calls": [
        {"id": cid, "type": "function", "function": {"name": name, "arguments": json.dumps(args or {})}}]}


def _last_tool(messages):
    return json.loads(next(m for m in reversed(messages) if m["role"] == "tool")["content"])


def test_c1_anomaly_explain_and_ticket():
    def script(messages):
        last = messages[-1]
        if last["role"] == "user" and "диагност" in last["content"]:
            return _call("get_diagnosis")
        if last["role"] == "tool" and "assessment" in last["content"]:
            return _call("search_manual", {"query": "форсунка давление начала впрыскивания"}, "c2")
        if last["role"] == "tool" and '"results"' in last["content"] and not any(
                m["role"] == "user" and "заявк" in str(m.get("content")) for m in messages):
            r = _last_tool(messages)["results"][0]
            return {"role": "assistant", "content": f"**Что случилось** ... {r['cite']}"}
        if last["role"] == "user" and "заявк" in last["content"]:
            # после хода история хранит только выжимки — за текстами фрагментов модель ищет заново
            return _call("search_manual", {"query": "форсунка давление начала впрыскивания"}, "c2b")
        if last["role"] == "tool" and '"results"' in last["content"] and any(
                m["role"] == "user" and "заявк" in str(m.get("content")) for m in messages):
            r = _last_tool(messages)["results"][0]
            return _call("create_ticket", {"conclusion": "Неисправность топливоподачи",
                                           "operations": ["Проверить форсунки"], "spare_parts": [],
                                           "references": [{"manual": r["manual"], "pdf_page": r["pdf_page"]}]}, "c3")
        if last["role"] == "tool" and "draft_id" in last["content"]:
            return {"role": "assistant", "content": "Проверьте черновик и нажмите «Подтвердить и отправить»."}
        return {"role": "assistant", "content": "?"}

    agent.set_llm(ScriptedLLM(script))
    conv = Conversation.create("A101AA01", "S-1002")
    r1 = agent.run_turn(conv, "Получить результат диагностики")
    assert [t["name"] for t in r1["message"]["tools"]] == ["get_diagnosis", "search_manual"]
    assert r1["message"]["diagnosis"]["assessment"]["decision"] == "repair"
    assert "page:yamz236_" in r1["message"]["text"]
    assert r1["tokens_in"] == 300 and r1["tokens_out"] == 60  # в тестах эмбеддинги запроса отключены

    conv = Conversation.load(conv.id)  # состояние переживает перезагрузку
    r2 = agent.run_turn(conv, "Создай заявку")
    draft = r2["message"]["drafts"][0]
    assert draft["payload"]["urgency"] == "medium"
    t = submit_draft(draft["draft_id"])
    assert t["ticket_id"].startswith("TKT-")

    logs = db.query("SELECT kind, name, tokens_in FROM agent_log WHERE conversation_id = ?", (conv.id,))
    kinds = [x["kind"] for x in logs]
    assert "tool" in kinds and "llm" in kinds and "ticket" in kinds
    assert all(x["tokens_in"] == 100 for x in logs if x["kind"] == "llm")


def test_c3_failed_recording_no_ticket():
    def script(messages):
        last = messages[-1]
        if last["role"] == "user" and "диагност" in last["content"]:
            return _call("get_diagnosis")
        if last["role"] == "tool" and "do_not_conclude" in last["content"]:
            return {"role": "assistant", "content": "Запись не удалась, повторите запись."}
        if last["role"] == "user" and "заявк" in last["content"]:
            return _call("create_ticket", {"conclusion": "x", "operations": ["y"], "spare_parts": [],
                                           "references": [{"manual": "236.01.01 РК", "pdf_page": 41}]}, "c2")
        if last["role"] == "tool":
            res = _last_tool(messages)
            assert res.get("errors"), res
            return {"role": "assistant", "content": "Заявку создать нельзя: сначала повторите запись."}
        return {"role": "assistant", "content": "?"}

    agent.set_llm(ScriptedLLM(script))
    conv = Conversation.create("A102AA01", "S-1013")
    r1 = agent.run_turn(conv, "Получить результат диагностики")
    assert r1["message"]["diagnosis"]["assessment"]["decision"] == "failed"
    r2 = agent.run_turn(conv, "Создай заявку")
    assert "drafts" not in r2["message"]
    assert db.query("SELECT count(*) AS n FROM drafts WHERE conversation_id = ?", (conv.id,))[0]["n"] == 0


def test_llm_error_does_not_crash():
    class Broken:
        def chat(self, messages, tools, tool_choice="auto"):
            raise RuntimeError("boom")

    agent.set_llm(Broken())
    conv = Conversation.create("A102AA01", "S-1011")
    r = agent.run_turn(conv, "Привет")
    assert "Ошибка" in r["message"]["text"]


def test_reopen_same_check_served_from_cache():
    calls = {"n": 0}

    def script(messages):
        calls["n"] += 1
        last = messages[-1]
        if last["role"] == "user":
            return _call("get_diagnosis")
        return {"role": "assistant", "content": "Значимых отклонений нет."}

    agent.set_llm(ScriptedLLM(script))
    c1 = Conversation.create("A102AA01", "S-1012")
    agent.run_turn(c1, "Получить результат диагностики")
    n_after_first = calls["n"]
    c2 = Conversation.create("A102AA01", "S-1012")
    r = agent.run_turn(c2, "Получить результат диагностики")
    assert calls["n"] == n_after_first and r["message"].get("cached") and r["tokens_in"] == 0
    assert Conversation.load(c2.id).assessment["decision"] == "normal"


def test_warmup_fills_answer_cache(monkeypatch):
    from app import warmup as w

    def script(messages):
        last = messages[-1]
        if last["role"] == "user":
            return _call("get_diagnosis")
        return {"role": "assistant", "content": "Готово."}

    agent.set_llm(ScriptedLLM(script))
    monkeypatch.setattr(w, "warm_model", lambda: {"skipped": True})
    monkeypatch.setattr(w, "DEMO_CHECKS", [("A102AA01", "S-1011")])
    first = w.warmup()
    second = w.warmup()
    assert not first["checks"][0].get("cached") and second["checks"][0]["cached"] is True


def test_endless_search_gets_final_answer_not_dead_end():
    """Модель всё время ищет: после лимита поисков бэкенд просит ответить без инструментов (tool_choice=none)."""
    class Stubborn:
        calls, choices = 0, []

        def chat(self, messages, tools, tool_choice="auto"):
            self.calls += 1
            self.choices.append(tool_choice)
            if tool_choice == "none":
                return ({"role": "assistant", "content": "«22,6+0,8 МПа» [236-3902150-Б РЭ, стр. 37](page:yamz236_re/37)"},
                        {"tokens_in": 10, "tokens_out": 5, "model": "fake"})
            return _call("search_manual", {"queries": [f"форсунка давление {self.calls}", "впрыск"]}, f"c{self.calls}"), \
                {"tokens_in": 10, "tokens_out": 5, "model": "fake"}
    llm = Stubborn()
    agent.set_llm(llm)
    try:
        conv = Conversation.create("A101AA01", "S-1002")
        r = agent.run_turn(conv, "Какое давление начала впрыскивания?", level="novice")
    finally:
        agent.set_llm(None)
    assert "none" in llm.choices and llm.calls <= 5
    assert "Не удалось завершить" not in r["message"]["text"] and "Переформулируйте" not in r["message"]["text"]


def test_no_answer_at_all_gives_helpful_fallback():
    class Silent:
        def chat(self, messages, tools, tool_choice="auto"):
            return _call("search_manual", {"queries": ["форсунка давление начала впрыскивания"]}, "s1"), {"tokens_in": 1, "tokens_out": 1, "model": "fake"}
    agent.set_llm(Silent())
    try:
        r = agent.run_turn(Conversation.create("A101AA01", "S-1002"), "Какое давление начала впрыскивания?")
    finally:
        agent.set_llm(None)
    t = r["message"]["text"]
    assert "Не удалось завершить" not in t and "Не успел собрать полный ответ" in t and "page:" in t
