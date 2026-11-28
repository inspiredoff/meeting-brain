"""Юнит-тесты воркера (I/O Matrix: обработка, lock, пустой inbox, битые файлы).

Транскрибацию мокаем — декодирование аудио (ffmpeg/PyAV) в юнит-тестах не
трогаем, как требует спека.
"""

from pathlib import Path

import server.worker as worker
from server.config import get_settings
from server.transcriber import EmptyAudioError, Segment, TranscriptionResult
from server.worker import acquire_lock, main, move_to_failed, process_file


def _result(text: str = "Привет, обсудим релиз.", duration: float = 3.0) -> TranscriptionResult:
    return TranscriptionResult(
        duration=duration,
        language="ru",
        text=text,
        segments=[Segment(start=0.0, end=duration, text=text)],
    )


class FakeTranscriber:
    """Замена Transcriber: возвращает готовый результат без Whisper."""

    def __init__(self, settings=None, *, result=None, error=None):
        self.model_name = "tiny"
        self._result = result or _result()
        self._error = error

    def ensure_model(self) -> None:
        """Модель «загружена» — реальный Whisper в тестах не трогаем."""

    def transcribe(self, audio_path: Path) -> TranscriptionResult:
        if self._error is not None:
            raise self._error
        return self._result


def _put(settings, name: str, content: bytes = b"fake-audio") -> Path:
    settings.ensure_dirs()
    path = settings.inbox_dir / name
    path.write_bytes(content)
    return path


def test_lock_is_exclusive(isolated_data_dir: str) -> None:
    settings = get_settings()
    first = acquire_lock(settings.lock_path)
    assert first is not None
    assert acquire_lock(settings.lock_path) is None  # второй запуск сразу выходит
    first.close()
    assert acquire_lock(settings.lock_path) is not None  # после снятия — берётся


def test_empty_inbox_exits_without_action(isolated_data_dir: str) -> None:
    settings = get_settings()
    settings.ensure_dirs()
    assert main() == 0
    assert list(settings.notes_dir.iterdir()) == []


def test_worker_processes_file_to_note_and_archive(isolated_data_dir: str, monkeypatch) -> None:
    settings = get_settings()
    _put(settings, "2026-11-25_143012-встреча.webm")
    monkeypatch.setattr(worker, "Transcriber", lambda s: FakeTranscriber(s))
    assert main() == 0
    assert list(settings.inbox_dir.iterdir()) == []
    notes = list(settings.notes_dir.glob("2026-11-25_143012-встреча.md"))
    assert len(notes) == 1
    assert "Привет, обсудим релиз." in notes[0].read_text(encoding="utf-8")
    assert list(settings.archive_dir.glob("2026-11-25_143012-встреча.webm"))


def test_second_worker_run_exits_while_first_holds_lock(
    isolated_data_dir: str, monkeypatch
) -> None:
    settings = get_settings()
    _put(settings, "2026-11-25_143000-встреча.webm")
    monkeypatch.setattr(
        worker, "Transcriber", lambda s: FakeTranscriber(s, error=AssertionError("не должно быть"))
    )
    lock = acquire_lock(settings.lock_path)
    assert lock is not None
    try:
        assert main() == 0  # второй запуск: сразу вышел, транскрибатор не звался
        assert list(settings.inbox_dir.iterdir())  # файл остался нетронутым
        assert list(settings.notes_dir.iterdir()) == []
    finally:
        lock.close()


def test_broken_file_goes_to_failed_others_processed(isolated_data_dir: str, monkeypatch) -> None:
    settings = get_settings()
    _put(settings, "2026-11-25_143000-битый.webm", content=b"not-audio")
    _put(settings, "2026-11-25_143001-хороший.webm")

    calls = []

    def fake_transcribe(self, audio_path: Path) -> TranscriptionResult:
        calls.append(audio_path.name)
        if "битый" in audio_path.name:
            raise ValueError("декодирование не удалось")
        return _result()

    monkeypatch.setattr(worker.Transcriber, "ensure_model", lambda self: None)
    monkeypatch.setattr(worker.Transcriber, "transcribe", fake_transcribe)
    assert main() == 1  # один файл упал — ненулевой код возврата

    # битый — в failed/, хороший — обработан, порядок (mtime) сохранён
    assert len(calls) == 2
    assert list(settings.failed_dir.glob("*битый.webm"))
    assert list(settings.notes_dir.glob("2026-11-25_143001-хороший.md"))
    assert list(settings.archive_dir.glob("2026-11-25_143001-хороший.webm"))
    assert list(settings.inbox_dir.iterdir()) == []


def test_model_load_failure_leaves_files_untouched(isolated_data_dir: str, monkeypatch) -> None:
    settings = get_settings()
    _put(settings, "2026-11-25_143000-встреча.webm")

    def broken_load(self) -> None:
        raise RuntimeError("не удалось загрузить модель WHISPER_MODEL=meduim")

    monkeypatch.setattr(worker.Transcriber, "ensure_model", broken_load)
    assert main() == 2  # fail fast, файлы не расставлены по failed/
    assert list(settings.inbox_dir.iterdir())  # файл остался в inbox
    assert not any(settings.failed_dir.iterdir())
    assert list(settings.notes_dir.iterdir()) == []


def test_worker_skips_dot_part_files(isolated_data_dir: str, monkeypatch) -> None:
    settings = get_settings()
    # недописанный аплоад (упавший во время POST /upload) не должен попасть в Whisper
    part = _put(settings, ".2026-11-25_143012-встреча.webm.part")
    _put(settings, "2026-11-25_143013-встреча.webm")
    monkeypatch.setattr(worker, "Transcriber", lambda s: FakeTranscriber(s))
    assert main() == 0

    assert part.exists()  # .part-файл нетронут
    assert part.read_bytes() == b"fake-audio"
    assert list(settings.notes_dir.glob("2026-11-25_143013-встреча.md"))
    assert list(settings.archive_dir.glob("2026-11-25_143013-встреча.webm"))


def test_empty_audio_error_marks_and_fails(isolated_data_dir: str) -> None:
    settings = get_settings()
    path = _put(settings, "2026-11-25_143002-пустая.webm")
    transcriber = FakeTranscriber(error=EmptyAudioError("нулевая длительность"))
    assert process_file(settings, transcriber, path) is False
    # декодируемая, но пустая запись → failed/ с пометкой (отдельно от битых)
    failed = list(settings.failed_dir.glob("*--пустая-запись.webm"))
    assert len(failed) == 1
    assert not list(settings.notes_dir.iterdir())


def test_zero_size_file_marked_and_failed(isolated_data_dir: str) -> None:
    settings = get_settings()
    path = _put(settings, "2026-11-25_143002-пустая.webm", content=b"")
    transcriber = FakeTranscriber(error=AssertionError("Whisper не должен вызываться"))
    assert process_file(settings, transcriber, path) is False
    failed = list(settings.failed_dir.glob("*пустая-запись.webm"))
    assert len(failed) == 1
    assert not list(settings.notes_dir.iterdir())


def test_move_to_failed_adds_unique_suffix(isolated_data_dir: str) -> None:
    settings = get_settings()
    first = _put(settings, "a.webm")
    second = _put(settings, "b.webm")
    move_to_failed(settings, first, mark="пустая-запись")
    dest = move_to_failed(settings, second)
    assert dest.name == "b.webm"
    # имя с пометкой не конфликтует с обычным
    assert list(settings.failed_dir.glob("*--пустая-запись.webm"))
