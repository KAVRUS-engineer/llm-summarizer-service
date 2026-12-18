"""Формирование промпта (system + user)."""
from app.config import Settings


class PromptBuilder:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def build(self, text: str, max_sentences: int) -> tuple:
        system = (
            "Ты — редактор новостных текстов. Твоя задача — кратко и точно пересказать "
            "пользовательский текст. Отвечай только самим пересказом, без вступлений, "
            f"не более чем {max_sentences} предложениями, на языке исходного текста."
        )
        user = f"Текст для суммаризации:\n\n{text}"
        return system, user
