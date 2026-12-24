# LLM Summarizer Service

[![CI](https://github.com/KAVRUS-engineer/llm-summarizer-service/actions/workflows/ci.yml/badge.svg)](https://github.com/KAVRUS-engineer/llm-summarizer-service/actions/workflows/ci.yml)

Production-like сервис суммаризации текста на базе LLM (GigaChat от developers.sber.ru) с разделением слоёв, обработкой ошибок, fallback-режимом, кешем, структурированным логированием, rate limiting, CI и Docker-контейнеризацией.

**Статус CI:** ✅ Все тесты проходят (27/27), линтеры (ruff, mypy) чистые, образ собирается.

---

## Сценарий

Пользователь отправляет текст (до 10 000 символов), сервис возвращает краткое резюме (1–10 предложений, по умолчанию 3). Взаимодействие — HTTP API на FastAPI.

Ключевые возможности:

- **Fallback при отказе модели**: если LLM недоступна, сервис вернёт экстрактивное резюме из первых предложений текста (HTTP 200).
- **Кеширование**: ответы хранятся в TTL-кеше (по умолчанию 5 минут).
- **Rate limiting**: защита от перегрузки (лимит 5 запросов в минуту с одного IP).
- **Метрики**: встроенные Prometheus-метрики (`/metrics`) для мониторинга запросов и ошибок.
- **Структурированные логи**: JSON-логи с `request_id`, `duration_ms`, флагами попадания в кеш и источником ответа.

## Архитектура

```
Request -> api/routes.py (валидация, коды ответов, rate limit middleware)
        -> services/pipeline.py (бизнес-логика: кеш -> LLM -> пост-обработка -> fallback)
        -> llm/prompt.py (system + user промпт)
        -> llm/client.py (вызов модели: GigaChat или Mock, таймауты, ретраи)
        -> postprocessing/cleaner.py (очистка ответа, экстрактивный fallback)
        -> cache/simple_cache.py (кеш с TTL и LRU-вытеснением)
        -> metrics.py (Prometheus-экспортер)
```

- Ошибки разделены: валидация (422), превышение лимита (429), недоступность модели (fallback, 200 + `source: "fallback"`), внутренняя ошибка (500).
- Все настройки — через переменные окружения (`APP_*`), профили dev/prod. Провайдер `mock` позволяет работать без ключа.
- Логи — структурированный JSON с уровнями INFO/ERROR и полями `request_id`, `duration_ms`, `cache` и т.д.

## Запуск

### Подготовка окружения

Linux/macOS:

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env                                 # при необходимости заполните APP_LLM_API_KEY
python -m app.main
```

Windows (PowerShell):

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env                               # при необходимости заполните APP_LLM_API_KEY
python -m app.main
```

Хост и порт берутся из `APP_HOST`/`APP_PORT` (по умолчанию `0.0.0.0` и `8000`) — меняйте их в `.env`, не в команде запуска.

Для разработки и запуска тестов дополнительно ставится dev-набор:

```bash
pip install -r requirements-dev.txt
```

(он включает прод-зависимости плюс pytest, ruff и mypy).

Запуск в prod-режиме (по умолчанию провайдер gigachat):

Linux/macOS:

```bash
APP_ENV=prod python -m app.main
```

Windows (PowerShell):

```powershell
$env:APP_ENV = "prod"
python -m app.main
```

## Запуск в Docker

Образ собирается в два этапа (multi-stage build): на первом ставятся зависимости в виртуальное окружение, на втором в финальный образ попадают только готовое окружение и код. Контейнер работает от непривилегированного пользователя `appuser` (не root), содержит healthcheck по `GET /health` и не включает секреты: `.env` исключён из контекста сборки через `.dockerignore`.

Сборка и запуск (из корня проекта):

```bash
docker build -t llm-summarizer .
docker run --rm -p 8000:8000 --env-file .env llm-summarizer
```

Или через docker compose:

```bash
docker compose up --build      # запустить (флаг -d — в фоне)
docker compose down            # остановить
```

Проверка после старта:

```bash
curl http://localhost:8000/health   # {"status":"ok"}
```

Все настройки передаются через переменные окружения: `--env-file .env` (или `env_file` в compose) подхватывает те же `APP_*`, что и при локальном запуске. Для быстрой проверки контейнера без ключа GigaChat запустите с mock-провайдером:

```bash
docker run --rm -p 8000:8000 -e APP_ENV=dev -e APP_LLM_PROVIDER=mock llm-summarizer
```

Примечание: если Docker Hub недоступен или скачивание образов прерывается по таймауту, добавьте зеркала в настройки Docker Engine (`registry-mirrors` в `daemon.json`) — например, `https://dockerhub.timeweb.cloud` и `https://mirror.gcr.io` — и перезапустите Docker.

## API

### POST /api/v1/summarize

Успешный запрос:

```bash
curl -X POST http://localhost:8000/api/v1/summarize \
  -H "Content-Type: application/json" \
  -d '{"text": "Длинный текст новости...", "max_sentences": 3}'
```

Ответ:

```json
{
  "summary": "Краткое резюме текста.",
  "source": "model",
  "cached": false,
  "model": "GigaChat"
}
```

Повторный запрос того же текста:

```json
{
  "summary": "Краткое резюме текста.",
  "source": "model",
  "cached": true,
  "model": "GigaChat"
}
```

### Поля ответа

| Поле | Тип | Значение |
|---|---|---|
| `summary` | string \| null | Резюме текста. При ошибке модели — fallback-резюме |
| `source` | string | `"model"` — ответ модели, `"fallback"` — экстрактивное резюме из исходного текста |
| `cached` | boolean | `true`, если ответ получен из кеша |
| `model` | string \| null | Имя модели (`"GigaChat"`). `null` при fallback |

### GET /health

```json
{"status": "ok"}
```

Проверка живости для мониторинга и оркестратора. Тот же эндпоинт используется healthcheck'ом контейнера.

### GET /metrics

Prometheus-формат для сбора метрик: счётчики запросов по статусам (2xx, 429, 4xx, 5xx), время обработки и т.п.

### Коды ответов

| Код | Ситуация | Что в ответе |
|-----|----------|--------------|
| 200 | Успех или недоступность модели | `summary`, `source: "model"` или `"fallback"`, `cached`, `model` |
| 422 | Ошибка валидации: нарушение бизнес-правил текста или структуры запроса | `detail` (формат зависит от типа ошибки, см. ниже) |
| 429 | Превышен лимит запросов (rate limit) | Стандартный ответ slowapi с заголовком `Retry-After` |
| 500 | Непредвиденная ошибка | `{"detail": "internal error"}` |

Ошибки валидации бывают двух видов:

- **Бизнес-правила текста** (пустой/слишком короткий текст, превышение длины, лимит предложений вне диапазона) — пайплайн возвращает `detail` строкой:

```json
{"detail": "Текст слишком короткий для суммаризации"}
```

- **Структурные ошибки схемы** (нет обязательного поля, неверный тип) — pydantic-валидация FastAPI возвращает `detail` массивом:

```json
{"detail": [{"loc": ["body", "text"], "msg": "Field required", "type": "missing"}]}
```

Fallback при недоступности модели — HTTP 200, `source: "fallback"` (возвращается экстрактивное резюме):

```json
{
  "summary": "Первые предложения исходного текста.",
  "source": "fallback",
  "cached": false,
  "model": null
}
```

## Переменные окружения

| Переменная | По умолчанию | Описание |
|---|---|---|
| APP_ENV | dev | Профиль: dev (mock-модель) / prod (gigachat) |
| APP_HOST / APP_PORT | 0.0.0.0 / 8000 | Адрес и порт сервиса |
| APP_LOG_LEVEL | INFO | Уровень логирования (в dev — DEBUG) |
| APP_LLM_PROVIDER | mock | Провайдер: mock или gigachat |
| APP_LLM_BASE_URL | https://gigachat.devices.sberbank.ru/api/v1 | Базовый URL GigaChat API |
| APP_LLM_AUTH_URL | https://ngw.devices.sberbank.ru:9443/api/v2/oauth | URL OAuth-эндпоинта |
| APP_LLM_API_KEY | — | Ключ GigaChat (никогда не хранится в репозитории) |
| APP_LLM_MODEL | GigaChat | Имя модели |
| APP_LLM_TIMEOUT | 30 | Таймаут запроса к модели, сек |
| APP_LLM_MAX_RETRIES | 2 | Число повторов при сетевых ошибках |
| APP_LLM_TEMPERATURE | 0.3 | Температура сэмплирования модели |
| APP_LLM_MAX_SENTENCES | 3 | Дефолтный лимит предложений (используется и Mock-клиентом) |
| APP_LLM_VERIFY_SSL | true | Проверка TLS-сертификата при вызовах GigaChat |
| APP_CACHE_ENABLED / APP_CACHE_TTL | true / 300 | Кеш и время жизни записей, сек |
| APP_MAX_TEXT_LEN | 10000 | Максимальная длина входного текста |

## Тесты и CI

```bash
pip install -r requirements-dev.txt
ruff check .
pip check
mypy app
pytest -q
```

Тесты полностью изолированы от сети: LLM подменяется заглушками (MockLLMClient, monkeypatch `httpx.post`), реальный GigaChat из тестов не вызывается, ключ для прогона не нужен.

CI (`.github/workflows/ci.yml`) запускается на каждый push и PR в `main` и состоит из двух параллельных job'ов:

- **lint-and-test** — установка зависимостей из `requirements-dev.txt`, `pip check` (проверка совместимости версий), ruff, mypy (проверка типов), pytest.
- **docker-build** — сборка Docker-образа (`push: false`, без публикации) со слоевым кешем `type=gha`. Страховка от тихой деградации Dockerfile: если обновление зависимостей сломает образ, это заметит CI так же громко, как падающий тест.

## Безопасность

- Ключ LLM задаётся только через `APP_LLM_API_KEY` в `.env`.
- `.env` в `.gitignore`, в репозитории лежит только шаблон `.env.example`.
- Пользовательский текст — недоверенный вход: оборачивается в ограничители, фальшивые маркеры вырезаются, в system-промпте закреплено правило игнорировать инструкции внутри текста.
- Конфигурация с самозащитой: в prod-профиле сервис откажется стартовать, если `APP_LLM_PROVIDER=mock`, не задан `APP_LLM_API_KEY` или отключена проверка TLS-сертификатов — небезопасные сочетания невозможны по построению.
- Контейнер работает от непривилегированного пользователя (`appuser`), `.env` с секретами не попадает в образ — исключён через `.dockerignore`, секреты передаются только в рантайме через `--env-file`/`env_file`.
- Сертификаты GigaChat выпущены российским УЦ Минцифры, которого нет в стандартном хранилище доверия Python. Без дополнительных настроек вызовы к API падают с ошибкой `certificate verify failed`, и сервис уходит в fallback. Для локальной разработки допускается `APP_LLM_VERIFY_SSL=false`. Для продакшна: установите сертификаты российского УЦ в системное хранилище доверия (либо укажите свой CA-бандл) и держите `APP_LLM_VERIFY_SSL=true` — отключённая проверка в prod недопустима.

## Лицензия

Проект распространяется под лицензией **PolyForm Noncommercial 1.0.0**.

- ✅ Разрешено: личное, учебное, исследовательское и некоммерческое использование с сохранением уведомления об авторских правах.
- ❌ Запрещено без письменного разрешения автора: любое коммерческое использование (продажа, встраивание в коммерческие продукты, SaaS, использование в коммерческих компаниях).
- 💼 Коммерческая лицензия: пишите на **4080484@mail.ru**.

Полный текст — в файле [LICENSE.md](LICENSE.md).

Copyright (c) 2026 KAVRUS-engineer. All rights reserved.
