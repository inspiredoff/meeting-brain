"""Общие фикстуры тестов: изолированный каталог data/ через DATA_DIR."""

from collections.abc import Iterator

import pytest

from server.config import get_settings


@pytest.fixture
def isolated_data_dir(tmp_path, monkeypatch) -> Iterator[str]:
    """Перенаправить data/ во временную папку и сбросить кэш настроек."""
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    get_settings.cache_clear()
    yield str(tmp_path)
    get_settings.cache_clear()
