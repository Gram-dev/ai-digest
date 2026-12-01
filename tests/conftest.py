import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture(autouse=True)
def _isolate_data(tmp_path, monkeypatch):
    """Ни один тест не должен трогать настоящие выпуски в data/: по умолчанию — временные папки."""
    monkeypatch.setenv("DIGEST_DATA_DIR", str(tmp_path / "_ai"))
    monkeypatch.setenv("DIGEST_SOC_DATA_DIR", str(tmp_path / "_soc"))
    monkeypatch.setenv("DIGEST_SITE_DIR", str(tmp_path / "_site"))
