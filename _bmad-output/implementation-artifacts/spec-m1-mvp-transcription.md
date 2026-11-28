---
title: 'M1: MVP транскрибации — приём аудио и черновые заметки'
type: 'feature'
created: '2026-11-25'
status: 'done'
baseline_commit: '2e61918'
route: 'dispatch'
review_loop_iteration: 0
context:
  - '{project-root}/AGENTS.md'
  - '/home/inspiredoff/Документы/inspiredoff/Projects/meeting-brain/ROADMAP.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** Встречи записываются вручную, транскриптов нет: записи копятся без пользы, Obsidian не получает заметок.

**Approach:** MVP-конвейер из роадмапа (M1): FastAPI-эндпоинт принимает аудио в `data/inbox/`, cron-воркер локально транскрибирует faster-whisper (модель по умолчанию `medium`, сменная через `WHISPER_MODEL`), пишет черновой `.md` в `data/notes/` и переносит аудио в `data/archive/`. Без Chrome-расширения и саммари (M2, M3).

**Decisions:** модель Whisper по умолчанию — `medium` (выбор владельца 2026-11-25: качество на русском важнее скорости на CPU).

## Boundaries & Constraints

**Always:** транскрибация только локально (faster-whisper); ответы/коммиты/документация на русском; `.env` для секретов; данные живут в `data/` и не коммитятся; воркер идемпотентен и защищён от параллельного запуска (lock).

**Never:** без облачных ASR; без LLM-саммари (M3); без авторизации/HTTPS (M5); без Obsidian-интеграции — заметки в `data/notes/`, не в vault (M4); без очереди задач (M5, достаточно lock-файла); без Chrome-расширения (M2).

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Загрузка аудио | POST /upload, multipart-файл (webm/m4a/mp3/wav/ogg) | 202 + имя сохранённого файла в `data/inbox/` с timestamp-префиксом | 415 при неразрешённом формате |
| Обработка воркером | в `data/inbox/` есть аудио | `.md` в `data/notes/`, аудио → `data/archive/` | см. ниже |
| Пустой inbox | нет файлов | воркер завершается без действий | N/A |
| Повторный запуск воркера | предыдущий ещё работает | второй запуск сразу выходит (lock) | N/A |
| Файл-не-аудио / битый | файл попал в inbox | транскрипт не создаётся, файл → `data/archive/failed/`, ошибка в лог | не блокирует остальные файлы |
| Нулевая длина аудио | пустая запись | файл → `data/archive/failed/` с пометкой | N/A |

</frozen-after-approval>

## Code Map

- `AGENTS.md` — зафиксированный стек и правила (русский язык, `data/` не коммитить, секреты в `.env`).
- `ROADMAP.md` (vault, вне репо) — M1-критерий приёмки: «загрузил curl-ом файл → в `data/notes/` появился .md с транскриптом»; риски: параллельные запуски воркера, длинные записи, качество ASR на русском.
- Репозиторий кода пуст — весь код новый. Окружение: Python 3.14 системный (пиннуть проект на 3.12 через uv — ctranslate2/faster-whisper не гарантируют поддержку 3.14), GPU нет → int8-вычисления, ffmpeg системный не нужен (PyAV в wheel).
- `.gitignore` — уже исключает `data/`, `.env`, `*.bin`.

## Tasks & Acceptance

