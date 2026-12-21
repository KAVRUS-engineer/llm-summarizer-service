"""Бизнес-логика сценария: кеш -> LLM -> пост-обработка -> fallback."""
import hashlib
import json
import logging
import time
import uuid

from app.cache.simple_cache import TTLCache
from app.config import Settings
from app.context import request_id_var
from app.llm.client import BaseLLMClient, LLMError
from app.llm.prompt import PromptBuilder
from app.metrics import observe_llm, record_cache_event
from app.postprocessing.cleaner import (
    clean_summary,
    enforce_sentence_limit,
    extractive_fallback,
)

logger = logging.getLogger("pipeline")


class InvalidInputError(ValueError):
    """Некорректные входные данные (превращается в HTTP 422)."""


class SummarizationService:
    def __init__(self, llm: BaseLLMClient, cache: TTLCache, settings: Settings) -> None:
        self.llm = llm
        self.cache = cache
        self.settings = settings
        self.prompt = PromptBuilder(settings)

    def _validate(self, text: str, max_sentences: int) -> None:
        if not text or not text.strip():
            raise InvalidInputError("Поле 'text' не может быть пустым")
        if len(text) > self.settings.max_text_len:
            raise InvalidInputError(
                f"Максимальная длина текста — {self.settings.max_text_len} символов"
            )
        if not (1 <= max_sentences <= 10):
            raise InvalidInputError("max_sentences должен быть от 1 до 10")

    @staticmethod
    def _cache_key(text: str, max_sentences: int, settings: Settings) -> str:
        # В ключ включаем ВСЁ, что влияет на результат: провайдер, модель,
        # параметры генерации. Иначе смена провайдера при той же модели
        # отдаст закешированный ответ другой системы.
        raw = json.dumps(
            {
                "text": text,
                "max_sentences": max_sentences,
                "provider": settings.llm_provider,
                "model": settings.llm_model,
                "temperature": settings.llm_temperature,
            },
            ensure_ascii=False,
            sort_keys=True,
        )
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def summarize(self, text: str, max_sentences: int = 3) -> dict:
        rid = uuid.uuid4().hex[:8]
        request_id_var.set(rid)
        logger.info("request_received", extra={"request_id": rid})

        self._validate(text, max_sentences)

        key = self._cache_key(text, max_sentences, self.settings)
        cached = self.cache.get(key)
        record_cache_event(cached is not None)
        if cached is not None:
            logger.info("cache_hit", extra={"request_id": rid, "cache": "hit"})
            return {**cached, "cached": True}
        logger.info("cache_miss", extra={"request_id": rid, "cache": "miss"})

        system, user = self.prompt.build(text, max_sentences)
        logger.info("prompt_built", extra={"request_id": rid})

        started = time.perf_counter()
        try:
            raw = self.llm.complete(system, user, max_sentences=max_sentences)
            summary = enforce_sentence_limit(clean_summary(raw), max_sentences)
            source = "model"
        except (LLMError, ValueError) as exc:
            # Сетевые ошибки, таймауты, некорректные ответы модели, пустой результат.
            logger.error(
                "llm_failed",
                extra={"request_id": rid, "error": f"{type(exc).__name__}: {exc}"},
            )
            summary = extractive_fallback(text, max_sentences)
            source = "fallback"
        finally:
            duration_ms = int((time.perf_counter() - started) * 1000)
        observe_llm(time.perf_counter() - started)
        logger.info(
            "llm_completed",
            extra={"request_id": rid, "duration_ms": duration_ms, "source": source},
        )

        result = {
            "summary": summary,
            "source": source,
            "cached": False,
            "model": self.settings.llm_model if source == "model" else None,
        }
        if source == "model":
            self.cache.set(key, {"summary": summary, "source": source, "model": result["model"]})
        return result
