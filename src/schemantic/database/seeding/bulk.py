from collections.abc import Iterable, Sequence

from psycopg import Connection, sql
from psycopg.rows import TupleRow


def copy_rows(
    conn: Connection[TupleRow],
    table: str,
    columns: Sequence[str],
    rows: Iterable[Sequence[object]],
    *,
    schema: str = "business",
) -> int:
    """Stream rows into PostgreSQL using the COPY protocol."""

    if not columns:
        raise ValueError("At least one column is required")

    query = sql.SQL("COPY {} ({}) FROM STDIN").format(
        sql.Identifier(schema, table),
        sql.SQL(", ").join(sql.Identifier(column) for column in columns),
    )

    count = 0

    with conn.cursor() as cursor:
        with cursor.copy(query) as copy:
            for row in rows:
                copy.write_row(row)
                count += 1

    return count