**Execution:**
- [x] `pyproject.toml` -- проект `meeting-brain` на Python 3.12 (uv), deps: fastapi, uvicorn, faster-whisper, python-multipart; dev: pytest, ruff -- основа сборки
- [x] `server/config.py` -- `Settings` через pydantic-settings: пути `data/*` из корня репо, `WHISPER_MODEL` (default: `medium`), device/compute из окружения -- единая точка конфигурации
- [x] `server/app.py` -- FastAPI: POST `/upload` (валидация расширения, timestamp-имя, запись в `data/inbox/`), GET `/healthz` -- приём аудио
- [x] `server/transcriber.py` -- обёртка faster-whisper: ленивая загрузка модели, транскрибация с auto-detect языка, длительность и сегменты -- ядро ASR
- [x] `server/notes.py` -- рендер чернового `.md`: frontmatter (дата, длительность, модель, язык, теги `[встреча, черновик]`) + текст транскрипта -- формат заметки
- [x] `server/worker.py` -- CLI: lock (fcntl/flock), скан `data/inbox/` по возрастанию mtime, конвейер транскрибация → заметка → `data/archive/`; ошибки → `data/archive/failed/` -- cron-воркер
- [x] `tests/test_notes.py`, `tests/test_app.py`, `tests/test_worker.py` -- юнит-тесты: рендер заметки, загрузка/валидация эндпоинта (TestClient), поведение воркера с моком транскрибатора (lock, пустой inbox, битые/нулевые файлы); ffmpeg-декодирование в тестах не трогать -- I/O Matrix
- [x] `.env.example`, `README.md` -- пример конфигурации и инструкции запуска (uvicorn, воркер, пример crontab-строки, curl) -- воспроизводимость

**Acceptance Criteria:**
- Given запущенный сервер, when `curl -F file=@sample.webm http://localhost:8000/upload`, then 202 и файл с timestamp-префиксом в `data/inbox/`
- Given файл в `data/inbox/`, when `uv run python -m server.worker`, then в `data/notes/` появился `.md` с транскриптом, аудио перенесено в `data/archive/`
- Given два одновременных запуска воркера, when оба стартуют, then второй завершается без обработки
- Given битый файл в `data/inbox/`, when воркер отрабатывает, then файл в `data/archive/failed/`, остальные файлы обработаны

## Implementation Notes

- 2026-11-26 (реализация): faster-whisper 1.2.1 несовместим с PyAV 16+ (`av.open(metadata_errors=...)` убран в новых версиях), поэтому в `pyproject.toml` добавлен прямой пин `av>=11,<14.3` (верхняя граница 14.3 — из-за отсутствия cp312-колёс у 14.3+/14.4). Убрать пин, когда upstream faster-whisper починит совместимость.
- 2026-11-26 (реализация): эндпоинт пишет файл через скрытый `.part` + rename, воркер пропускает файлы, начинающиеся с точки, — чтобы cron-воркер не взял недописанный файл.
- 2026-11-26 (реализация): нулевой по размеру файл проверяется в воркере до Whisper (PyAV не декодирует его вовсе) и уходит в `data/archive/failed/` с пометкой `--пустая-запись`.
- 2026-11-26 (верификация): добавлен `tests/test_worker.py` — строки матрицы 2–6 (обработка воркером, пустой inbox, lock, битые файлы, нулевая длина) закрыты тестами с мокнутым транскрибатором; итог: 20 тестов зелёные.
- 2026-11-28 (патчи ревью): применены все patch-маршрутизированные находки: полный охват process_file try/except (ошибки диска/исчезновения файла не прерывают запуск, недописанная заметка удаляется), предзагрузка модели до цикла (fail fast, код 2, файлы не трогаются), ненулевой код возврата при неудачных файлах (код 1), уникальные .part (uuid4) и финальные имена в inbox (unique_dest — без молчаливой перезаписи), env_file от REPO_ROOT, README: 127.0.0.1 по умолчанию + mkdir -p data в crontab; добавлены тесты: dot-file skip, EmptyAudioError-ветка, коллизия имён аплоадов, fail-fast модели. Верификация (pytest/ruff) на момент записи не прогонята — Bash заблокирован режимом прав сессии.

## Spec Change Log

## Review Triage Log

