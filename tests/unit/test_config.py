import pytest
from pydantic import ValidationError

from schemantic.core.config import Settings


@pytest.fixture
def config_env(monkeypatch: pytest.MonkeyPatch) -> None:
    values = {
        "APP_ENV": "testing",
        "DEBUG": "true",
        "POSTGRES_HOST": "127.0.0.1",
        "POSTGRES_PORT": "5433",
        "POSTGRES_DB": "test_db",
        "POSTGRES_USER": "test_user",
        "POSTGRES_PASSWORD": "test_password",
        "POSTGRES_POOL_MIN_SIZE": "2",
        "POSTGRES_POOL_MAX_SIZE": "10",
        "REDIS_HOST": "127.0.0.1",
        "REDIS_PORT": "6380",
        "REDIS_PASSWORD": "test_password",
    }

    for key, value in values.items():
        monkeypatch.setenv(key, value)


@pytest.mark.usefixtures("config_env")
class TestSettings:
    def test_type_conversion(self) -> None:
        settings = Settings(_env_file=None)

        assert settings.postgres_port == 5433
        assert settings.redis_port == 6380
        assert settings.debug is True

    def test_password_masking(self) -> None:
        settings = Settings(_env_file=None)

        assert "test_password" not in repr(settings)

    def test_invalid_postgres_port(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("POSTGRES_PORT", "99999")

        with pytest.raises(ValidationError):
            Settings(_env_file=None)

    def test_invalid_pool_size(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("POSTGRES_POOL_MIN_SIZE", "20")

        with pytest.raises(ValidationError, match="Minimum pool size"):
            Settings(_env_file=None)

    def test_invalid_environment(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("APP_ENV", "invalid")

        with pytest.raises(ValidationError):
            Settings(_env_file=None)
