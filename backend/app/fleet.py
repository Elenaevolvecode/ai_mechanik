"""Карточки ТС и история проверок из vehicles.json, справочник типов неисправностей."""
import json
from functools import lru_cache

from .config import settings


@lru_cache
def _data() -> dict:
    with open(settings.vehicles_path, encoding="utf-8") as f:
        return json.load(f)


@lru_cache
def fault_types() -> dict[str, str]:
    with open(settings.fault_types_path, encoding="utf-8") as f:
        return {x["code"]: x["title"] for x in json.load(f)}


def vehicles() -> list[dict]:
    return _data()["vehicles"]


def get_vehicle(vehicle_id: str) -> dict | None:
    return next((v for v in vehicles() if v["vehicle_id"] == vehicle_id), None)


def vehicle_card(v: dict) -> dict:
    """Карточка без истории проверок."""
    return {k: v[k] for k in ("vehicle_id", "garage_no", "make", "model", "vehicle_type", "engine_model", "fuel")}


def get_session(vehicle_id: str, session_id: str) -> dict | None:
    v = get_vehicle(vehicle_id)
    if not v:
        return None
    return next((s for s in v["sessions"] if s["session_id"] == session_id), None)
