"""Структурированное (JSON) логирование."""
import json
import logging

from app.services.pipeline import request_id_var

# Атрибуты LogRecord, которые не относятся к пользовательским extra-полям.
# Всё остальное из record.__dict__ — это extra, переданные вызовом
# logger.info(..., extra={...}), и оно должно попадать в JSON-запись.
_RESERVED = {
    "name", "msg", "args", "levelname", "levelno", "pathname", "filename",
    "module", "exc_info", "exc_text", "stack_info", "lineno", "funcName",
    "created", "msecs", "relativeCreated", "thread", "threadName",
    "processName", "process", "taskName", "message", "asctime",
}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        # Сквозной request_id из контекста: если явный extra не передан
        # (например, логи LLM-клиента), берём значение из ContextVar.
        rid = getattr(record, "request_id", None) or request_id_var.get()
        if rid:
            payload["request_id"] = rid
        # Мержим ВСЕ пользовательские extra-поля (cache, source, attempts, ...)
        # вместо жесткого белого списка: новые поля больше не теряются.
        for key, value in record.__dict__.items():
            if key not in _RESERVED and not key.startswith("_"):
                payload[key] = value
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, default=str)


def setup_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level.upper())
