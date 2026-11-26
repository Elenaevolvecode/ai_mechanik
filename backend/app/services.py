"""Клиенты внешних сервисов: Mock ML (/diagnose) и Mock ТОиР (/tickets). Адреса из .env."""
import httpx

from .config import settings


class ServiceError(Exception):
    def __init__(self, service: str, message: str, status_code: int | None = None):
        super().__init__(f"{service}: {message}")
        self.service, self.message, self.status_code = service, message, status_code


def _post(service: str, url: str, payload: dict, ok: tuple[int, ...]) -> dict:
    try:
        r = httpx.post(url, json=payload, timeout=settings.http_timeout)
    except httpx.HTTPError as e:
        raise ServiceError(service, f"сервис недоступен ({e.__class__.__name__}) по адресу {url}") from e
    if r.status_code not in ok:
        try:
            detail = r.json().get("detail", r.text)
        except ValueError:
            detail = r.text
        raise ServiceError(service, f"HTTP {r.status_code}: {detail}", r.status_code)
    return r.json()


def diagnose(vehicle_id: str, session_id: str) -> dict:
    return _post("Mock ML", f"{settings.ml_url}/diagnose", {"vehicle_id": vehicle_id, "session_id": session_id}, (200,))


def create_ticket(payload: dict) -> dict:
    return _post("Mock ТОиР", f"{settings.toir_url}/tickets", payload, (200, 201))
