"""SQLite: статистика по машинам (диагностики, решения, заявки), состояние диалогов, журнал шагов агента."""
import json
import sqlite3
import threading
from datetime import datetime, timezone

from .config import settings

_lock = threading.Lock()
_conn: sqlite3.Connection | None = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS diagnoses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    conversation_id TEXT,
    vehicle_id TEXT NOT NULL,
    session_id TEXT NOT NULL,
    status TEXT, anomaly_type TEXT, anomaly_score REAL, confidence REAL, signal_quality TEXT,
    decision TEXT, urgency TEXT,
    raw_json TEXT
);
CREATE TABLE IF NOT EXISTS drafts (
    draft_id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    conversation_id TEXT NOT NULL,
    vehicle_id TEXT NOT NULL,
    session_id TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    urgency_basis TEXT,
    status TEXT NOT NULL,          -- pending | sent | cancelled | error
    ticket_id TEXT
);
CREATE TABLE IF NOT EXISTS tickets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    ticket_id TEXT NOT NULL,
    draft_id TEXT,
    conversation_id TEXT,
    vehicle_id TEXT NOT NULL,
    session_id TEXT NOT NULL,
    anomaly_type TEXT, urgency TEXT,
    payload_json TEXT
);
CREATE TABLE IF NOT EXISTS conversations (
    conversation_id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    vehicle_id TEXT NOT NULL,
    session_id TEXT NOT NULL,
    state_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS agent_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    conversation_id TEXT,
    turn_id TEXT,
    kind TEXT NOT NULL,            -- user | llm | tool | answer | error | ticket
    name TEXT,
    duration_ms INTEGER,
    tokens_in INTEGER,
    tokens_out INTEGER,
    data_json TEXT
);
CREATE TABLE IF NOT EXISTS answer_cache (
    vehicle_id TEXT NOT NULL,
    session_id TEXT NOT NULL,
    cache_key TEXT NOT NULL,         -- модель + версия промпта: при их смене кэш не используется
    created_at TEXT NOT NULL,
    item_json TEXT NOT NULL,
    state_json TEXT NOT NULL,
    PRIMARY KEY (vehicle_id, session_id, cache_key)
);
CREATE TABLE IF NOT EXISTS support_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    number TEXT,
    created_at TEXT NOT NULL,
    mechanic TEXT,
    conversation_id TEXT,
    vehicle_id TEXT NOT NULL,
    session_id TEXT,
    question TEXT,
    payload_json TEXT,
    status TEXT NOT NULL           -- new | sent_to_manufacturer | answered
);
CREATE TABLE IF NOT EXISTS mechanics (
    name TEXT PRIMARY KEY,           -- имя или табельный номер (демо: без пароля)
    created_at TEXT NOT NULL,
    last_login_at TEXT,
    policy_ack_at TEXT,              -- «Ознакомлен с политикой обработки персональных данных»
    pd_consent_at TEXT,              -- «Согласен на обработку персональных данных»
    policy_version TEXT,
    level TEXT                       -- expert | novice
);
CREATE TABLE IF NOT EXISTS consents (  -- журнал согласий: каждое подтверждение при входе
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    name TEXT NOT NULL,
    policy_version TEXT,
    policy_ack INTEGER NOT NULL,
    pd_consent INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS repair_steps (   -- журнал ремонта: шаги «Что сделать», отмеченные механиками
    conversation_id TEXT NOT NULL,
    idx INTEGER NOT NULL,
    vehicle_id TEXT NOT NULL,
    session_id TEXT,
    text TEXT,
    done INTEGER NOT NULL,
    done_by TEXT,
    done_at TEXT,
    result TEXT,                     -- ok («в норме») | fail («не в норме») | NULL
    comment TEXT,                    -- необязательный комментарий механика (можно голосом)
    PRIMARY KEY (conversation_id, idx)
);
CREATE INDEX IF NOT EXISTS ix_diag_vehicle ON diagnoses(vehicle_id);
CREATE INDEX IF NOT EXISTS ix_tickets_vehicle ON tickets(vehicle_id);
CREATE INDEX IF NOT EXISTS ix_log_conv ON agent_log(conversation_id);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def conn() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        settings.db_path.parent.mkdir(parents=True, exist_ok=True)
        _conn = sqlite3.connect(settings.db_path, check_same_thread=False)
        _conn.row_factory = sqlite3.Row
        _conn.executescript(SCHEMA)
        for sql in ("ALTER TABLE tickets ADD COLUMN mechanic TEXT", "ALTER TABLE repair_steps ADD COLUMN result TEXT",
                    "ALTER TABLE repair_steps ADD COLUMN comment TEXT"):  # миграция старых БД стенда
            try:
                _conn.execute(sql)
            except sqlite3.OperationalError:
                pass
    return _conn


def execute(sql: str, params: tuple = ()) -> int:
    with _lock:
        cur = conn().execute(sql, params)
        conn().commit()
        return cur.lastrowid


def execute_count(sql: str, params: tuple = ()) -> int:
    """Выполнить UPDATE/DELETE и вернуть число затронутых строк (для атомарных переходов статуса)."""
    with _lock:
        cur = conn().execute(sql, params)
        conn().commit()
        return cur.rowcount


def query(sql: str, params: tuple = ()) -> list[dict]:
    with _lock:
        return [dict(r) for r in conn().execute(sql, params).fetchall()]


def dumps(x) -> str:
    return json.dumps(x, ensure_ascii=False, default=str)


def reset_for_tests(path):
    """Переключить БД на другой файл (для тестов)."""
    global _conn
    if _conn is not None:
        _conn.close()
    _conn = None
    settings.db_path = path
