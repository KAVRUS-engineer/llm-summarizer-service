"""Pydantic-схемы API."""

from pydantic import BaseModel, Field


class SummarizeRequest(BaseModel):
    text: str = Field(..., min_length=10, description="Текст для суммаризации")
    max_sentences: int = Field(3, ge=1, le=10, description="Сколько предложений в резюме")


class SummarizeResponse(BaseModel):
    summary: str
    source: str  # model | fallback
    cached: bool
    model: str | None = None
