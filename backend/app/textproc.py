"""Очистка текста страниц и токенизация для BM25 (русский стемминг)."""
import re

import snowballstemmer

_ru = snowballstemmer.stemmer("russian")
_en = snowballstemmer.stemmer("english")
_TOKEN = re.compile(r"[a-zа-я0-9]+(?:[.,][0-9]+)?", re.IGNORECASE)

# частые слова, которые только шумят в поиске
STOP = set("""и в во не что он на я с со как а то все она так его но да ты к у же вы за бы по только ее мне было вот
от меня еще нет о из ему теперь когда даже ну вдруг ли если уже или ни быть был него до вас нибудь опять уж вам
ведь там потом себя ничего ей может они тут где есть надо ней для мы тебя их чем была сам чтоб без будто чего раз
тоже себе под будет ж тогда кто этот того потому этого какой совсем ним здесь этом один почти мой тем чтобы нее
сейчас были куда зачем всех никогда можно при наконец два об другой хоть после над больше тот через эти нас про
всего них какая много разве три эту моя впрочем хорошо свою этой перед иногда лучше чуть том нельзя такой им более
всегда конечно всю между это рис см стр""".split())


def clean_page_text(text: str) -> str:
    text = text.replace("­", "")                       # мягкие переносы
    text = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", text)      # переносы слов «со-\nстоят»
    text = re.sub(r"[ \t ]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def tokenize(text: str) -> list[str]:
    out = []
    for t in _TOKEN.findall(text.lower().replace("ё", "е")):
        if t in STOP:
            continue
        if t[0].isdigit():
            out.append(t.replace(",", "."))
        elif re.match(r"[a-z]", t):
            out.append(_en.stemWord(t))
        else:
            out.append(_ru.stemWord(t))
    return out


# Синонимы технических терминов для поискового запроса (основы после стемминга): запрос «момент затяжки» находит и
# «Мкр=135 Н·м», «впрыск» — и «впрыскивание», «форсунка» — и «распылитель». Добавляются только к запросу, не к индексу.
_SYN_GROUPS = [
    ["впрыск", "впрыскиван", "впрыскив", "подач"],
    ["форсунк", "распылител"],
    ["затяжк", "затянут", "затягива", "мкр", "доверн", "крутящ"],
    ["зазор", "щуп"],
    ["клапан", "клапанн"],
    ["аварийн", "сигнализатор", "сигнал"],
    ["тнвд", "топливн", "насос"],
    ["опережен", "угол"],
    ["перегрев", "охлажда"],
    ["свеч", "электрод"],
]
_SYN = {}
for g in _SYN_GROUPS:
    for t in g:
        _SYN.setdefault(t, set()).update(x for x in g if x != t)


def expand_query_tokens(tokens: list[str]) -> list[str]:
    out = list(tokens)
    for t in tokens:
        for key, syns in _SYN.items():
            if t.startswith(key) or key.startswith(t) and len(t) >= 4:
                out += [x for x in syns if x not in out]
    return out
