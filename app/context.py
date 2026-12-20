"""Контекст запроса: значения, доступные всем компонентам без прокидывания параметров."""
from contextvars import ContextVar

# Сквозной request_id: задаётся в SummarizationService.summarize, читается
# JsonFormatter'ом и LLM-клиентом. ContextVar изолирует значение между
# параллельными запросами.
request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)
