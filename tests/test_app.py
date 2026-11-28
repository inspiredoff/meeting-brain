"""Юнит-тесты эндпоинта приёма аудио (I/O Matrix: загрузка и валидация).

Декодирование аудио (ffmpeg/PyAV) в этих тестах не трогаем — только API.
"""

import re

from fastapi.testclient import TestClient

from server.app import app
from server.config import get_settings

TIMESTAMPED = re.compile(r"^\d{4}-\d{2}-\d{2}_\d{6}-")


def test_healthz() -> None:
    client = TestClient(app)
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_upload_saves_file_with_timestamp_prefix(isolated_data_dir: str) -> None:
    client = TestClient(app)
    response = client.post(
        "/upload",
        files={"file": ("sample.webm", b"\x1a\x45\xdf\xa3-fake-webm", "audio/webm")},
    )
    assert response.status_code == 202
    filename = response.json()["filename"]
    assert TIMESTAMPED.match(filename)
    assert filename.endswith("sample.webm")

    saved = list((get_settings().inbox_dir).glob("*sample.webm"))
    assert len(saved) == 1
    assert saved[0].name == filename
    # временный .part-файл не остался
    assert not list(get_settings().inbox_dir.glob(".*"))


def test_upload_rejects_disallowed_extension(isolated_data_dir: str) -> None:
    client = TestClient(app)
    response = client.post(
        "/upload",
        files={"file": ("notes.txt", "не аудио".encode(), "text/plain")},
    )
    assert response.status_code == 415
    settings = get_settings()
    settings.ensure_dirs()
    assert not any(settings.inbox_dir.iterdir())


def test_upload_rejects_empty_filename(isolated_data_dir: str) -> None:
    client = TestClient(app)
    response = client.post("/upload", files={"file": ("", b"bytes", "audio/webm")})
    # httpx опускает пустое имя -> FastAPI отдаёт 422 (валидация обязательного поля)
    assert response.status_code == 422


def test_upload_same_name_same_second_no_overwrite(isolated_data_dir: str) -> None:
    client = TestClient(app)
    first = client.post(
        "/upload", files={"file": ("meeting.webm", b"first", "audio/webm")}
    )
    second = client.post(
        "/upload", files={"file": ("meeting.webm", b"second", "audio/webm")}
    )
    assert first.status_code == 202
    assert second.status_code == 202
    inbox = get_settings().inbox_dir
    # обе записи на диске с сохранённым содержимым (коллизия имён → суффикс -1)
    assert (inbox / first.json()["filename"]).read_bytes() == b"first"
    assert (inbox / second.json()["filename"]).read_bytes() == b"second"
    assert len(list(inbox.iterdir())) == 2


def test_upload_flattens_path_in_filename(isolated_data_dir: str) -> None:
    client = TestClient(app)
    response = client.post(
        "/upload",
        files={"file": ("../../evil.webm", b"bytes", "audio/webm")},
    )
    assert response.status_code == 202
    filename = response.json()["filename"]
    assert "/" not in filename and ".." not in filename
    assert (get_settings().inbox_dir / filename).exists()
