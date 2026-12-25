from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        hide_input_in_errors=True,
    )

    # Application
    app_name: str = "Schemantic"
    app_env: Literal["development", "testing", "production"] = "development"
    debug: bool = False
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"

    # PostgreSQL
    postgres_host: str
    postgres_port: int = Field(ge=1, le=65535)
    postgres_db: str
    postgres_user: str
    postgres_password: SecretStr = Field(min_length=1)

    # PostgreSQL connection pool
    postgres_pool_min_size: int = Field(default=2, ge=1)
    postgres_pool_max_size: int = Field(default=10, ge=1)
    postgres_pool_timeout: float = Field(default=30.0, gt=0)

    # Redis
    redis_host: str
    redis_port: int = Field(ge=1, le=65535)
    redis_password: SecretStr = Field(min_length=1)
    redis_max_connections: int = Field(default=20, ge=1)
    redis_socket_timeout: float = Field(default=5.0, gt=0)
    redis_connect_timeout: float = Field(default=5.0, gt=0)
    redis_default_ttl: int = Field(default=300, ge=1)

    # Ollama
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5-coder:3b"

    @model_validator(mode="after")
    def validate_pool_size(self) -> "Settings":
        if self.postgres_pool_min_size > self.postgres_pool_max_size:
            raise ValueError("Minimum pool size cannot exceed maximum pool size")
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
