from collections.abc import Iterator

import pytest
from psycopg import Connection
from psycopg.rows import TupleRow
from psycopg_pool import ConnectionPool
from redis import Redis

from schemantic.cache.client import create_redis_client
from schemantic.core.config import Settings, get_settings
from schemantic.database.connection import create_connection_pool


@pytest.fixture(scope="session")
def settings() -> Settings:
    return get_settings()


@pytest.fixture(scope="session")
def postgres_pool(
    settings: Settings,
) -> Iterator[ConnectionPool[Connection[TupleRow]]]:
    with create_connection_pool(settings) as pool:
        pool.wait(timeout=10)
        yield pool


@pytest.fixture(scope="session")
def redis_client(settings: Settings) -> Iterator[Redis]:
    with create_redis_client(settings) as client:
        yield client
