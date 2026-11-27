import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app import db  # noqa: E402
from app.config import settings  # noqa: E402


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="session", autouse=True)
def mocks(tmp_path_factory):
    """Поднимает настоящие заглушки заказчика на свободных портах."""
    procs, urls = [], {}
    # собственные синтетические данные (материалы организаторов в тестах не используются)
    data = Path(__file__).resolve().parent / "data"
    settings.vehicles_path, settings.fault_types_path = data / "vehicles.json", data / "fault_types.json"
    env = {**os.environ, "MOCK_DATA_PATH": str(data / "vehicles.json")}
    for name, mod in (("ml", "mock_ml.app:app"), ("toir", "mock_toir.app:app")):
        port = _free_port()
        procs.append(subprocess.Popen([sys.executable, "-m", "uvicorn", mod, "--port", str(port)], cwd=ROOT / "mock", env=env,
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        urls[name] = f"http://127.0.0.1:{port}"
    for url in urls.values():
        for _ in range(100):
            try:
                if httpx.get(url + "/health", timeout=0.5).status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(0.1)
    settings.ml_url, settings.toir_url = urls["ml"], urls["toir"]
    # юнит-тесты не ходят к моделям Яндекса (ни LLM, ни эмбеддинги, ни перевод): только подставные ответы
    settings.yandex_api_key = ""
    tmp = tmp_path_factory.mktemp("data")
    db.reset_for_tests(tmp / "test.sqlite3")
    settings.log_path = tmp / "agent.jsonl"
    if not (settings.index_dir / "chunks.jsonl").exists() and settings.manuals_dir.exists():
        subprocess.run([sys.executable, str(ROOT / "scripts" / "build_index.py"), "--no-embed"], check=False)
    yield urls
    for p in procs:
        p.terminate()


@pytest.fixture
def need_index():
    """Тесты поиска требуют индекс; руководства в репозиторий не входят (см. README)."""
    if not (settings.index_dir / "chunks.jsonl").exists():
        pytest.skip(f"нет индекса в {settings.index_dir}: положите PDF в MANUALS_DIR и выполните scripts/build_index.py")