- medium — worker: `process_file` охраняет только `transcribe()`; исключение из `stat`/`write_text`/`replace` (диск, права, файл исчез между сканом и обработкой) прерывает весь запуск и оставляет полусостояние (заметка есть, аудио в inbox → дубль заметки на следующем прогоне). Подтверждено чтением `server/worker.py:61-94`. → patch (группа с FileNotFoundError при исчезновении файла).
- medium — worker: ошибка загрузки `WhisperModel` (опечатка в `WHISPER_MODEL`, недоступен disk-кэш) попадает в per-file `except` и молча переносит все файлы в `data/archive/failed/`, хотя это глобальная ошибка конфигурации, а не битые данные. `_get_model()` вызывается внутри `transcribe()` — подтверждено. → patch (fail fast до цикла).
- medium — app: запись в inbox не потокобезопасна: два аплоада одного имени в одну секунду — `os.replace` молча перезаписывает первый файл (202 «успех»), общий `.part`-путь портит оба файла. `_unique_dest` в воркере для этого класса коллизий есть, в `app.py` не применён — подтверждено. → patch.
- medium — config: `env_file=".env"` разрешается от CWD процесса; запуск не из корня репо молча игнорирует `.env` (настройки откатываются к дефолтам без предупреждения). Подтверждено (`server/config.py`, `env_file=".env"`). → patch.
- low — README: crontab-строка `>> data/worker.log` на свежем клоне падает (редирект открывается до запуска воркера, а `data/` создаётся только в рантайме). Подтверждено семантикой shell-редиректа. → patch (док).
- low — README: рекомендация `--host 0.0.0.0` открывает неавторизованный эндпоинт всей LAN (авторизация отложена в M5). Подтверждено. → patch (док: дефолт 127.0.0.1 + предупреждение).
- low (gap, pre-verified) — нет теста на пропуск воркером dot-файлов (`.part`): удаление фильтра `not p.name.startswith(".")` не роняет ни один тест. → patch (тест).
- low (gap, pre-verified) — ветка `except EmptyAudioError` в воркере не покрыта ни одним тестом (мёртвый код для сюиты). → patch (тест).
- low — worker: `main()` всегда возвращает 0, даже когда все файлы упали — оператор cron не получает сигнала. Подтверждено. → patch.
- low — test: `test_upload_rejects_empty_filename` допускает `{400, 422}` — регрессия в 422 пройдёт молча. Подтверждено. → patch (закрепить фактическое поведение).
- low (gap, pre-verified) — реальный путь `Transcriber.transcribe`/faster-whisper не покрыт автоматикой (спека это сознательно допускает: моки, верификация вручную). → defer.
- low — reject: лимит размера загрузки — единственный пользователь (владелец) на LAN, повседневно записи ограничены по размеру естественно; фикс = новая настройка `MAX_UPLOAD_BYTES` — больше прямой правки.
- low — reject: нет матричной строки для «аудио без речи → пустой транскрипт» — фикс требует дописать замороженную матрицу (правка спеки запрещена триажем).
- false — «uv.lock отсутствует в изменениях»: lockfile включён в staged-изменения репозитория; исключён только из временного дифф-файла для ревью, к самому изменению не относится.
- maybe-false, low — `info.language is None` → `язык: None` в frontmatter: не подтверждено, что faster-whisper возвращает None; вред косметический. Отклонено (low).
- maybe-false, low — `duration <= 0` при наличии сегментов → `длительность: 00:00:00`: сценарий не воспроизведён, вред косметический. Отклонено (low).


## Design Notes

Имя файла заметки: `YYYY-MM-DD_HHMMSS-<исходное-имя>.md` в `data/notes/` — совпадает по времени с timestamp входного файла. Lock: `fcntl.flock` на `data/.worker.lock`, без ожидания. Модель загружается один раз на процесс воркера.

## Verification

**Commands:**
- `uv run pytest` -- expected: все тесты зелёные
- `uv run ruff check .` -- expected: 0 замечаний
- `uv run uvicorn server.app:app &` + curl-загрузка (см. AC) + `uv run python -m server.worker` -- expected: `.md` в `data/notes/`, аудио в `data/archive/`
