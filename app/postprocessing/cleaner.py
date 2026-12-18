"""Пост-обработка ответа модели и fallback-вариант."""
import re


def clean_summary(raw: str) -> str:
    """Проверяет и очищает ответ модели от markdown-артефактов и лишних пробелов."""
    if not raw or not raw.strip():
        raise ValueError("модель вернула пустой ответ")
    text = raw.strip()
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text, flags=re.DOTALL)
    text = re.sub(r"[*_`#>]+", "", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    text = re.sub(r"^(Краткое резюме|Резюме|Ответ)\s*[:—-]\s*", "", text, flags=re.IGNORECASE)
    if not text:
        raise ValueError("модель вернула пустой ответ")
    return text


def extractive_fallback(text: str, max_sentences: int) -> str:
    """Fallback: простое экстрактивное резюме (первые N предложений исходного текста)."""
    normalized = re.sub(r"\s+", " ", text).strip()
    sentences = re.split(r"(?<=[.!?…])\s+", normalized)
    picked = [s for s in sentences if s][:max_sentences]
    if not picked:
        picked = [normalized[:300]]
    return " ".join(picked)
