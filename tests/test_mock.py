"""Тесты mock-клиента: контракт max_sentences в dev-режиме."""
from app.config import get_settings
from app.llm.client import MockLLMClient
from app.postprocessing.cleaner import _SENT_SPLIT


def test_mock_respects_max_sentences():
    client = MockLLMClient(max_sentences=3)
    for limit in (1, 2, 3):
        text = client.complete("system", "user", max_sentences=limit)
        sentences = [s for s in _SENT_SPLIT.split(text) if s.strip()]
        assert len(sentences) <= limit, f"mock вернул {len(sentences)} предложений при лимите {limit}"


def test_mock_default_limit_from_settings():
    limit = get_settings().llm_max_sentences
    client = MockLLMClient(max_sentences=limit)
    text = client.complete("system", "user")  # без явного лимита — берётся из конструктора
    sentences = [s for s in _SENT_SPLIT.split(text) if s.strip()]
    assert len(sentences) <= limit
