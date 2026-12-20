"""Пост-обработка ответа модели и fallback-вариант."""
import re

# Сплиттер предложений: знак препинания, затем пробел.
# Ошибается на сокращениях («т. д.», «т. п.») — для этого проекта приемлемо.
_SENT_SPLIT = re.compile(r"(?<=[.!?…])\s+")

# Удаляем конкретные КОНСТРУКЦИИ Markdown, а не отдельные символы:
# слепое удаление *_`#> повреждает обычный текст (подчёркивания в
# идентификаторах, знак ">" в сравнениях и цитатах).
_MD_PATTERNS = [
    re.compile(r"^#{1,6}\s+", re.MULTILINE),            # заголовки в начале строки
    re.compile(r"^\s*>\s?", re.MULTILINE),              # цитаты в начале строки
    re.compile(r"\*\*\*(.+?)\*\*\*", re.DOTALL),     # ***жирный курсив***
    re.compile(r"\*\*(.+?)\*\*", re.DOTALL),         # **жирный**
    re.compile(r"__(.+?)__", re.DOTALL),             # __жирный__
    re.compile(r"(?<![\w*])\*([^*\n]+)\*(?![\w*])"),  # *курсив* — не внутри слов
    re.compile(r"(?<!\w)_([^_\n]+)_(?!\w)"),    # _курсив_ — не my_var_name
    re.compile(r"`([^`\n]+)`"),                 # `код`
    re.compile(r"^[-*]\s+", re.MULTILINE),              # маркеры списков в начале строки
]


def clean_summary(raw: str) -> str:
    """Проверяет и очищает ответ модели от markdown-артефактов и лишних пробелов."""
    if not raw or not raw.strip():
        raise ValueError("модель вернула пустой ответ")
    text = raw.strip()
    for pattern in _MD_PATTERNS:
        text = pattern.sub(r"\1" if pattern.groups else "", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    text = re.sub(r"^(Краткое резюме|Резюме|Ответ)\s*[:—-]\s*", "", text, flags=re.IGNORECASE)
    if not text:
        raise ValueError("модель вернула пустой ответ")
    return text


def enforce_sentence_limit(text: str, limit: int) -> str:
    """Гарантирует контракт API: не больше limit предложений в ответе.

    Промпт — пожелание, модель не обязана его соблюдать, поэтому лимит
    проверяется после постобработки, а не только в system-промпте.
    """
    if limit < 1:
        return text
    parts = [p.strip() for p in _SENT_SPLIT.split(text) if p.strip()]
    return " ".join(parts[:limit])


def extractive_fallback(text: str, max_sentences: int) -> str:
    """Fallback: простое экстрактивное резюме (первые N предложений исходного текста)."""
    normalized = re.sub(r"\s+", " ", text).strip()
    sentences = re.split(_SENT_SPLIT, normalized)
    picked = [s for s in sentences if s][:max_sentences]
    if not picked:
        picked = [normalized[:300]]
    return " ".join(picked)
