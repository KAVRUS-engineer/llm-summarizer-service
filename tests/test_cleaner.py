"""Тесты постобработки: Markdown убирается, обычный текст не повреждается."""
from app.postprocessing.cleaner import clean_summary, enforce_sentence_limit


def test_preserves_underscores_in_identifiers():
    text = "Используйте переменную my_var_name в коде"
    assert clean_summary(text) == text


def test_preserves_comparison_sign():
    text = "Условие a > b выполняется для всех записей"
    assert clean_summary(text) == text


def test_removes_markdown_constructs():
    cleaned = clean_summary("## Заголовок\n**важное** и *акцент* и `код`")
    assert "##" not in cleaned
    assert "**" not in cleaned
    assert "`" not in cleaned
    assert "важное" in cleaned and "акцент" in cleaned and "код" in cleaned


def test_enforce_limit():
    text = "Один. Два. Три. Четыре."
    assert enforce_sentence_limit(text, 2) == "Один. Два."
