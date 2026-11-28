"""Единая точка конфигурации проекта.

Все пути `data/*` считаются от корня репозитория, параметры Whisper — из окружения
(см. `.env.example`). Секреты держим только в `.env`, не в коде.
"""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Настройки сервера и воркера.

    Переменные окружения: `DATA_DIR`, `WHISPER_MODEL`, `WHISPER_DEVICE`,
    `WHISPER_COMPUTE_TYPE` (можно задать в `.env`).
    """

    # .env ищем от корня репозитория, а не от CWD процесса: запуск воркера или
    # uvicorn из другого каталога не должен молча игнорировать настройки.
    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", env_file_encoding="utf-8")

    # Пути: data/ из корня репо, не коммитится.
    data_dir: Path = REPO_ROOT / "data"

    # Модель Whisper: качество на русском важнее скорости на CPU.
    whisper_model: str = "medium"
    whisper_device: str = "cpu"
    whisper_compute_type: str = "int8"

    @property
    def inbox_dir(self) -> Path:
        return self.data_dir / "inbox"

    @property
    def notes_dir(self) -> Path:
        return self.data_dir / "notes"

    @property
    def archive_dir(self) -> Path:
        return self.data_dir / "archive"

    @property
    def failed_dir(self) -> Path:
        return self.archive_dir / "failed"

    @property
    def lock_path(self) -> Path:
        return self.data_dir / ".worker.lock"

    def ensure_dirs(self) -> None:
        """Создать служебные каталоги data/, если их ещё нет."""
        for path in (self.inbox_dir, self.notes_dir, self.failed_dir):
            path.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    """Кэшированные настройки (один раз на процесс)."""
    return Settings()
