from uuid import uuid4

import pytest
from redis import Redis

pytestmark = pytest.mark.integration


def test_redis_connection(redis_client: Redis) -> None:
    assert redis_client.ping() is True


def test_cache_set_and_get(redis_client: Redis) -> None:
    key = f"schemantic:test:{uuid4()}"

    try:
        redis_client.set(key, "Schemantic", ex=60)

        assert redis_client.get(key) == "Schemantic"
    finally:
        redis_client.delete(key)


def test_cache_expiration_configured(redis_client: Redis) -> None:
    key = f"schemantic:test:{uuid4()}"

    try:
        redis_client.set(key, "test", ex=60)

        ttl = redis_client.ttl(key)

        assert isinstance(ttl, int)
        assert 0 < ttl <= 60
    finally:
        redis_client.delete(key)


def test_cache_deletion(redis_client: Redis) -> None:
    key = f"schemantic:test:{uuid4()}"

    try:
        redis_client.set(key, "test", ex=60)
        redis_client.delete(key)

        assert redis_client.get(key) is None
    finally:
        redis_client.delete(key)
