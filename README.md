# LLM Summarizer Service

[![CI](https://github.com/KAVRUS-engineer/llm-summarizer-service/actions/workflows/ci.yml/badge.svg)](https://github.com/KAVRUS-engineer/llm-summarizer-service/actions/workflows/ci.yml)

Production-like сервис суммаризации текста на базе LLM (GigaChat от developers.sber.ru) с разделением слоёв,
обработкой ошибок, fallback-режимом, кешем, структурированным логированием и CI.

## Сценарий

Пользователь отправляет текст (до 10 000 символов), сервис возвращает краткое резюме (1-10 предложений).
Взаимодействие — HTTP API на FastAPI.

## Архитектура

```
Request -> api/routes.py (валидация, коды ответов)
        -> services/pipeline.py (бизнес-логика: кеш -> LLM -> пост-обработка -> fallback)
        -> llm/prompt.py (system + user промпт)
        -> llm/client.py (вызов модели: GigaChat или Mock, таймауты, ретраи)
        -> postprocessing/cleaner.py (очистка ответа, экстрактивный fallback)
        -> cache/simple_cache.py (кеш с TTL)
```

- Ошибки разделены: валидация (422), недоступность модели (fallback, 200 + `source: "fallback"`), внутренняя ошибка (500).
- Все настройки — через переменные окружения (`APP_*`), профили dev/prod. Провайдер `mock` позволяет работать без ключа.
- Логи — структурированный JSON с уровнями INFO/ERROR и полями `request_id`, `duration_ms`, `cache` и т.д.

## Запуск

Linux/macOS:

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env                                 # при необходимости заполните APP_LLM_API_KEY
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Windows (PowerShell):

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env                               # при необходимости заполните APP_LLM_API_KEY
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Запуск в prod-режиме (по умолчанию провайдер gigachat):

Linux/macOS:

```bash
APP_ENV=prod uvicorn app.main:app --port 8000
```

Windows (PowerShell):

```powershell
$env:APP_ENV = "prod"
uvicorn app.main:app --port 8000
```

## Примеры запросов

Успешный запрос:

```bash
curl -X POST http://localhost:8000/api/v1/summarize \
  -H "Content-Type: application/json" \
  -d '{"text": "Длинный текст новости...", "max_sentences": 3}'
```

Ответ:

```json
{"summary": "Краткое резюме текста.", "source": "model", "cached": false, "model": "GigaChat"}
```

Повторный запрос того же текста:

```json
{"summary": "Краткое резюме текста.", "source": "model", "cached": true, "model": "GigaChat"}
```

Ошибка валидации (пустой или слишком короткий текст) — HTTP 422:

```json
{"detail": [{"loc": ["body", "text"], "msg": "String should have at least 10 characters", ...}]}
```

Fallback при недоступности модели — HTTP 200, `source: "fallback"` (возвращается экстрактивное резюме):

```json
{"summary": "Первые предложения исходного текста.", "source": "fallback", "cached": false, "model": null}
```

## Переменные окружения

| Переменная | По умолчанию | Описание |
|---|---|---|
| APP_ENV | dev | Профиль: dev (mock-модель) / prod (gigachat) |
| APP_HOST / APP_PORT | 0.0.0.0 / 8000 | Адрес и порт сервиса |
| APP_LOG_LEVEL | INFO | Уровень логирования |
| APP_LLM_PROVIDER | mock | Провайдер: mock или gigachat |
| APP_LLM_BASE_URL | https://gigachat.devices.sberbank.ru/api/v1 | Базовый URL GigaChat API |
| APP_LLM_AUTH_URL | https://ngw.devices.sberbank.ru:9443/api/v2/oauth | URL OAuth-эндпоинта |
| APP_LLM_API_KEY | — | Ключ GigaChat (никогда не хранится в репозитории) |
| APP_LLM_MODEL | GigaChat | Имя модели |
| APP_LLM_TIMEOUT | 30 | Таймаут запроса к модели, сек |
| APP_LLM_MAX_RETRIES | 2 | Число повторов при сетевых ошибках |
| APP_LLM_VERIFY_SSL | true | Проверка TLS-сертификата при вызовах GigaChat |
| APP_CACHE_ENABLED / APP_CACHE_TTL | true / 300 | Кеш и время жизни записей, сек |
| APP_MAX_TEXT_LEN | 10000 | Максимальная длина входного текста |

## Тесты и CI

```bash
ruff check .
pytest -q
```

CI (`.github/workflows/ci.yml`) устанавливает зависимости, запускает ruff и pytest на каждый push и PR.

## Безопасность

- Ключ LLM задаётся только через `APP_LLM_API_KEY` в `.env`.
- `.env` в `.gitignore`, в репозитории лежит только шаблон `.env.example`.
- Сертификаты GigaChat выпущены российским УЦ Минцифры, которого нет в стандартном хранилище доверия Python.
  Без дополнительных настроек вызовы к API падают с ошибкой `certificate verify failed`, и сервис уходит в fallback.
  Для локальной разработки допускается `APP_LLM_VERIFY_SSL=false`.
  Для продакшна: установите сертификаты российского УЦ в системное хранилище доверия (либо укажите свой CA-бандл)
  и держите `APP_LLM_VERIFY_SSL=true` — отключённая проверка в prod недопустима.
