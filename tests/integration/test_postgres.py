import pytest
from psycopg import Connection
from psycopg.rows import TupleRow
from psycopg_pool import ConnectionPool

from schemantic.core.config import Settings

pytestmark = pytest.mark.integration


def test_postgres_connection(
    postgres_pool: ConnectionPool[Connection[TupleRow]],
) -> None:
    with postgres_pool.connection() as conn:
        result = conn.execute("SELECT 1").fetchone()

        assert result == (1,)


def test_database_name(
    postgres_pool: ConnectionPool[Connection[TupleRow]],
    settings: Settings,
) -> None:
    with postgres_pool.connection() as conn:
        result = conn.execute("SELECT current_database()").fetchone()

        assert result == (settings.postgres_db,)


def test_pgvector_extension(
    postgres_pool: ConnectionPool[Connection[TupleRow]],
) -> None:
    with postgres_pool.connection() as conn:
        result = conn.execute(
            "SELECT extname FROM pg_extension WHERE extname = 'vector'"
        ).fetchone()

        assert result == ("vector",)


def test_vector_distance(
    postgres_pool: ConnectionPool[Connection[TupleRow]],
) -> None:
    with postgres_pool.connection() as conn:
        result = conn.execute("SELECT '[1,0,0]'::vector <=> '[1,0,0]'::vector").fetchone()

        assert result is not None
        assert result[0] == pytest.approx(0.0)
