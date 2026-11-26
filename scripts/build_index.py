"""Разбор PDF-руководств по страницам и построение поискового индекса.

    python scripts/build_index.py            # BM25 + эмбеддинги Яндекса (если заданы YANDEX_API_KEY и YANDEX_FOLDER_ID)
    python scripts/build_index.py --no-embed # только BM25

Результат: data/index/chunks.jsonl (+ embeddings.npy). Номер страницы — номер страницы PDF, с 1.
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import numpy as np  # noqa: E402
import pymupdf  # noqa: E402

from app.config import settings  # noqa: E402
from app.manuals import MANUALS, manual_path  # noqa: E402
from app import yandex  # noqa: E402
from app.rag import CHUNKS_FILE, EMB_FILE, EMB_META  # noqa: E402
from app.textproc import clean_page_text, tokenize  # noqa: E402

CHUNK_CHARS = 1200
OVERLAP = 250
MIN_PAGE_CHARS = 40


def split_page(text: str) -> list[str]:
    if len(text) <= CHUNK_CHARS * 1.3:
        return [text]
    parts, start = [], 0
    while start < len(text):
        end = min(len(text), start + CHUNK_CHARS)
        if end < len(text):  # режем по границе абзаца или строки
            cut = max(text.rfind("\n\n", start + CHUNK_CHARS // 2, end), text.rfind("\n", start + CHUNK_CHARS // 2, end))
            if cut > 0:
                end = cut
        parts.append(text[start:end].strip())
        if end >= len(text):
            break
        start = max(end - OVERLAP, start + 1)
    return [p for p in parts if p]


def is_toc(text: str) -> bool:
    """Страница оглавления: много строк с отточиями и номером страницы в конце."""
    lines = [ln for ln in text.splitlines() if ln.strip()]
    dotted = sum(1 for ln in lines if re.search(r"\.{5,}\s*\d+\s*$", ln))
    return len(lines) > 0 and dotted >= max(4, len(lines) * 0.25)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-embed", action="store_true", help="не считать эмбеддинги")
    args = ap.parse_args()

    missing = [m.file for m in MANUALS if not manual_path(m).exists()]
    if missing:
        print(f"Не найдены PDF руководств в папке {settings.manuals_dir}:")
        for f in missing:
            print("  -", f)
        print("Положите файлы в эту папку или укажите другую в .env (MANUALS_DIR). См. README, раздел «Руководства».")
        sys.exit(1)
    settings.index_dir.mkdir(parents=True, exist_ok=True)
    chunks, empty_pages = [], {}
    ocr = {}
    ocr_path = settings.index_dir / "ocr_pages.jsonl"
    if ocr_path.exists():  # распознанный текст страниц-картинок (scripts/ocr_pages.py)
        for line in ocr_path.open(encoding="utf-8"):
            r = json.loads(line)
            if r.get("text"):
                ocr[(r["manual_id"], r["pdf_page"])] = r["text"]
        print(f"OCR: {len(ocr)} страниц")
    for m in MANUALS:
        path = manual_path(m)
        doc = pymupdf.open(path)
        empty = []
        for pno in range(doc.page_count):
            text = clean_page_text(doc[pno].get_text())
            is_ocr = False
            if len(text) < 100 and (m.id, pno + 1) in ocr:
                text = (text + "\n" if text else "") + ocr[(m.id, pno + 1)]
                is_ocr = True
            if len(text) < MIN_PAGE_CHARS:
                empty.append(pno + 1)
                continue
            for j, part in enumerate(split_page(text)):
                head = f"{m.designation}. Двигатель {', '.join(m.engines)}. Стр. {pno + 1}.\n"
                chunks.append({
                    "id": f"{m.id}:{pno + 1}:{j}",
                    "manual_id": m.id,
                    "manual": m.designation,
                    "engine_models": list(m.engines),
                    "pdf_page": pno + 1,
                    "text": part,
                    "is_toc": is_toc(part),
                    "is_ocr": is_ocr,
                    "tokens": tokenize(head + part),
                })
        empty_pages[m.id] = empty
        print(f"{m.id}: {doc.page_count} стр., пустых {len(empty)}, фрагментов всего {len(chunks)}")

    with open(settings.index_dir / CHUNKS_FILE, "w", encoding="utf-8") as f:
        for c in chunks:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    (settings.index_dir / "empty_pages.json").write_text(json.dumps(empty_pages, ensure_ascii=False, indent=1), encoding="utf-8")

    emb_path = settings.index_dir / EMB_FILE
    missing = yandex.missing_settings()
    if args.no_embed or missing:
        if emb_path.exists():
            emb_path.unlink()
        why = "--no-embed" if args.no_embed else "не заданы " + ", ".join(missing)
        print(f"Эмбеддинги не считались ({why}): поиск будет только BM25")
    else:
        texts = [f"{c['manual']}, стр. {c['pdf_page']}\n{c['text']}" for c in chunks]
        vecs = yandex.embed_many(texts, "doc", progress=lambda n: print(f"эмбеддинги {n}/{len(texts)}", flush=True))
        np.save(emb_path, np.asarray(vecs, dtype=np.float16))
        (settings.index_dir / EMB_META).write_text(
            json.dumps({"model": yandex.embed_model_name("doc"), "count": len(chunks)}), encoding="utf-8")
    print(f"Готово: {len(chunks)} фрагментов в {settings.index_dir}")


if __name__ == "__main__":
    main()
