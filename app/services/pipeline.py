"""Бизнес-логика сценария: кеш -> LLM -> пост-обработка -> fallback."""
import hashlib
import json
import logging
import time
import uuid

from app.cache.simple_cache import TTLCache
from app.config import Settings
from app.llm.client import BaseLLMClient, LLMError
from app.llm.prompt import PromptBuilder
from app.postprocessing.cleaner import clean_summary, extractive_fallback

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
    def _cache_key(text: str, max_sentences: int, model: str) -> str:
        raw = json.dumps({"text": text, "max_sentences": max_sentences, "model": model},
                         ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def summarize(self, text: str, max_sentences: int = 3) -> dict:
        rid = uuid.uuid4().hex[:8]
        logger.info("request_received", extra={"request_id": rid})

        self._validate(text, max_sentences)

        key = self._cache_key(text, max_sentences, self.settings.llm_model)
        cached = self.cache.get(key)
        if cached is not None:
            logger.info("cache_hit", extra={"request_id": rid, "cache": "hit"})
            return {**cached, "cached": True}
        logger.info("cache_miss", extra={"request_id": rid, "cache": "miss"})

        system, user = self.prompt.build(text, max_sentences)
        logger.info("prompt_built", extra={"request_id": rid})

        started = time.time()
        try:
            raw = self.llm.complete(system, user)
            summary = clean_summary(raw)
            source = "model"
        except (LLMError, ValueError) as exc:  # сетевые ошибки, таймауты, пустой ответ модели
            logger.error("llm_failed", extra={"request_id": rid, "error": f"{type(exc).__name__}: {exc}"})
            summary = extractive_fallback(text, max_sentences)
            source = "fallback"
        duration_ms = int((time.time() - started) * 1000)
        logger.info("llm_completed", extra={"request_id": rid, "duration_ms": duration_ms, "source": source})

        result = {
            "summary": summary,
            "source": source,
            "cached": False,
            "model": self.settings.llm_model if source == "model" else None,
        }
        if source == "model":
            self.cache.set(key, {"summary": summary, "source": source, "model": result["model"]})
        return result
