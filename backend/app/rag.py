"""Индекс фрагментов руководств и гибридный поиск (BM25 + эмбеддинги OpenAI, слияние RRF).

Фильтр по двигателю задаёт вызывающий код (бэкенд по выбранной машине), а не LLM.
"""
import json
import logging
from functools import lru_cache

import numpy as np
from rank_bm25 import BM25Okapi

from . import yandex
from .config import settings
from .manuals import BY_ID, manuals_for_engine
from .textproc import expand_query_tokens, tokenize

log = logging.getLogger(__name__)

CHUNKS_FILE = "chunks.jsonl"
EMB_FILE = "embeddings.npy"
EMB_META = "embeddings.json"


class ManualIndex:
    def __init__(self, chunks: list[dict], embeddings: np.ndarray | None):
        self.chunks = chunks
        self.embeddings = embeddings
        self.bm25_by_manual: dict[str, tuple[BM25Okapi, list[int]]] = {}
        by_manual: dict[str, list[int]] = {}
        for i, c in enumerate(chunks):
            by_manual.setdefault(c["manual_id"], []).append(i)
        for mid, idx in by_manual.items():
            self.bm25_by_manual[mid] = (BM25Okapi([chunks[i]["tokens"] for i in idx]), idx)

    @classmethod
    def load(cls) -> "ManualIndex":
        path = settings.index_dir / CHUNKS_FILE
        if not path.exists():
            raise FileNotFoundError(f"Индекс не найден: {path}. Запустите: python scripts/build_index.py")
        chunks = [json.loads(line) for line in path.open(encoding="utf-8")]
        emb = None
        emb_path = settings.index_dir / EMB_FILE
        if emb_path.exists():
            meta = json.loads((settings.index_dir / EMB_META).read_text(encoding="utf-8"))
            if meta.get("count") == len(chunks) and meta.get("model") == yandex.embed_model_name("doc"):
                emb = np.load(emb_path).astype(np.float32)
                emb /= np.linalg.norm(emb, axis=1, keepdims=True) + 1e-9
            else:
                log.warning("Эмбеддинги не соответствуют фрагментам или модели, используется только BM25. "
                            "Перестройте индекс: python scripts/build_index.py")
        return cls(chunks, emb)

    # --- поиск ---
    def _bm25(self, query: str, manual_ids: list[str], k: int) -> list[int]:
        q = expand_query_tokens(tokenize(query))  # + синонимы технических терминов
        if not q:
            return []
        scored = []
        for mid in manual_ids:
            if mid not in self.bm25_by_manual:
                continue
            bm, idx = self.bm25_by_manual[mid]
            for local, s in enumerate(bm.get_scores(q)):
                if s > 0:
                    if self.chunks[idx[local]].get("is_toc"):
                        s *= 0.2  # оглавление почти никогда не содержит ответа
                    scored.append((s, idx[local]))
        scored.sort(reverse=True)
        return [i for _, i in scored[:k]]

    def _dense(self, query: str, manual_ids: list[str], k: int) -> list[int]:
        if self.embeddings is None or yandex.missing_settings():
            return []
        try:
            qv = embed_texts([query], kind="query")[0]
        except Exception as e:  # поиск не должен падать из-за эмбеддингов
            log.warning("Эмбеддинг запроса не получен: %s", e)
            return []
        allowed = np.array([c["manual_id"] in manual_ids for c in self.chunks])
        sims = self.embeddings @ qv
        sims[~allowed] = -1
        top = np.argsort(-sims)[:k]
        return [int(i) for i in top if sims[i] > 0]

    def _page_chunks(self, key: tuple) -> list[dict]:
        if not hasattr(self, "_by_page"):
            self._by_page = {}
            for c in self.chunks:
                self._by_page.setdefault((c["manual_id"], c["pdf_page"]), []).append(c)
        return self._by_page.get(key, [])

    def _same_section(self, a: tuple, b: tuple) -> bool:
        """Следующая страница начинается тем же заголовком раздела (продолжение процедуры)."""
        ca, cb = self._page_chunks(a), self._page_chunks(b)
        if not ca or not cb:
            return False
        head = lambda c: c[0]["text"].strip().split("\n")[0].strip().lower()  # noqa: E731
        ha, hb = head(ca), head(cb)
        return len(ha) >= 15 and ha == hb

    def search(self, query: str, engine_model: str, k: int = 6) -> list[dict]:
        manual_ids = [m.id for m in manuals_for_engine(engine_model)]
        if not manual_ids:
            return []
        lists = [self._bm25(query, manual_ids, 30), self._dense(query, manual_ids, 30)]
        rrf: dict[int, float] = {}
        for lst in lists:
            for rank, i in enumerate(lst):
                rrf[i] = rrf.get(i, 0) + 1 / (60 + rank)
        # фрагменты одной страницы объединяем: модель видит больше разных страниц
        all_pages: dict[tuple, dict] = {}
        for i in sorted(rrf, key=lambda i: -rrf[i]):
            c = self.chunks[i]
            key = (c["manual_id"], c["pdf_page"])
            if key in all_pages:
                if len(all_pages[key]["parts"]) < 2:
                    all_pages[key]["parts"].append(c["text"])
                continue
            all_pages[key] = {"chunk": c, "parts": [c["text"]], "score": rrf[i]}
        # Сначала лучшие страницы по общему рейтингу. Если какого-то из руководств двигателя (РЭ/РК) среди них нет,
        # его лучшая страница занимает последнее место — расхождения между документами попадают в контекст,
        # но самые релевантные страницы не вытесняются.
        ranked = list(all_pages)  # уже по убыванию релевантности
        chosen = ranked[:k]
        for mid in manual_ids:
            if not any(key[0] == mid for key in chosen):
                extra = next((key for key in ranked if key[0] == mid), None)
                if extra:
                    chosen = (chosen[:-1] if len(chosen) >= k else chosen) + [extra]
        # Процедура, продолжающаяся на следующей странице с тем же заголовком (часто в РК ЯМЗ-536: нормативы
        # стоят на следующей странице) — следующая страница идёт в выдачу сразу за первой (не больше двух сверх k).
        extras = 0
        for key in list(chosen):
            nxt = (key[0], key[1] + 1)
            if nxt not in chosen and extras < 2 and self._same_section(key, nxt):
                extras += 1
                chosen.insert(chosen.index(key) + 1, nxt)
                if nxt not in all_pages:
                    first = self._page_chunks(nxt)
                    all_pages[nxt] = {"chunk": first[0], "parts": [c["text"] for c in first[:2]], "score": 0.0}
        out = []
        for (mid, page), v in ((key, all_pages[key]) for key in chosen):
            m = BY_ID[mid]
            out.append({
                "manual": m.designation,
                "manual_id": m.id,
                "pdf_page": page,
                "cite": f"[{m.designation}, стр. {page}](page:{m.id}/{page})",
                "text": "\n…\n".join(v["parts"]),
                "ocr": bool(v["chunk"].get("is_ocr")),
                "score": round(v["score"], 4),
            })
        return out


def embed_texts(texts: list[str], kind: str = "doc") -> np.ndarray:
    """Эмбеддинги Яндекса: kind="doc" для фрагментов руководств, kind="query" для поисковых запросов."""
    v = np.array(yandex.embed(texts, kind), dtype=np.float32)
    return v / (np.linalg.norm(v, axis=1, keepdims=True) + 1e-9)


@lru_cache
def get_index() -> ManualIndex:
    return ManualIndex.load()
