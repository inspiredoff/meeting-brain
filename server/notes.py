"""Рендер черновой заметки `.md` для Obsidian-подобного формата.

Формат имени: `YYYY-MM-DD_HHMMSS-<исходное-имя>.md` — совпадает по времени
с timestamp-префиксом входного файла из `data/inbox/`.
"""

from datetime import datetime
from pathlib import Path

TAGS = ["встреча", "черновик"]

AUDIO_EXTENSIONS = frozenset({".webm", ".m4a", ".mp3", ".wav", ".ogg"})


def unique_dest(dest: Path) -> Path:
    """Если файл уже существует — добавить числовой суффикс перед расширением.

    Общая логика для inbox (эндпоинт), notes и archive: защита от молчаливой
    перезаписи при коллизиях имён.
    """
    if not dest.exists():
        return dest
    counter = 1
    while True:
        candidate = dest.with_name(f"{dest.stem}-{counter}{dest.suffix}")
        if not candidate.exists():
            return candidate
        counter += 1


def note_timestamp_from_name(source_name: str, fallback: datetime) -> datetime:
    """Взять timestamp из имени файла `YYYY-MM-DD_HHMMSS-*`, иначе — fallback (mtime)."""
    prefix = source_name[: len("YYYY-MM-DD_HHMMSS")]
    try:
        return datetime.strptime(prefix, "%Y-%m-%d_%H%M%S")
    except ValueError:
        return fallback


def note_filename(source_name: str, timestamp: datetime) -> str:
    """Имя заметки: `YYYY-MM-DD_HHMMSS-<исходное-имя без аудио-расширения>.md`.

    Если исходное имя уже начинается с того же timestamp-префикса, повторно его
    не добавляем — имя совпадает по времени с timestamp входного файла.
    """
    stem = source_name
    lowered = source_name.lower()
    for ext in AUDIO_EXTENSIONS:
        if lowered.endswith(ext):
            stem = source_name[: len(source_name) - len(ext)]
            break
    prefix = timestamp.strftime("%Y-%m-%d_%H%M%S")
    if stem.startswith(prefix):
        return f"{stem}.md"
    return f"{prefix}-{stem}.md"


def format_duration(seconds: float) -> str:
    """Длительность в виде `ЧЧ:ММ:СС`."""
    total = max(0, int(round(seconds)))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def render_note(
    *,
    text: str,
    language: str,
    duration: float,
    model: str,
    recorded_at: datetime,
) -> str:
    """Черновая заметка: frontmatter + текст транскрипта."""
    tags = ", ".join(TAGS)
    lines = [
        "---",
        f"дата: {recorded_at.strftime('%Y-%m-%d %H:%M:%S')}",
        f"длительность: {format_duration(duration)}",
        f"модель: {model}",
        f"язык: {language}",
        f"теги: [{tags}]",
        "---",
        "",
        "# Встреча (черновик транскрипта)",
        "",
        text.strip(),
        "",
    ]
    return "\n".join(lines)
