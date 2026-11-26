"""Цены моделей Yandex AI Studio, ₽ за 1000 токенов: [вход, выход, кэшированный вход]. Переопределяются в .env (LLM_PRICES).

Значения по умолчанию (27.11): вход Qwen 3.6 35B — 0,2 ₽ (кэш 0,05), DeepSeek v4 flash — 0,3 ₽, Alice AI LLM Flash — 0,1 ₽
(данные заказчика); YandexGPT 5.1 — 0,8 ₽ (выведено из счёта: 965 ₽ за день, 92 % — YandexGPT 5.1 при 1,07 млн входных
и 29 тыс. выходных токенов; кэш скидки не даёт). ДОПУЩЕНИЯ: цена выхода = цене входа, если не сказано иное;
эмбеддинги text-search-* — 0,01 ₽ за 1000 токенов. Уточнить по прайсу и задать в LLM_PRICES.
"""
import json
import os
import re

DEFAULT = {
    "yandexgpt-5.1": [0.8, 0.8, 0.8],
    "yandexgpt-5-pro": [0.8, 0.8, 0.8],
    "qwen3.6-35b-a3b": [0.2, 0.2, 0.05],
    "deepseek-v4-flash": [0.3, 0.3, 0.3],
    "aliceai-llm-flash": [0.1, 0.1, 0.1],
    "text-search-doc": [0.01, 0.0, 0.01],
    "text-search-query": [0.01, 0.0, 0.01],
}
PRICES = {**DEFAULT, **json.loads(os.getenv("LLM_PRICES", "{}") or "{}")}


def model_key(model: str) -> str:
    """gpt://<каталог>/qwen3.6-35b-a3b/latest → qwen3.6-35b-a3b"""
    m = re.sub(r"^\w+://[^/]+/", "", model or "")
    return m.split("/")[0]


def cost(model: str, tokens_in: int, tokens_out: int, cached: int = 0) -> float:
    p = PRICES.get(model_key(model))
    if not p:
        return 0.0
    fresh = max(0, (tokens_in or 0) - (cached or 0))
    return (fresh * p[0] + (cached or 0) * p[2] + (tokens_out or 0) * p[1]) / 1000
