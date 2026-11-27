"""Настройки приложения. Все адреса внешних сервисов и пороги берутся из .env (требование F6)."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")


def _path(name: str, default: Path) -> Path:
    """Путь из .env; относительный путь считается от корня проекта."""
    raw = os.getenv(name)
    p = Path(raw).expanduser() if raw else default
    return p if p.is_absolute() else ROOT / p


def _list(name: str, default: str) -> list[str]:
    return [x.strip() for x in os.getenv(name, default).split(",") if x.strip()]


class Settings:
    # YandexGPT через Yandex AI Studio (OpenAI-совместимый API)
    yandex_api_key: str = os.getenv("YANDEX_API_KEY", "")
    yandex_folder_id: str = os.getenv("YANDEX_FOLDER_ID", "")
    yandex_base_url: str = os.getenv("YANDEX_BASE_URL", "https://ai.api.cloud.yandex.net/v1").rstrip("/")
    # yandex — Yandex AI Studio; local — свой OpenAI-совместимый сервер (коробочная версия: vLLM с открытой Qwen):
    # имена моделей передаются как есть, без gpt://<каталог>/, ключ — обычный Bearer, YANDEX_FOLDER_ID не нужен
    llm_provider: str = os.getenv("LLM_PROVIDER", "yandex").strip().lower()
    # Короткое имя (yandexgpt-5.1) разворачивается в gpt://<каталог>/yandexgpt-5.1; полный URI берётся как есть
    yandex_chat_model: str = os.getenv("YANDEX_CHAT_MODEL", "qwen3.6-35b-a3b/latest")
    # Модель для перевода ответа на язык механика (по умолчанию — та же, что для агента)
    yandex_translate_model: str = os.getenv("YANDEX_TRANSLATE_MODEL", "aliceai-llm-flash/latest")
    # reasoning_effort для модели агента: "none" отключает скрытые размышления у Qwen (экономия выходных токенов)
    llm_reasoning_effort: str = os.getenv("LLM_REASONING_EFFORT", "none")
    admin_token: str = os.getenv("ADMIN_TOKEN", "")              # защита /api/admin/warmup на стенде
    answer_cache: bool = os.getenv("ANSWER_CACHE", "1") == "1"   # повтор той же проверки — ответ из БД
    # Мультимодальная модель для OCR страниц-картинок (проверено 27.11: qwen3.6 читает изображения)
    yandex_vision_model: str = os.getenv("YANDEX_VISION_MODEL", "qwen3.6-35b-a3b/latest")
    yandex_embed_doc_model: str = os.getenv("YANDEX_EMBED_DOC_MODEL", "text-search-doc/latest")
    yandex_embed_query_model: str = os.getenv("YANDEX_EMBED_QUERY_MODEL", "text-search-query/latest")
    embed_workers: int = int(os.getenv("YANDEX_EMBED_WORKERS", "8"))
    llm_temperature: float | None = float(os.environ["LLM_TEMPERATURE"]) if os.getenv("LLM_TEMPERATURE") else 0.2

    # Внешние сервисы
    ml_url: str = os.getenv("ML_URL", "http://127.0.0.1:8001").rstrip("/")
    toir_url: str = os.getenv("TOIR_URL", "http://127.0.0.1:8002").rstrip("/")
    http_timeout: float = float(os.getenv("HTTP_TIMEOUT", "15"))

    # Правила агента (основание показывается механику)
    low_confidence_threshold: float = float(os.getenv("LOW_CONFIDENCE_THRESHOLD", "0.6"))       # предупреждение
    no_ticket_confidence_threshold: float = float(os.getenv("NO_TICKET_CONFIDENCE_THRESHOLD", "0.5"))  # ниже — без заявки
    # Базовая критичность типов неисправностей (наша логика, основание показывается механику)
    fault_criticality: dict = dict(x.split(":") for x in _list(
        "FAULT_CRITICALITY", "F01:medium,F02:high,F03:high,F04:medium,F05:low,F06:low,F07:low,F08:medium,"
                             "F09:medium,F10:low,F11:low,F12:medium,F13:medium,F14:high"))
    recheck_before_trip_types: list[str] = _list("RECHECK_BEFORE_TRIP_TYPES", "F02,F03")
    high_urgency_score: float = float(os.getenv("HIGH_URGENCY_SCORE", "0.8"))
    low_urgency_score: float = float(os.getenv("LOW_URGENCY_SCORE", "0.6"))
    max_agent_steps: int = int(os.getenv("MAX_AGENT_STEPS", "8"))
    max_searches_per_turn: int = int(os.getenv("MAX_SEARCHES_PER_TURN", "4"))  # запросов: 2 вызова по 2 (повтор с переформулировкой)
    search_top_k: int = int(os.getenv("SEARCH_TOP_K", "4"))
    fragment_chars: int = int(os.getenv("FRAGMENT_CHARS", "700"))
    search_max_pages: int = int(os.getenv("SEARCH_MAX_PAGES", "6"))   # страниц на вызов поиска (по 1–2 запросам)

    # Пути
    manuals_dir: Path = _path("MANUALS_DIR", ROOT / "manuals")
    # материалы задачи (данные заглушек: vehicles.json, fault_types.json) в репозиторий не входят — лежат в приватном
    # репозитории ai_mech (папка materials) или скачиваются по ссылке; папка задаётся MATERIALS_DIR
    materials_dir: Path = _path("MATERIALS_DIR", ROOT / "mock" / "data")
    vehicles_path: Path = _path("VEHICLES_PATH", materials_dir / "vehicles.json")
    fault_types_path: Path = _path("FAULT_TYPES_PATH", materials_dir / "fault_types.json")
    index_dir: Path = _path("INDEX_DIR", ROOT / "data" / "index")
    db_path: Path = _path("DB_PATH", ROOT / "data" / "mechanic.sqlite3")
    log_path: Path = _path("AGENT_LOG_PATH", ROOT / "logs" / "agent.jsonl")
    frontend_dist: Path = _path("FRONTEND_DIST", ROOT / "frontend" / "dist")


settings = Settings()
