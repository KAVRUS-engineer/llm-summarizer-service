"""Конфигурация приложения. Все настройки — только через переменные окружения."""
import os
from functools import lru_cache

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    model_config = {"env_prefix": "APP_", "extra": "ignore"}

    app_env: str = "dev"
    host: str = "0.0.0.0"
    port: int = 8000
    log_level: str = "INFO"

    # LLM
    llm_provider: str = "mock"  # mock | gigachat
    llm_base_url: str = "https://gigachat.devices.sberbank.ru/api/v1"
    llm_auth_url: str = "https://ngw.devices.sberbank.ru:9443/api/v2/oauth"
    llm_api_key: str = ""
    llm_model: str = "GigaChat"
    llm_timeout: float = 30.0
    llm_max_retries: int = 2
    llm_verify_ssl: bool = True

    # Кеш
    cache_enabled: bool = True
    cache_ttl: int = 300

    # Ограничения входа
    max_text_len: int = 10000


class DevSettings(Settings):
    """Профиль разработки: mock-модель, подробные логи."""
    llm_provider: str = "mock"
    log_level: str = "DEBUG"


class ProdSettings(Settings):
    """Продакшн-профиль: реальный провайдер."""
    llm_provider: str = "gigachat"
    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    """APP_ENV выбирает профиль; секреты и переопределения берутся из .env."""
    env = os.getenv("APP_ENV", "dev").lower()
    cls = ProdSettings if env == "prod" else DevSettings
    env_file = ".env" if os.path.exists(".env") else None
    return cls(_env_file=env_file)  # type: ignore[call-arg]
