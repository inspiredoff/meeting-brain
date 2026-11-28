"""Cron-воркер: `data/inbox/` → транскрибация → черновая заметка → `data/archive/`.

Запуск: `uv run python -m server.worker`.

Гарантии:
- защита от параллельного запуска — `fcntl.flock` на `data/.worker.lock`, без ожидания;
- ошибки одного файла не блокируют остальные;
- битые/не-аудио файлы и пустые записи уходят в `data/archive/failed/`.
"""

import fcntl
import logging
import sys
from datetime import datetime
from pathlib import Path

from server.config import Settings, get_settings
from server.notes import note_filename, note_timestamp_from_name, render_note, unique_dest
from server.transcriber import EmptyAudioError, Transcriber

logger = logging.getLogger("server.worker")


def acquire_lock(lock_path: Path) -> int | None:
    """Взять lock без ожидания. Возвращает fd или None, если воркер уже работает."""
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fd = lock_path.open("w")
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        fd.close()
        return None
    return fd


def move_to_failed(settings: Settings, path: Path, mark: str | None = None) -> Path:
    """Перенести проблемный файл в `data/archive/failed/` (с опциональной пометкой)."""
    settings.ensure_dirs()
    name = path.name
    if mark:
        name = f"{path.stem}--{mark}{path.suffix}"
    dest = unique_dest(settings.failed_dir / name)
    path.replace(dest)
    return dest


def process_file(settings: Settings, transcriber: Transcriber, path: Path) -> bool:
    """Обработать один файл: транскрипт → заметка → архив. True, если успешно."""
    try:
        size = path.stat().st_size
    except FileNotFoundError:
        # Файл исчез между сканом inbox и обработкой — не ошибка конвейера.
        logger.warning("файл исчез до обработки: %s", path.name)
        return False
    if size == 0:
        # Пустой файл даже не декодируется — помечаем и не отдаём в Whisper.
        dest = move_to_failed(settings, path, mark="пустая-запись")
        logger.warning("нулевая длина аудио: %s → %s", path.name, dest)
        return False
    try:
        result = transcriber.transcribe(path)
    except EmptyAudioError:
        dest = move_to_failed(settings, path, mark="пустая-запись")
        logger.warning("пустая запись: %s → %s", path.name, dest)
        return False
    except Exception:
        logger.exception("ошибка транскрибации, файл перенесён в failed/: %s", path.name)
        move_to_failed(settings, path)
        return False

    timestamp = note_timestamp_from_name(
        path.name, fallback=datetime.fromtimestamp(path.stat().st_mtime)
    )
    note = render_note(
        text=result.text,
        language=result.language,
        duration=result.duration,
        model=transcriber.model_name,
        recorded_at=timestamp,
    )
    # Сохранение результата: ошибка диска не должна прерывать весь запуск —
    # файл остаётся в inbox, недописанная заметка удаляется (иначе дубль на
    # следующем прогоне).
    note_path = unique_dest(settings.notes_dir / note_filename(path.name, timestamp))
    try:
        note_path.write_text(note, encoding="utf-8")
        archived = unique_dest(settings.archive_dir / path.name)
        path.replace(archived)
    except Exception:
        logger.exception("ошибка сохранения результата, файл оставлен в inbox/: %s", path.name)
        note_path.unlink(missing_ok=True)
        return False
    logger.info("заметка создана: %s", note_path)
    logger.info("аудио перенесено в архив: %s", archived)
    return True


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    settings = get_settings()
    settings.ensure_dirs()

    lock = acquire_lock(settings.lock_path)
    if lock is None:
        logger.info("другой запуск воркера уже работает — выходим")
        return 0

    try:
        files = sorted(
            (
                p
                for p in settings.inbox_dir.iterdir()
                if p.is_file() and not p.name.startswith(".")
            ),
            key=lambda p: p.stat().st_mtime,
        )
        if not files:
            logger.info("inbox пуст — нечего обрабатывать")
            return 0

        transcriber = Transcriber(settings)
        try:
            # Модель грузим до цикла: опечатка в WHISPER_MODEL — глобальная
            # ошибка конфигурации, она не должна расставлять файлы по failed/.
            transcriber.ensure_model()
        except Exception:
            logger.exception(
                "не удалось загрузить модель Whisper (проверьте WHISPER_MODEL в .env), "
                "файлы не тронуты"
            )
            return 2

        results = [process_file(settings, transcriber, path) for path in files]
        if not all(results):
            logger.warning(
                "завершено с ошибками: %d из %d файлов не обработаны",
                results.count(False),
                len(results),
            )
            return 1
        return 0
    finally:
        lock.close()  # снимает flock


if __name__ == "__main__":
    sys.exit(main())
