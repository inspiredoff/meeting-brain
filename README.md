# meeting-brain

Конвейер обработки записей встреч: приём аудио на сервере, локальная транскрибация
(faster-whisper) и черновые заметки `.md`. Этап M1 из дорожной карты — MVP
транскрибации без Chrome-расширения и саммари.

```
data/inbox/  →  cron-воркер: faster-whisper  →  data/notes/*.md
   (аудио)                                    →  data/archive/ (аудио)
                                              →  data/archive/failed/ (битые файлы)
```

## Требования

- [uv](https://docs.astral.sh/uv/) (скачает Python 3.12 сам, системный 3.14 не подходит
  для ctranslate2/faster-whisper);
- ffmpeg системный не нужен — декодирование через PyAV из wheel.

## Установка

```bash
uv sync                # окружение + зависимости (dev: pytest, ruff)
cp .env.example .env   # при необходимости поменяйте WHISPER_MODEL и т.д.
```

## Запуск

Сервер приёма аудио (endpoint только кладёт файл в `data/inbox/`, обработку не делает):

```bash
uv run uvicorn server.app:app --host 127.0.0.1 --port 8000
```

> Эндпоинт пока без авторизации и HTTPS (это этап M5). Держите `127.0.0.1`;
> `--host 0.0.0.0` открывает неограниченную загрузку файлов всей локальной сети.

Cron-воркер (транскрибация → заметка → архив):

```bash
uv run python -m server.worker
```

Пример crontab-строки (каждые 15 минут; lock защищает от параллельных запусков;
`mkdir -p data` нужен до редиректа — shell открывает лог-файл до старта воркера,
а `data/` на свежем клоне ещё нет):

```cron
*/15 * * * * cd /path/to/meeting-brain && mkdir -p data && /path/to/uv run python -m server.worker >> data/worker.log 2>&1
```

## Проверка (M1-критерий приёмки)

```bash
curl -F file=@sample.webm http://localhost:8000/upload
# → 202, файл с timestamp-префиксом появился в data/inbox/

uv run python -m server.worker
# → в data/notes/ появился .md с транскриптом, аудио перенесено в data/archive/
```

Эндпоинты:

- `POST /upload` — multipart-файл `file`, допустимы webm/m4a/mp3/wav/ogg;
  иначе 415. Ответ: 202 и имя сохранённого файла.
- `GET /healthz` — проверка живости.

## Разработка

```bash
uv run pytest          # тесты
uv run ruff check .    # линт
```

## Структура

```
server/        # FastAPI-сервер, транскрибатор, рендер заметок, cron-воркер
tests/         # pytest
data/          # inbox/ notes/ archive/ — приватные данные, НЕ в git
```

Конфигурация — переменные окружения (см. `.env.example`): `WHISPER_MODEL`
(по умолчанию `medium`), `WHISPER_DEVICE`, `WHISPER_COMPUTE_TYPE`, `DATA_DIR`.
