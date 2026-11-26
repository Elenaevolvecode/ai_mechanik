"""Журнал шагов агента: JSON Lines в файл и таблица agent_log в SQLite."""
import json

from . import db
from .config import settings


def log_step(conversation_id: str | None, turn_id: str | None, kind: str, name: str | None = None,
             duration_ms: int | None = None, tokens_in: int | None = None, tokens_out: int | None = None, **data):
    rec = {"ts": db.now(), "conversation_id": conversation_id, "turn_id": turn_id, "kind": kind, "name": name,
           "duration_ms": duration_ms, "tokens_in": tokens_in, "tokens_out": tokens_out, "data": data}
    try:
        settings.log_path.parent.mkdir(parents=True, exist_ok=True)
        with open(settings.log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
    except OSError:
        pass
    db.execute(
        "INSERT INTO agent_log(ts, conversation_id, turn_id, kind, name, duration_ms, tokens_in, tokens_out, data_json) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        (rec["ts"], conversation_id, turn_id, kind, name, duration_ms, tokens_in, tokens_out, db.dumps(data)),
    )
