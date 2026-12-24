# Copyright (c) 2026 KAVRUS-engineer. All rights reserved.
# Licensed under PolyForm Noncommercial 1.0.0.
# Commercial use requires written permission: 4080484@mail.ru

"""Точка входа: python -m app.main (хост и порт — из APP_HOST/APP_PORT)."""

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from prometheus_client import make_asgi_app
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from starlette.middleware.base import BaseHTTPMiddleware

from app.api.routes import router
from app.cache.simple_cache import TTLCache
from app.config import get_settings
from app.llm.client import build_client
from app.logging_setup import setup_logging
from app.metrics import REQUESTS_TOTAL
from app.rate_limit import limiter
from app.services.pipeline import SummarizationService


class RequestMetricsMiddleware(BaseHTTPMiddleware):
    """Счётчик всех HTTP-запросов по группам статусов (включая 429 от лимитера)."""

    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        status = str(response.status_code)
        bucket = (
            "2xx" if status.startswith("2")
            else "429" if status == "429"
            else "4xx" if status.startswith("4")
            else "5xx"
        )
        REQUESTS_TOTAL.labels(status=bucket).inc()
        return response


async def rate_limit_handler(request: Request, exc: Exception) -> JSONResponse:
    """Обработчик 429 с сигнатурой, которую ждёт Starlette."""
    if isinstance(exc, RateLimitExceeded):
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail},
            headers=getattr(exc, "headers", None),
        )
    raise exc


def create_app() -> FastAPI:
    settings = get_settings()
    setup_logging(settings.log_level)

    app = FastAPI(title="LLM Summarizer Service", version="1.0.0")
    app.state.settings = settings
    app.state.service = SummarizationService(
        llm=build_client(settings),
        cache=TTLCache(ttl=settings.cache_ttl, enabled=settings.cache_enabled),
        settings=settings,
    )

    # --- Rate limiting ---
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, rate_limit_handler)
    app.add_middleware(SlowAPIMiddleware)

    # --- Метрики Prometheus ---
    app.mount("/metrics", make_asgi_app())

    # Счётчик запросов по статусам — добавляем последним middleware,
    # чтобы он «видел» итоговый статус ответа (в том числе 429)
    app.add_middleware(RequestMetricsMiddleware)

    app.include_router(router)
    return app


app = create_app()

if __name__ == "__main__":
    settings = get_settings()
    uvicorn.run("app.main:app", host=settings.host, port=settings.port)
