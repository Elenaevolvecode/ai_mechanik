"""Клиент YandexGPT / эмбеддингов Яндекса через OpenAI-совместимый API Yandex AI Studio.

Адрес API, ключ, ID каталога и имена моделей — из .env. Короткие имена моделей
разворачиваются в URI: yandexgpt-5.1 → gpt://<каталог>/yandexgpt-5.1,
text-search-doc/latest → emb://<каталог>/text-search-doc/latest.
"""
import logging
import time
from typing import Callable

from .config import settings

log = logging.getLogger(__name__)


def missing_settings() -> list[str]:
    return [name for name, val in (("YANDEX_API_KEY", settings.yandex_api_key),
                                   ("YANDEX_FOLDER_ID", settings.yandex_folder_id)) if not val]


def _uri(scheme: str, name: str) -> str:
    name = name.strip()
    if "://" in name:
        return name
    return f"{scheme}://{settings.yandex_folder_id}/{name}"


def chat_model_uri() -> str:
    return _uri("gpt", settings.yandex_chat_model)


def embed_model_name(kind: str) -> str:
    return _uri("emb", settings.yandex_embed_query_model if kind == "query" else settings.yandex_embed_doc_model)


def client():
    from openai import OpenAI
    return OpenAI(
        api_key=settings.yandex_api_key,
        base_url=settings.yandex_base_url,
        project=settings.yandex_folder_id,                  # ID каталога (заголовок OpenAI-Project)
        default_headers={"Authorization": f"Api-Key {settings.yandex_api_key}"},  # формат ключа Яндекса
        max_retries=3,
    )


def embed(texts: list[str], kind: str = "doc") -> list[list[float]]:
    resp = client().embeddings.create(model=embed_model_name(kind), input=texts, encoding_format="float")
    return [d.embedding for d in resp.data]


def embed_many(texts: list[str], kind: str = "doc", batch: int = 32,
               progress: Callable[[int], None] | None = None) -> list[list[float]]:
    """Эмбеддинги для индексации: пакетами, а если API не принимает список — по одному, с паузами при ошибках."""
    out: list[list[float]] = []
    single = False
    i = 0
    while i < len(texts):
        part = texts[i:i + (1 if single else batch)]
        for attempt in range(6):
            try:
                vecs = embed(part, kind)
                if len(vecs) != len(part):
                    raise ValueError(f"получено {len(vecs)} векторов на {len(part)} текстов")
                break
            except Exception as e:
                if not single and attempt == 0 and len(part) > 1:
                    log.warning("Пакетный запрос не прошёл (%s), перехожу на запросы по одному", e)
                    print("пакетный запрос не прошёл, отправляю по одному:", e)
                    single = True
                    part = texts[i:i + 1]
                    continue
                if attempt == 5:
                    raise
                wait = min(30, 2 ** attempt)
                print(f"ошибка ({e}), повтор через {wait} с")
                time.sleep(wait)
        out.extend(vecs)
        i += len(part)
        if progress and (i % 100 < len(part) or i == len(texts)):
            progress(i)
    return out
