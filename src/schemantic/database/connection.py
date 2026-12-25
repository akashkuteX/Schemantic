from psycopg import Connection
from psycopg.rows import TupleRow
from psycopg_pool import ConnectionPool

from schemantic.core.config import Settings


def create_connection_pool(
    settings: Settings,
) -> ConnectionPool[Connection[TupleRow]]:
    """Create a PostgreSQL connection pool."""

    return ConnectionPool(
        kwargs={
            "host": settings.postgres_host,
            "port": settings.postgres_port,
            "dbname": settings.postgres_db,
            "user": settings.postgres_user,
            "password": settings.postgres_password.get_secret_value(),
            "connect_timeout": 5,
        },
        min_size=settings.postgres_pool_min_size,
        max_size=settings.postgres_pool_max_size,
        timeout=settings.postgres_pool_timeout,
        open=False,
    )
