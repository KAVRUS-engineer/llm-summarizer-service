"""Клиенты LLM: абстракция, GigaChat (HTTP) и Mock для разработки/тестов."""
import logging
import time
import uuid
from abc import ABC, abstractmethod

import httpx

from app.config import Settings

logger = logging.getLogger("llm")


class LLMError(Exception):
    """Базовая ошибка вызова LLM."""


class LLMUnavailableError(LLMError):
    """Модель недоступна: сеть, таймаут, 5xx."""


class LLMResponseError(LLMError):
    """Модель ответила некорректным ответом."""


class BaseLLMClient(ABC):
    @abstractmethod
    def complete(self, system: str, user: str) -> str:
        """Возвращает текст ответа модели или бросает LLMError."""


class MockLLMClient(BaseLLMClient):
    """Детерминированный клиент для разработки и тестов без ключа."""

    def complete(self, system: str, user: str) -> str:
        body = user.split("\n\n", 1)[-1]
        sentences = [s.strip() for s in body.replace("\n", " ").split(".") if s.strip()]
        return ". ".join(sentences[:3]) + ("." if sentences else "Пустой ввод.")


class GigaChatClient(BaseLLMClient):
    """Клиент GigaChat API (developers.sber.ru): OAuth-токен + chat/completions."""

    def __init__(self, settings: Settings) -> None:
        self.base_url = settings.llm_base_url.rstrip("/")
        self.auth_url = settings.llm_auth_url
        self.api_key = settings.llm_api_key
        self.model = settings.llm_model
        self.timeout = settings.llm_timeout
        self.max_retries = settings.llm_max_retries
        self.verify_ssl = settings.llm_verify_ssl
        self._token: str | None = None
        self._token_exp: float = 0.0

    def _ensure_token(self) -> None:
        if self._token and time.time() < self._token_exp - 60:
            return
        resp = httpx.post(
            self.auth_url,
            headers={
                "Authorization": f"Basic {self.api_key}",
                "RqUID": str(uuid.uuid4()),
                "Content-Type": "application/x-www-form-urlencoded",
            },
            data={"scope": "GIGACHAT_API_PERS"},
            verify=self.verify_ssl,
            timeout=self.timeout,
        )
        resp.raise_for_status()
        data = resp.json()
        self._token = data["access_token"]
        self._token_exp = data.get("expires_at", time.time() + 1800) / 1000

    def complete(self, system: str, user: str) -> str:
        if not self.api_key:
            raise LLMUnavailableError("APP_LLM_API_KEY не задан")
        last_error: Exception = LLMUnavailableError("неизвестная ошибка")
        for attempt in range(1, self.max_retries + 2):
            try:
                self._ensure_token()
                payload = {
                    "model": self.model,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                    "temperature": 0.3,
                }
                resp = httpx.post(
                    f"{self.base_url}/chat/completions",
                    headers={"Authorization": f"Bearer {self._token}"},
                    json=payload,
                    verify=self.verify_ssl,
                    timeout=self.timeout,
                )
                if resp.status_code == 401:
                    self._token = None
                    raise LLMResponseError("требуется повторная авторизация")
                resp.raise_for_status()
                data = resp.json()
                content = data["choices"][0]["message"]["content"]
                logger.info("model_response_received", extra={"attempts": attempt})
                return content
            except LLMResponseError as exc:
                last_error = exc
            except httpx.HTTPStatusError as exc:
                last_error = (
                    LLMUnavailableError(f"HTTP {exc.response.status_code}")
                    if exc.response.status_code >= 500
                    else LLMResponseError(f"HTTP {exc.response.status_code}")
                )
            except (httpx.TimeoutException, httpx.RequestError) as exc:
                last_error = LLMUnavailableError(f"сетевая ошибка: {exc}")
            if attempt <= self.max_retries:
                time.sleep(min(2 ** attempt, 8))  # экспоненциальный backoff
        raise last_error


def build_client(settings: Settings) -> BaseLLMClient:
    if settings.llm_provider == "gigachat":
        return GigaChatClient(settings)
    if settings.llm_provider == "mock":
        return MockLLMClient()
    raise ValueError(f"Неизвестный APP_LLM_PROVIDER: {settings.llm_provider}")
