import pytest
from psycopg import Connection
from psycopg.rows import TupleRow
from psycopg_pool import ConnectionPool

from schemantic.database.seeding.bulk import copy_rows

pytestmark = pytest.mark.integration


def test_copy_rows(
    postgres_pool: ConnectionPool[Connection[TupleRow]],
) -> None:
    with postgres_pool.connection() as conn:
        conn.execute(
            """
            CREATE TEMP TABLE seed_copy_test (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL
            ) ON COMMIT DROP
            """
        )

        rows = ((i, f"Record {i}") for i in range(1, 1001))

        inserted = copy_rows(
            conn,
            table="seed_copy_test",
            columns=["id", "name"],
            rows=rows,
            schema="pg_temp",
        )

        result = conn.execute("SELECT COUNT(*) FROM seed_copy_test").fetchone()

        assert inserted == 1000
        assert result == (1000,)
