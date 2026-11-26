"""Цены моделей Yandex AI Studio, ₽ за 1000 токенов: [вход, выход, кэшированный вход]. Переопределяются в .env (LLM_PRICES).

Значения — из детализации Yandex Cloud (28.11): Qwen 3.6 35B 0,20 / 0,30 / 0,05; DeepSeek v4 flash 0,30 / 0,50 / 0,075;
Alice AI LLM Flash 0,10 / 0,20; YandexGPT Pro 5.1 0,80 / 0,80 / 0,80 (скидки на кэш нет); эмбеддинги 0,01.
"""
import json
import os
import re

DEFAULT = {
    "qwen3.6-35b-a3b": [0.20, 0.30, 0.05],
    "deepseek-v4-flash": [0.30, 0.50, 0.075],
    "aliceai-llm-flash": [0.10, 0.20, 0.10],
    "yandexgpt-5.1": [0.80, 0.80, 0.80],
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
