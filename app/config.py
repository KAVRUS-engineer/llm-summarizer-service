"""Конфигурация приложения. Все настройки — только через переменные окружения."""
import os
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ENV_FILE = Path(os.getenv("APP_ENV_FILE", ".env"))


# Файл .env загружается заранее, ДО выбора профиля: иначе APP_ENV=prod,
# заданный только в файле, был бы проигнорирован и молча выбрался dev.
if ENV_FILE.exists():
    from dotenv import load_dotenv
    load_dotenv(ENV_FILE, override=False)  # реальные переменные окружения важнее файла


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="APP_", extra="ignore")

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
    llm_temperature: float = 0.3
    llm_verify_ssl: bool = True

    # Кеш
    cache_enabled: bool = True
    cache_ttl: int = 300

    # Ограничения входа
    max_text_len: int = 10000

    # Список предложений в ответе (используется и Mock-клиентом)
    llm_max_sentences: int = 3


class DevSettings(Settings):
    """Профиль разработки: mock-модель, подробные логи."""
    llm_provider: str = "mock"
    log_level: str = "DEBUG"


class ProdSettings(Settings):
    """Продакшн-профиль: реальный провайдер, жесткие проверки безопасности."""
    llm_provider: str = "gigachat"
    log_level: str = "INFO"


def _validate(settings: Settings) -> Settings:
    """Гарантии безопасности, которые не зависят от внимательности окружения."""
    if settings.app_env == "prod":
        if settings.llm_provider == "mock":
            raise ValueError(
                "APP_LLM_PROVIDER=mock запрещен в prod-профиле. "
                "Укажите APP_LLM_PROVIDER=gigachat и задайте APP_LLM_API_KEY."
            )
        if not settings.llm_api_key:
            raise ValueError("APP_LLM_API_KEY обязателен в prod-профиле.")
        if not settings.llm_verify_ssl:
            raise ValueError(
                "APP_LLM_VERIFY_SSL=false запрещен в prod-профиле: "
                "проверка TLS-сертификатов не отключается в production."
            )
    return settings


@lru_cache
def get_settings() -> Settings:
    """APP_ENV выбирает профиль; секреты и переопределения берутся из .env.

    Порядок приоритета (от высшего к низшему):
      1) переменные системного окружения;
      2) значения из .env;
      3) значения по умолчанию выбранного профиля.
    """
    env = os.getenv("APP_ENV", "dev").strip().lower()
    cls = ProdSettings if env == "prod" else DevSettings
    return _validate(cls(_env_file=str(ENV_FILE) if ENV_FILE.exists() else None))
