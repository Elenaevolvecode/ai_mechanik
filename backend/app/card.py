"""Карточка вердикта: блоки ответа агента и ссылки на страницы для быстрого чтения на телефоне."""
import re

from .manuals import BY_ID

SECTIONS = {
    "what": ("что случилось", "наблюдения", "что произошло"),
    "risk": ("чем грозит", "риск"),
    "todo": ("что сделать", "что проверить", "проверки", "рекомендация", "рекомендации"),
    "repair": ("возможный ремонт", "ремонт"),
    "parts": ("запчасти", "запасные части"),
    "limits": ("ограничения",),
    "conclusion": ("вывод",),
}
_HEAD = re.compile(r"^\s*(?:#+\s*)?\*\*([^*\n]{2,40}?)\*\*\s*:?\s*[—–-]?\s*(.*)$")
_HEAD_PLAIN = re.compile(r"^\s*#+\s*([^\n]{2,40}?)\s*:?\s*$")
_CITE = re.compile(r"\[([^\]]+)\]\(page:([\w-]+)/(\d+)\)")


def _key(title: str) -> str | None:
    t = title.strip().lower().rstrip(":").strip()
    for key, names in SECTIONS.items():
        if any(t.startswith(n) for n in names):
            return key
    return None


def split_sections(text: str) -> tuple[dict[str, str], str]:
    """Разбивает markdown-ответ по заголовкам **Что случилось** и т.п. Возвращает (блоки, текст до первого блока)."""
    blocks: dict[str, list[str]] = {}
    intro: list[str] = []
    current = None
    for line in text.splitlines():
        m = _HEAD.match(line) or _HEAD_PLAIN.match(line)
        key = _key(m.group(1)) if m else None
        if key:
            current = key
            blocks.setdefault(key, [])
            rest = m.group(2).strip() if m.lastindex and m.lastindex >= 2 else ""
            if rest:
                blocks[key].append(rest)
            continue
        (blocks[current] if current else intro).append(line)
    return {k: "\n".join(v).strip() for k, v in blocks.items() if "\n".join(v).strip()}, "\n".join(intro).strip()


def cites(text: str) -> list[dict]:
    out, seen = [], set()
    for label, mid, page in _CITE.findall(text):
        key = (mid, int(page))
        if key in seen or mid not in BY_ID:
            continue
        seen.add(key)
        out.append({"manual_id": mid, "manual": BY_ID[mid].designation, "pdf_page": int(page),
                    "label": f"{BY_ID[mid].designation}, стр. {page}"})
    return sorted(out, key=lambda c: (c["manual"], c["pdf_page"]))


def build_card(reply: str, diagnosis: dict | None, assessment: dict | None) -> dict | None:
    if not diagnosis or not assessment:
        return None
    sections, intro = split_sections(reply)
    lim = sections.get("limits", "")
    if lim and not _CITE.search(lim) and "рекомендация" not in lim.lower():
        sections.pop("limits")  # ограничений по руководству нет (общие слова вроде «решение по звуку») — раздел не показываем
    return {"decision": assessment["decision"], "sections": sections, "intro": intro, "cites": cites(reply)}
