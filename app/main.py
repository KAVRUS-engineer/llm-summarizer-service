"""Точка входа: uvicorn app.main:app --port 8000"""
import uvicorn
from fastapi import FastAPI

from app.api.routes import router
from app.cache.simple_cache import TTLCache
from app.config import get_settings
from app.llm.client import build_client
from app.logging_setup import setup_logging
from app.services.pipeline import SummarizationService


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
    app.include_router(router)
    return app


app = create_app()

if __name__ == "__main__":
    settings = get_settings()
    uvicorn.run("app.main:app", host=settings.host, port=settings.port)
"""Точка входа: uvicorn app.main:app (хост и порт — из APP_HOST/APP_PORT)"""
import uvicorn
from fastapi import FastAPI

from app.config import get_settings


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
    app.include_router(router)
    return app


app = create_app()

if __name__ == "__main__":
    settings = get_settings()
    uvicorn.run("app.main:app", host=settings.host, port=settings.port)
