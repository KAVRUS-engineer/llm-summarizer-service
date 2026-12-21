# --- Стадия сборки: ставим зависимости в отдельный слой ---
FROM python:3.12-slim AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements.txt .
RUN python -m venv /opt/venv && \
    /opt/venv/bin/pip install --upgrade pip && \
    /opt/venv/bin/pip install -r requirements.txt

# --- Финальная стадия: лёгкий рантайм ---
FROM python:3.12-slim

# Метаданные образа
LABEL org.opencontainers.image.title="llm-summarizer-service" \
      org.opencontainers.image.description="HTTP API суммаризации текста на базе LLM (GigaChat/mock)"

# Непривилегированный пользователь — нельзя запускать контейнер от root
RUN useradd --create-home --shell /bin/bash appuser

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

# Зависимости из builder-стадии
COPY --from=builder /opt/venv /opt/venv

# Код приложения (файлы, перечисленные в .dockerignore, не попадут в образ)
COPY app ./app
COPY requirements.txt ./

RUN chown -R appuser:appuser /app
USER appuser

# Хост и порт берутся из APP_HOST/APP_PORT — так же, как при обычном запуске
EXPOSE 8000

# Проверка живости: эндпоинт GET /health
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)"

CMD ["python", "-m", "app.main"]
