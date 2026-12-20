import pytest
from fastapi.testclient import TestClient

from app.cache.simple_cache import TTLCache
from app.llm.client import BaseLLMClient, LLMUnavailableError
from app.main import create_app
from app.services.pipeline import SummarizationService


class StubClient(BaseLLMClient):
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.calls = 0

    def complete(self, system: str, user: str, *, max_sentences: int | None = None) -> str:
        self.calls += 1
        if self.fail:
            raise LLMUnavailableError("timeout")
        return "**Краткое резюме:** Сервис протестирован и работает корректно."


@pytest.fixture
def make_app():
    def _make(client: BaseLLMClient):
        app = create_app()
        app.state.service = SummarizationService(
            llm=client,
            cache=TTLCache(ttl=60, enabled=app.state.settings.cache_enabled),
            settings=app.state.settings,
        )
        return app, client

    return _make


@pytest.fixture
def client_ok(make_app):
    app, stub = make_app(StubClient(fail=False))
    return TestClient(app), stub


@pytest.fixture
def client_failing(make_app):
    app, stub = make_app(StubClient(fail=True))
    return TestClient(app), stub
