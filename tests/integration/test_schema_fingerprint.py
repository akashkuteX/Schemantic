import pytest
from psycopg import Connection
from psycopg.rows import TupleRow
from psycopg_pool import ConnectionPool

from schemantic.database.introspection import introspect_database
from schemantic.database.schema_snapshot import fingerprint_schema

pytestmark = pytest.mark.integration


def get_temp_schema(
    conn: Connection[TupleRow],
) -> str:
    result = conn.execute(
        """
        SELECT nspname
        FROM pg_catalog.pg_namespace
        WHERE oid = pg_my_temp_schema()
        """
    ).fetchone()

    if result is None:
        raise RuntimeError("Temporary schema not found")

    return str(result[0])


def test_business_fingerprint_stability(
    postgres_pool: ConnectionPool[Connection[TupleRow]],
) -> None:
    with postgres_pool.connection() as conn:
        first = introspect_database(conn)
        second = introspect_database(conn)

    assert fingerprint_schema(first) == fingerprint_schema(second)


def test_data_changes_preserve_fingerprint(
    postgres_pool: ConnectionPool[Connection[TupleRow]],
) -> None:
    with postgres_pool.connection() as conn:
        conn.execute(
            """
            CREATE TEMP TABLE fingerprint_data_test (
                id BIGINT PRIMARY KEY,
                name TEXT NOT NULL
            ) ON COMMIT DROP
            """
        )

        schema = get_temp_schema(conn)

        before = fingerprint_schema(introspect_database(conn, schemas=(schema,)))

        conn.execute(
            """
            INSERT INTO fingerprint_data_test (id, name)
            SELECT i, 'Record ' || i
            FROM GENERATE_SERIES(1, 1000) AS i
            """
        )

        conn.execute("ANALYZE fingerprint_data_test")

        after = fingerprint_schema(introspect_database(conn, schemas=(schema,)))

        assert before == after


def test_schema_changes_modify_fingerprint(
    postgres_pool: ConnectionPool[Connection[TupleRow]],
) -> None:
    with postgres_pool.connection() as conn:
        conn.execute(
            """
            CREATE TEMP TABLE fingerprint_ddl_test (
                id BIGINT PRIMARY KEY,
                name TEXT NOT NULL
            ) ON COMMIT DROP
            """
        )

        schema = get_temp_schema(conn)

        original = fingerprint_schema(introspect_database(conn, schemas=(schema,)))

        # Adding a column changes the fingerprint
        conn.execute(
            """
            ALTER TABLE fingerprint_ddl_test
            ADD COLUMN score INTEGER
            """
        )

        after_column = fingerprint_schema(introspect_database(conn, schemas=(schema,)))

        assert original != after_column

        # Adding an index changes the fingerprint
        conn.execute(
            """
            CREATE INDEX fingerprint_score_idx
            ON fingerprint_ddl_test(score)
            """
        )

        after_index = fingerprint_schema(introspect_database(conn, schemas=(schema,)))

        assert after_column != after_index

        # Adding a constraint changes the fingerprint
        conn.execute(
            """
            ALTER TABLE fingerprint_ddl_test
            ADD CONSTRAINT chk_fingerprint_score
            CHECK (score >= 0)
            """
        )

        after_constraint = fingerprint_schema(introspect_database(conn, schemas=(schema,)))

        assert after_index != after_constraint
