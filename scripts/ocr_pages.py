"""OCR страниц руководств почти без текстового слоя (чертежи, таблицы-картинки) мультимодальной моделью Yandex AI Studio.

    python scripts/ocr_pages.py            # распознать страницы, где меньше 100 символов текста
    python scripts/build_index.py          # затем перестроить индекс: распознанный текст войдёт в него

Результат: INDEX_DIR/ocr_pages.jsonl (в git не попадает, как и весь индекс).
Распознанный текст помечается в индексе как OCR: агент не берёт из него нормативы, только ссылается на рисунок.
"""
import argparse
import base64
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import pymupdf  # noqa: E402

from app import yandex  # noqa: E402
from app.config import settings  # noqa: E402
from app.manuals import MANUALS, manual_path  # noqa: E402
from app.textproc import clean_page_text  # noqa: E402

OCR_FILE = "ocr_pages.jsonl"
PROMPT = ("Это страница руководства по ремонту двигателя (чертёж, схема или таблица). Перепиши ТОЛЬКО то, что на ней "
          "написано: заголовки, подписи, обозначения деталей, позиции, размеры, цифры, текст таблиц — точно как на "
          "изображении. Не угадывай назначение деталей и не добавляй ничего от себя. Если текст неразборчив — пиши «[неразборчиво]». "
          "В конце одной строкой: «Тип: чертёж / схема / таблица / фото».")


def ocr_page(m, page: int, model: str) -> dict:
    pix = pymupdf.open(manual_path(m))[page - 1].get_pixmap(matrix=pymupdf.Matrix(1.6, 1.6))
    b64 = base64.b64encode(pix.tobytes("png")).decode()
    for attempt in range(4):
        try:
            r = yandex.client().chat.completions.create(model=model, max_tokens=4000, temperature=0, messages=[
                {"role": "user", "content": [{"type": "text", "text": PROMPT},
                                             {"type": "image_url", "image_url": {"url": "data:image/png;base64," + b64}}]}])
            return {"manual_id": m.id, "pdf_page": page, "text": (r.choices[0].message.content or "").strip(),
                    "model": model, "tokens_in": r.usage.prompt_tokens, "tokens_out": r.usage.completion_tokens}
        except Exception as e:
            if attempt == 3:
                return {"manual_id": m.id, "pdf_page": page, "error": str(e)[:300]}
            time.sleep(2 ** attempt * 2)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-chars", type=int, default=100, help="страницы с меньшим числом символов текста")
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    if yandex.missing_settings():
        sys.exit("Не заданы YANDEX_API_KEY / YANDEX_FOLDER_ID в .env")
    model = yandex.vision_model_uri()
    todo = []
    for m in MANUALS:
        doc = pymupdf.open(manual_path(m))
        todo += [(m, i + 1) for i in range(doc.page_count) if len(clean_page_text(doc[i].get_text())) < args.max_chars]
    out_path = settings.index_dir / OCR_FILE
    done = {}
    if out_path.exists():  # продолжаем с места остановки
        for line in out_path.open(encoding="utf-8"):
            r = json.loads(line)
            if r.get("text"):
                done[(r["manual_id"], r["pdf_page"])] = r
    todo = [(m, p) for m, p in todo if (m.id, p) not in done]
    print(f"Страниц к распознаванию: {len(todo)} (уже готово {len(done)}), модель {model}")
    settings.index_dir.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(args.workers) as pool, out_path.open("a", encoding="utf-8") as f:
        for i, r in enumerate(pool.map(lambda mp: ocr_page(mp[0], mp[1], model), todo), 1):
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
            f.flush()
            print(f"{i}/{len(todo)} {r['manual_id']} стр. {r['pdf_page']}: "
                  + (f"{len(r['text'])} симв." if r.get("text") else "ОШИБКА " + r.get("error", "")), flush=True)
    print(f"Готово: {out_path}. Теперь перестройте индекс: python scripts/build_index.py")


if __name__ == "__main__":
    main()
