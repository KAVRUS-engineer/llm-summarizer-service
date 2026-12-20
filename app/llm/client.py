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
    """Модель временно недоступна: сеть, таймаут, 5xx, 429. Допускает ретраи."""


class LLMResponseError(LLMError):
    """Некорректный или постоянный отказ: плохая структура ответа, 4xx, 401/403.
    Повторять запрос бессмысленно — отдаем наверх сразу."""


class BaseLLMClient(ABC):
    @abstractmethod
    def complete(self, system: str, user: str, *, max_sentences: int | None = None) -> str:
        """Возвращает текст ответа модели или бросает LLMError."""


class MockLLMClient(BaseLLMClient):
    """Детерминированный клиент для разработки и тестов без ключа.

    Соблюдает тот же контракт, что и реальная модель: не больше
    max_sentences предложений. Лимит берется из запроса, настройка —
    только дефолт, когда параметр не передан.
    """

    def __init__(self, max_sentences: int = 3) -> None:
        self.max_sentences = max_sentences

    def complete(self, system: str, user: str, *, max_sentences: int | None = None) -> str:
        limit = max(1, max_sentences or self.max_sentences)
        body = user.split("\n\n", 1)[-1]
        sentences = [s.strip() for s in body.replace("\n", " ").split(".") if s.strip()]
        if not sentences:
            return "Пустой ввод."
        return ". ".join(sentences[:limit]) + "."


class GigaChatClient(BaseLLMClient):
    """Клиент GigaChat API (developers.sber.ru): OAuth-токен + chat/completions."""

    def __init__(self, settings: Settings) -> None:
        self.base_url = settings.llm_base_url.rstrip("/")
        self.auth_url = settings.llm_auth_url
        self.api_key = settings.llm_api_key
        self.model = settings.llm_model
        self.temperature = settings.llm_temperature
        self.timeout = settings.llm_timeout
        self.max_retries = settings.llm_max_retries
        self.verify_ssl = settings.llm_verify_ssl
        self._token: str | None = None
        self._token_exp: float = 0.0

    def _ensure_token(self) -> None:
        if self._token and time.time() < self._token_exp - 60:
            return
        try:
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
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            # 4xx при получении токена — почти всегда проблема конфигурации,
            # повторять бессмысленно.
            if code >= 500:
                raise LLMUnavailableError(f"OAuth HTTP {code}") from exc
            raise LLMResponseError(f"OAuth HTTP {code}: проверьте APP_LLM_API_KEY") from exc
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            raise LLMUnavailableError(f"сетевая ошибка при получении токена: {exc}") from exc
        except (KeyError, TypeError, ValueError) as exc:
            raise LLMResponseError("некорректный ответ OAuth-сервера") from exc

        try:
            access_token = data["access_token"]
        except (KeyError, TypeError) as exc:
            raise LLMResponseError("в ответе OAuth-сервера нет access_token") from exc

        # expires_at приходит в миллисекундах; time.time() — в секундах.
        # Дефолт тоже считаем в миллисекундах, чтобы делить один раз и единообразно.
        expires_at_ms = data.get("expires_at") or (time.time() + 1800) * 1000
        self._token = access_token
        self._token_exp = expires_at_ms / 1000.0

    @staticmethod
    def _retry_after(response: httpx.Response) -> float:
        """Читает заголовок Retry-After (секунды), если провайдер его прислал."""
        raw = response.headers.get("Retry-After")
        if raw is None:
            return 0.0
        try:
            return max(0.0, float(raw))
        except ValueError:
            return 0.0

    def complete(self, system: str, user: str, *, max_sentences: int | None = None) -> str:
        # max_sentences у реальной модели закреплен промптом и enforce_sentence_limit
        # в пайплайне; в клиенте параметр принимается ради единого интерфейса.
        if not self.api_key:
            # Конфигурационная ошибка: ретраи не помогут.
            raise LLMResponseError("APP_LLM_API_KEY не задан")

        last_error: LLMError = LLMUnavailableError("неизвестная ошибка")
        for attempt in range(1, self.max_retries + 2):
            resp: httpx.Response | None = None
            retry_after = 0.0
            try:
                self._ensure_token()
                payload = {
                    "model": self.model,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                    "temperature": self.temperature,
                }
                resp = httpx.post(
                    f"{self.base_url}/chat/completions",
                    headers={"Authorization": f"Bearer {self._token}"},
                    json=payload,
                    verify=self.verify_ssl,
                    timeout=self.timeout,
                )

                if resp.status_code == 401:
                    # Токен протух или отозван — сбрасываем и пробуем заново.
                    self._token = None
                    last_error = LLMUnavailableError("требуется повторная авторизация")
                elif resp.status_code == 429:
                    retry_after = self._retry_after(resp)
                    last_error = LLMUnavailableError(
                        f"HTTP 429 (Retry-After: {retry_after}s)"
                    )
                elif resp.status_code >= 500:
                    last_error = LLMUnavailableError(f"HTTP {resp.status_code}")
                else:
                    # 4xx (кроме 429/401): неверные параметры или права — не повторяем.
                    resp.raise_for_status()

                    try:
                        data = resp.json()
                        content = data["choices"][0]["message"]["content"]
                    except (KeyError, IndexError, TypeError) as exc:
                        raise LLMResponseError(
                            f"неожиданная структура ответа модели: {exc}"
                        ) from exc
                    except ValueError as exc:
                        raise LLMResponseError("ответ модели — не JSON") from exc

                    if not isinstance(content, str) or not content.strip():
                        raise LLMResponseError("пустой ответ модели")

                    logger.info("model_response_received", extra={"attempts": attempt})
                    return content

            except LLMResponseError:
                # Постоянная ошибка — ретраи бессмысленны.
                raise
            except httpx.HTTPStatusError as exc:
                # 4xx (кроме 401/429, обработанных выше) — не ретраим.
                # Ветку держим ВЫШЕ сетевых ошибок: HTTPStatusError — подкласс
                # RequestError, и без этого блока 4xx попадал бы в ретраи.
                raise LLMResponseError(
                    f"HTTP {exc.response.status_code}: неверный запрос"
                ) from exc
            except (httpx.TimeoutException, httpx.RequestError) as exc:
                last_error = LLMUnavailableError(f"сетевая ошибка: {exc}")

            if attempt <= self.max_retries:
                # Для 429 уважаем Retry-After, для остального — экспоненциальный backoff.
                if retry_after > 0:
                    time.sleep(min(retry_after, 30))
                else:
                    time.sleep(min(2 ** attempt, 8))

        raise last_error


def build_client(settings: Settings) -> BaseLLMClient:
    if settings.llm_provider == "gigachat":
        return GigaChatClient(settings)
    if settings.llm_provider == "mock":
        return MockLLMClient(max_sentences=settings.llm_max_sentences)
    raise ValueError(f"Неизвестный APP_LLM_PROVIDER: {settings.llm_provider}")
