"""Настройки приложения. Все адреса внешних сервисов и пороги берутся из .env (требование F6)."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")


def _list(name: str, default: str) -> list[str]:
    return [x.strip() for x in os.getenv(name, default).split(",") if x.strip()]


class Settings:
    # OpenAI
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "")
    openai_base_url: str | None = os.getenv("OPENAI_BASE_URL") or None
    openai_model: str = os.getenv("OPENAI_MODEL", "gpt-4.1-mini")
    embed_model: str = os.getenv("OPENAI_EMBED_MODEL", "text-embedding-3-small")

    # Внешние сервисы
    ml_url: str = os.getenv("ML_URL", "http://127.0.0.1:8001").rstrip("/")
    toir_url: str = os.getenv("TOIR_URL", "http://127.0.0.1:8002").rstrip("/")
    http_timeout: float = float(os.getenv("HTTP_TIMEOUT", "15"))

    # Правила агента (основание показывается механику)
    low_confidence_threshold: float = float(os.getenv("LOW_CONFIDENCE_THRESHOLD", "0.6"))
    recheck_before_trip_types: list[str] = _list("RECHECK_BEFORE_TRIP_TYPES", "F02,F03")
    high_urgency_types: list[str] = _list("HIGH_URGENCY_TYPES", "F02,F03,F14")
    high_urgency_score: float = float(os.getenv("HIGH_URGENCY_SCORE", "0.8"))
    low_urgency_score: float = float(os.getenv("LOW_URGENCY_SCORE", "0.6"))
    max_agent_steps: int = int(os.getenv("MAX_AGENT_STEPS", "8"))

    # Пути
    manuals_dir: Path = Path(os.getenv("MANUALS_DIR", ROOT / "manuals"))
    vehicles_path: Path = Path(os.getenv("VEHICLES_PATH", ROOT / "mock" / "data" / "vehicles.json"))
    fault_types_path: Path = Path(os.getenv("FAULT_TYPES_PATH", ROOT / "mock" / "data" / "fault_types.json"))
    index_dir: Path = Path(os.getenv("INDEX_DIR", ROOT / "data" / "index"))
    db_path: Path = Path(os.getenv("DB_PATH", ROOT / "data" / "mechanic.sqlite3"))
    log_path: Path = Path(os.getenv("AGENT_LOG_PATH", ROOT / "logs" / "agent.jsonl"))
    frontend_dist: Path = Path(os.getenv("FRONTEND_DIST", ROOT / "frontend" / "dist"))


settings = Settings()
