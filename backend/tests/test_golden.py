"""Золотой набор поиска (scripts/golden_set.py) без вызовов моделей: только BM25 и синонимы.
Ловит регрессии поиска и обрезки фрагментов (норматив должен попасть во фрагмент, который увидит модель)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from golden_set import GOLDEN, check_search  # noqa: E402

from app import tools  # noqa: E402
from app.tools import Conversation  # noqa: E402

pytestmark = pytest.mark.usefixtures("need_index")


@pytest.mark.parametrize("item", GOLDEN, ids=[g[0] for g in GOLDEN])
def test_golden_search(item):
    assert check_search(item, Conversation.create, tools.search_manual) == []
