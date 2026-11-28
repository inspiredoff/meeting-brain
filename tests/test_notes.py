"""Юнит-тесты рендера черновой заметки (I/O Matrix: формат заметки)."""

from datetime import datetime

from server.notes import (
    format_duration,
    note_filename,
    note_timestamp_from_name,
    render_note,
)

TS = datetime(2026, 11, 25, 14, 30, 12)


def test_note_filename_from_timestamped_source() -> None:
    assert note_filename("2026-11-25_143012-встреча.webm", TS) == (
        "2026-11-25_143012-встреча.md"
    )


def test_note_filename_strips_audio_extension() -> None:
    for ext in ("webm", "m4a", "mp3", "wav", "ogg"):
        assert note_filename(f"rec.{ext}", TS) == "2026-11-25_143012-rec.md"


def test_note_filename_keeps_other_suffixes() -> None:
    assert note_filename("rec.tar.gz", TS) == "2026-11-25_143012-rec.tar.gz.md"


def test_note_timestamp_parsed_from_name() -> None:
    assert note_timestamp_from_name("2026-11-25_143012-rec.webm", TS) == TS


def test_note_timestamp_fallback_to_mtime() -> None:
    fallback = datetime(2026, 1, 2, 3, 4, 5)
    assert note_timestamp_from_name("rec.webm", fallback) == fallback


def test_format_duration() -> None:
    assert format_duration(0) == "00:00:00"
    assert format_duration(3661) == "01:01:01"


def test_render_note_frontmatter_and_text() -> None:
    note = render_note(
        text="Привет, обсудим релиз.",
        language="ru",
        duration=2 * 3600 + 5 * 60 + 9,
        model="medium",
        recorded_at=TS,
    )
    assert note.startswith("---\n")
    assert "дата: 2026-11-25 14:30:12" in note
    assert "длительность: 02:05:09" in note
    assert "модель: medium" in note
    assert "язык: ru" in note
    assert "теги: [встреча, черновик]" in note
    assert "Привет, обсудим релиз." in note
    # frontmatter закрывается, транскрипт идёт после него
    assert note.index("Привет") > note.index("теги")


def test_render_note_trims_transcript() -> None:
    note = render_note(
        text="  текст  ",
        language="ru",
        duration=10,
        model="small",
        recorded_at=TS,
    )
    assert "  текст" not in note
