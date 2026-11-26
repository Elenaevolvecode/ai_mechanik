"""Клиент YandexGPT / эмбеддингов Яндекса через OpenAI-совместимый API Yandex AI Studio.

Адрес API, ключ, ID каталога и имена моделей — из .env. Короткие имена моделей
разворачиваются в URI: yandexgpt-5.1 → gpt://<каталог>/yandexgpt-5.1/latest,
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
    if "/" not in name:  # имена моделей в Yandex AI Studio идут с версией: yandexgpt-5.1/latest
        name += "/latest"
    return f"{scheme}://{settings.yandex_folder_id}/{name}"


def chat_model_uri() -> str:
    return _uri("gpt", settings.yandex_chat_model)


def vision_model_uri() -> str:
    return _uri("gpt", settings.yandex_vision_model)


def translate_model_uri() -> str:
    return _uri("gpt", settings.yandex_translate_model) if settings.yandex_translate_model else chat_model_uri()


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


def _embed_one(text: str, kind: str, attempts: int = 6) -> list[float]:
    for attempt in range(attempts):
        try:
            return embed([text], kind)[0]
        except Exception as e:
            if attempt == attempts - 1:
                raise
            wait = min(30, 2 ** attempt)
            log.warning("эмбеддинг: ошибка (%s), повтор через %s с", e, wait)
            time.sleep(wait)


def embed_many(texts: list[str], kind: str = "doc", workers: int | None = None,
               progress: Callable[[int], None] | None = None) -> list[list[float]]:
    """Эмбеддинги для индексации. API Яндекса принимает один текст за запрос, поэтому шлём параллельно."""
    from concurrent.futures import ThreadPoolExecutor

    workers = workers or settings.embed_workers
    out: list[list[float] | None] = [None] * len(texts)
    done = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(_embed_one, t, kind): i for i, t in enumerate(texts)}
        for fut in futures:  # порядок отправки; ждём каждый по очереди
            out[futures[fut]] = fut.result()
            done += 1
            if progress and (done % 100 == 0 or done == len(texts)):
                progress(done)
    return out  # type: ignore[return-value]


def translate_to_russian(text: str) -> str:
    """Перевод поискового запроса на русский (руководства только на русском)."""
    resp = client().chat.completions.create(
        model=chat_model_uri(), temperature=0,
        messages=[{"role": "system", "content": "Переведи запрос механика на русский язык техническими словами, как в "
                                                  "руководстве по ремонту двигателя. Верни только перевод, без пояснений."},
                  {"role": "user", "content": text}])
    return (resp.choices[0].message.content or text).strip().strip('"«»')


def translate_reply(reply: str, question: str, lang_name: str | None = None) -> str:
    """Перевод готового ответа агента на язык механика с сохранением разметки, ссылок и цитат."""
    target = lang_name or "язык этого вопроса механика"
    resp = client().chat.completions.create(
        model=translate_model_uri(), temperature=0,
        messages=[{"role": "system", "content": (
            f"Переведи ответ помощника механика на {target}. Вопрос механика: «{question}».\n"
            "Правила: сохрани markdown; ссылки вида [документ, стр. N](page:...) оставь БЕЗ изменений; заголовки "
            "**Что случилось**, **Чем грозит**, **Что сделать**, **Возможный ремонт**, **Запчасти**, **Ограничения**, "
            "**Вывод** оставь по-русски; цитаты в «…» переведи; числа и единицы не меняй; не добавляй разделов и "
            "сведений, которых нет в ответе. Технические термины переводи точно (коробка передач, сцепление, "
            "форсунка), если точного слова нет — оставь русский термин. Верни только перевод.")},
                  {"role": "user", "content": reply}])
    return (resp.choices[0].message.content or reply).strip()
