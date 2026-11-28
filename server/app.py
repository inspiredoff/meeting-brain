"""FastAPI-эндпоинт приёма аудио.

Только кладёт файл в `data/inbox/` с timestamp-префиксом — обработку делает
cron-воркер (`server/worker.py`). Загрузку и обработку не смешиваем.
"""

import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, UploadFile
from fastapi.responses import JSONResponse

from server.config import Settings, get_settings
from server.notes import AUDIO_EXTENSIONS, unique_dest

logger = logging.getLogger(__name__)

app = FastAPI(title="meeting-brain", summary="Приём аудио записей встреч")

# Файлы, начинающиеся с точки, воркер пропускает: сюда пишутся временные
# (.part) файлы во время загрузки, чтобы воркер не взял недописанный файл.
PART_SUFFIX = ".part"


def _safe_name(filename: str | None) -> str:
    if not filename:
        raise HTTPException(status_code=400, detail="Имя файла не передано")
    name = Path(filename).name  # обрезать возможные пути
    if not name or name in {".", ".."}:
        raise HTTPException(status_code=400, detail="Некорректное имя файла")
    return name


def _timestamped_name(filename: str, now: datetime) -> str:
    return f"{now.strftime('%Y-%m-%d_%H%M%S')}-{filename}"


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/upload", status_code=202)
async def upload(
    file: UploadFile,
    settings: Annotated[Settings, Depends(get_settings)],
) -> JSONResponse:
    """Принять аудио (webm/m4a/mp3/wav/ogg) и положить в `data/inbox/`."""
    original = _safe_name(file.filename)
    suffix = Path(original).suffix.lower()
    if suffix not in AUDIO_EXTENSIONS:
        raise HTTPException(
            status_code=415,
            detail=f"Неразрешённый формат {suffix or '<без расширения>'}: "
            f"допустимы {', '.join(sorted(AUDIO_EXTENSIONS))}",
        )

    settings.ensure_dirs()
    now = datetime.now(UTC).astimezone()
    final_name = _timestamped_name(original, now)
    # .part-имя уникально на запрос: параллельные аплоады не портят файлы друг
    # друга; финальное имя — с суффиксом при коллизии (та же секунда + то же
    # имя), чтобы os.replace не перезаписал чужую запись молча.
    part_path = settings.inbox_dir / f".{uuid4().hex}{PART_SUFFIX}"
    try:
        with part_path.open("wb") as out:
            while chunk := await file.read(1024 * 1024):
                out.write(chunk)
        final_path = unique_dest(settings.inbox_dir / final_name)
        part_path.replace(final_path)
    finally:
        part_path.unlink(missing_ok=True)
    logger.info("аудио сохранено: %s", final_path)
    return JSONResponse(status_code=202, content={"filename": final_path.name})
