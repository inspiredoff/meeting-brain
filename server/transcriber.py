"""Обёртка faster-whisper: ленивая загрузка модели и транскрибация.

Модель загружается один раз на процесс (лениво, при первом обращении).
Транскрибация всегда локальная — облачные ASR запрещены спекой.
"""

from dataclasses import dataclass
from pathlib import Path

from faster_whisper import WhisperModel

from server.config import Settings


class EmptyAudioError(Exception):
    """Аудио нулевой длительности (пустая запись)."""


@dataclass(frozen=True)
class Segment:
    start: float
    end: float
    text: str


@dataclass(frozen=True)
class TranscriptionResult:
    duration: float  # секунды
    language: str
    text: str
    segments: list[Segment]


class Transcriber:
    """Ядро ASR: держит модель и умеет транскрибировать файлы."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._model: WhisperModel | None = None

    @property
    def model_name(self) -> str:
        return self._settings.whisper_model

    def _get_model(self) -> WhisperModel:
        if self._model is None:
            self._model = WhisperModel(
                self._settings.whisper_model,
                device=self._settings.whisper_device,
                compute_type=self._settings.whisper_compute_type,
            )
        return self._model

    def ensure_model(self) -> None:
        """Загрузить модель заранее — fail fast до обработки файлов воркером."""
        self._get_model()

    def transcribe(self, audio_path: Path) -> TranscriptionResult:
        """Транскрибировать файл: язык определяется автоматически."""
        segments_iter, info = self._get_model().transcribe(
            str(audio_path),
            language=None,  # auto-detect
        )
        segments = [
            Segment(start=seg.start, end=seg.end, text=seg.text)
            for seg in segments_iter
        ]
        duration = float(info.duration)
        if duration <= 0.0 and not segments:
            raise EmptyAudioError(f"нулевая длительность: {audio_path.name}")
        text = "".join(seg.text for seg in segments).strip()
        return TranscriptionResult(
            duration=duration,
            language=str(info.language),
            text=text,
            segments=segments,
        )
