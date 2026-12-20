"""Тесты GigaChatClient: разбор ответа, ретраи, 429/Retry-After, единицы времени.

GigaChatClient вызывает модульный httpx.post (без собственного httpx.Client),
поэтому изоляция от сети — подмена app.llm.client.httpx.post через monkeypatch.
Каждой заглушке прикрепляется httpx.Request: без него raise_for_status()
на вручную созданном httpx.Response падает с RuntimeError.

Тесты не зависят от окружения: api_key задаётся явно в каждом клиенте —
на CI нет .env, и без этого клиент падал с «APP_LLM_API_KEY не задан»
до первого запроса (баг CI #1).
"""
import time

import httpx
import pytest

from app.config import get_settings
from app.llm.client import GigaChatClient, LLMResponseError

TEST_API_KEY = "test-key"  # значение не важно: запросы уходят в заглушки


def chat_json(content: str) -> dict:
    return {"choices": [{"message": {"content": content}}]}


def make_client(monkeypatch, handler) -> GigaChatClient:
    """Клиент без сети: oauth идёт в заглушку, chat/completions — в handler(url)."""
    client = GigaChatClient(get_settings())
    client.api_key = TEST_API_KEY  # изоляция от окружения: ключ не берётся из .env

    def dispatcher(url, **kwargs):
        request = httpx.Request("POST", str(url))
        if "oauth" in str(url):
            return httpx.Response(
                200,
                json={
                    "access_token": "test-token",
                    "expires_at": int((time.time() + 3600) * 1000),
                },
                request=request,
            )
        resp = handler(url)
        resp.request = request
        return resp

    monkeypatch.setattr("app.llm.client.httpx.post", dispatcher)
    return client


def test_invalid_response_structure(monkeypatch):
    client = make_client(monkeypatch, lambda url: httpx.Response(200, json={"unexpected": True}))
    with pytest.raises(LLMResponseError):
        client.complete("system", "user")


def test_empty_response(monkeypatch):
    client = make_client(monkeypatch, lambda url: httpx.Response(200, json=chat_json("   ")))
    with pytest.raises(LLMResponseError):
        client.complete("system", "user")


def test_retry_on_network_error(monkeypatch):
    sleeps = []
    monkeypatch.setattr("app.llm.client.time.sleep", lambda s: sleeps.append(s))
    calls = {"n": 0}

    def handler(url):
        calls["n"] += 1
        if calls["n"] <= 2:
            raise httpx.ConnectError("connection refused", request=httpx.Request("POST", url))
        return httpx.Response(200, json=chat_json("Ответ после ретраев."))

    client = make_client(monkeypatch, handler)
    client.max_retries = max(client.max_retries, 2)  # страховка от llm_max_retries < 2
    assert client.complete("system", "user") == "Ответ после ретраев."
    assert calls["n"] == 3  # два ретрая + один успешный
    assert sleeps  # backoff реально применялся (мгновенный в тесте)


def test_4xx_not_retried(monkeypatch):
    sleeps = []
    monkeypatch.setattr("app.llm.client.time.sleep", lambda s: sleeps.append(s))
    calls = {"n": 0}

    def handler(url):
        calls["n"] += 1
        return httpx.Response(400, json={"error": "bad request"})

    client = make_client(monkeypatch, handler)
    with pytest.raises(LLMResponseError):
        client.complete("system", "user")
    assert calls["n"] == 1  # ни одного ретрая
    assert sleeps == []  # и ни одного засыпания


def test_429_respects_retry_after(monkeypatch):
    sleeps = []
    monkeypatch.setattr("app.llm.client.time.sleep", lambda s: sleeps.append(s))
    calls = {"n": 0}

    def handler(url):
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, headers={"Retry-After": "5"}, json={})
        return httpx.Response(200, json=chat_json("Ответ после 429."))

    client = make_client(monkeypatch, handler)
    client.max_retries = max(client.max_retries, 1)
    assert client.complete("system", "user") == "Ответ после 429."
    assert calls["n"] == 2
    assert sleeps == [5.0]  # sleep получил именно Retry-After, а не backoff


def test_expires_at_in_milliseconds(monkeypatch):
    """Регрессия бага #1: oauth отдаёт expires_at в миллисекундах."""
    def dispatcher(url, **kwargs):
        request = httpx.Request("POST", str(url))
        if "oauth" in str(url):
            return httpx.Response(
                200,
                json={"access_token": "fresh", "expires_at": int((time.time() + 1800) * 1000)},
                request=request,
            )
        return httpx.Response(200, json=chat_json("Ответ."), request=request)

    monkeypatch.setattr("app.llm.client.httpx.post", dispatcher)
    client = GigaChatClient(get_settings())
    client.api_key = TEST_API_KEY  # изоляция от окружения: ключ не берётся из .env
    client._token = None
    client._token_exp = 0.0

    assert client.complete("system", "user") == "Ответ."
    assert client._token == "fresh"
    assert client._token_exp > time.time()  # секунды, а не миллисекунды
