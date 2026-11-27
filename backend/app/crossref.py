"""Прежде чем объявлять противоречие между страницами: перекрёстные ссылки («указанном в разделе …») и перевод единиц.

Пример (ЯМЗ-236 РК): стр. 41 (п. 2.8, общие требования) — «в соответствии с моментом, указанном в разделе Сборка
двигателя: … 421–461 Н·м (43–47 кгс·м) в два приёма»; стр. 248 — п. 5.2.9 раздела 5 «Сборка двигателя»: «не менее чем
в три приёма, 421–461 Нм (42–46 кгс·м)». Стр. 41 сама отсылает к разделу, в котором стоит стр. 248, значения в Н·м
совпадают, а 42–46 кгс·м — неточный перевод (421–461 Н·м = 42,9–47,0 кгс·м). Правило — по стр. 248.
"""
import re
from functools import lru_cache

KGF = 9.80665
_REF = re.compile(r"(?:указанн\w*|приведенн\w*|приведённ\w*)\s+в\s+раздел[еу]\s+«?([А-ЯЁ][а-яё]+(?:\s+[а-яё]+){0,4})",
                  re.IGNORECASE)
_HEADING = re.compile(r"^\s*(\d{1,2})\s+([А-ЯЁ][а-яё]+(?:\s+[А-ЯЁа-яё0-9-]+){0,6})\s*$")
_TORQUE = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:-|–|…|\.\.\.|до)\s*(\d+(?:[.,]\d+)?)\s*Н\s*[·*⋅.]?\s*м\s*\(\s*(?:от\s+)?"
                     r"(\d+(?:[.,]\d+)?)\s*(?:-|–|…|\.\.\.|до)\s*(\d+(?:[.,]\d+)?)\s*кгс\s*[·*⋅.]?\s*м", re.IGNORECASE)


def _f(x: str) -> float:
    return float(x.replace(",", "."))


def _stems(s: str) -> list[str]:
    return [w[:5].lower() for w in re.findall(r"[А-ЯЁа-яё]{3,}", s)]


@lru_cache(maxsize=8)
def _page_texts(manual: str) -> tuple[str, ...]:
    import pymupdf
    from .manuals import BY_DESIGNATION, manual_path
    with pymupdf.open(manual_path(BY_DESIGNATION[manual])) as doc:
        return tuple(p.get_text() for p in doc)


@lru_cache(maxsize=8)
def _headings(manual: str) -> tuple[tuple[int, int, str], ...]:
    """(страница, номер раздела верхнего уровня, заголовок) без страниц оглавления."""
    out = []
    for i, text in enumerate(_page_texts(manual), start=1):
        if text.count("....") >= 3:   # оглавление
            continue
        for line in text.splitlines():
            m = _HEADING.match(line)
            if m and len(m.group(2)) >= 8:
                out.append((i, int(m.group(1)), m.group(2).strip()))
    return tuple(out)


def section_range(manual: str, title: str) -> tuple[int, int, str] | None:
    """Страницы раздела верхнего уровня с таким заголовком: (первая, последняя, заголовок)."""
    want = _stems(title)
    hs = _headings(manual)
    cands = [(len(set(_stems(head)) - set(want)), idx) for idx, (_, _, head) in enumerate(hs)
             if want and all(w in _stems(head) for w in want)]
    if not cands:
        return None
    idx = min(cands)[1]  # точнее всего совпадающий заголовок
    page, num, head = hs[idx]
    end = next((p - 1 for p, n, _ in hs[idx + 1:] if n == num + 1 and p > page), len(_page_texts(manual)))
    return page, end, head


def cross_refs(pages: list[tuple[str, int]]) -> list[dict]:
    """Страница отсылает к разделу, в который входит другая найденная страница — правило берётся из раздела."""
    out = []
    try:
        for manual, page in pages:
            text = re.sub(r"\s+", " ", _page_texts(manual)[page - 1])
            for m in _REF.finditer(text):
                rng = section_range(manual, m.group(1))
                if not rng:
                    continue
                inside = [p for mm, p in pages if mm == manual and rng[0] <= p <= rng[1] and p != page]
                if inside:
                    out.append({"manual": manual, "page": page, "refers_to": m.group(1).strip(),
                                "section": f"{rng[2]} (стр. {rng[0]}–{rng[1]})", "pages_in_section": inside})
    except Exception:  # нет PDF — подсказки просто не будет
        return []
    return out


def unit_checks(pages: list[tuple[str, int]]) -> list[dict]:
    """Моменты «A–B Н·м (C–D кгс·м)»: проверка перевода и совпадения значений в Н·м между страницами."""
    facts = []
    try:
        for manual, page in pages:
            text = re.sub(r"\s+", " ", _page_texts(manual)[page - 1])
            for m in _TORQUE.finditer(text):
                a, b, c, d = map(_f, m.groups())
                facts.append({"manual": manual, "page": page, "nm": (a, b), "kgf": (c, d),
                              "exact": (round(a / KGF, 1), round(b / KGF, 1))})
    except Exception:
        return []
    out = []
    for i, x in enumerate(facts):
        for y in facts[i + 1:]:
            if x["nm"] == y["nm"] and x["kgf"] != y["kgf"] and (x["manual"], x["page"]) != (y["manual"], y["page"]):
                ok = lambda f: all(abs(k - e) <= 0.6 for k, e in zip(f["kgf"], f["exact"]))  # noqa: E731
                bad = [f for f in (x, y) if not ok(f)]
                nm = f"{x['nm'][0]:g}–{x['nm'][1]:g} Н·м"
                ex = f"{x['exact'][0]:.1f}–{x['exact'][1]:.1f} кгс·м".replace(".", ",")
                out.append({"pages": [f"{x['manual']}, стр. {x['page']}", f"{y['manual']}, стр. {y['page']}"],
                            "note": f"Значения в Н·м совпадают ({nm}); {nm} = {ex}. " +
                                    ("Неточный перевод в кгс·м: " + ", ".join(f"стр. {f['page']}" for f in bad)
                                     + " — это не противоречие, основное значение — в Н·м." if bad else
                                     "Расхождение в кгс·м — округление, не противоречие.")})
    return out
