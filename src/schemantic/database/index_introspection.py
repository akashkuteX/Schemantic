from collections import defaultdict
from collections.abc import Sequence

from psycopg import Connection
from psycopg.rows import TupleRow, dict_row

from schemantic.models.schema_metadata import IndexMetadata

TableKey = tuple[str, str]


INDEX_QUERY = """
SELECT
    n.nspname AS schema_name,
    c.relname AS table_name,
    ic.relname AS index_name,
    am.amname AS method,

    ARRAY(
        SELECT a.attname::TEXT
        FROM UNNEST(i.indkey)
            WITH ORDINALITY AS k(attnum, position)
        LEFT JOIN pg_catalog.pg_attribute a
            ON a.attrelid = i.indrelid
            AND a.attnum = k.attnum
        WHERE k.position <= i.indnkeyatts
        ORDER BY k.position
    ) AS key_columns,

    ARRAY(
        SELECT pg_catalog.pg_get_indexdef(
            i.indexrelid,
            positions.number,
            FALSE
        )
        FROM GENERATE_SERIES(
            1,
            i.indnkeyatts::INTEGER
        ) AS positions(number)
        ORDER BY positions.number
    ) AS key_definitions,

    ARRAY(
        SELECT a.attname::TEXT
        FROM UNNEST(i.indkey)
            WITH ORDINALITY AS k(attnum, position)
        JOIN pg_catalog.pg_attribute a
            ON a.attrelid = i.indrelid
            AND a.attnum = k.attnum
        WHERE k.position > i.indnkeyatts
        ORDER BY k.position
    ) AS included_columns,

    i.indisunique AS is_unique,
    i.indisprimary AS is_primary,
    i.indisvalid AS is_valid,
    i.indisready AS is_ready,
    i.indnullsnotdistinct AS nulls_not_distinct,

    pg_catalog.pg_get_expr(
        i.indpred,
        i.indrelid
    ) AS predicate,

    con.conname AS backing_constraint,

    pg_catalog.pg_get_indexdef(
        i.indexrelid
    ) AS definition

FROM pg_catalog.pg_index i

JOIN pg_catalog.pg_class c
    ON i.indrelid = c.oid

JOIN pg_catalog.pg_namespace n
    ON c.relnamespace = n.oid

JOIN pg_catalog.pg_class ic
    ON i.indexrelid = ic.oid

JOIN pg_catalog.pg_am am
    ON ic.relam = am.oid

LEFT JOIN pg_catalog.pg_constraint con
    ON con.conindid = ic.oid
    AND con.conrelid = c.oid
    AND con.contype IN ('p', 'u', 'x')

WHERE n.nspname = ANY(%s)
  AND c.relkind IN ('r', 'p')

ORDER BY
    n.nspname,
    c.relname,
    ic.relname
"""


def introspect_indexes(
    conn: Connection[TupleRow],
    schemas: Sequence[str],
) -> dict[TableKey, tuple[IndexMetadata, ...]]:
    """Discover database indexes and index definitions."""

    indexes: dict[TableKey, list[IndexMetadata]] = defaultdict(list)

    with conn.cursor(row_factory=dict_row) as cursor:
        cursor.execute(
            INDEX_QUERY,
            (list(schemas),),
        )

        for row in cursor:
            key = (
                row["schema_name"],
                row["table_name"],
            )

            index = IndexMetadata(
                name=row["index_name"],
                method=row["method"],
                key_columns=tuple(row["key_columns"]),
                key_definitions=tuple(row["key_definitions"]),
                included_columns=tuple(row["included_columns"]),
                is_unique=row["is_unique"],
                is_primary=row["is_primary"],
                is_valid=row["is_valid"],
                is_ready=row["is_ready"],
                nulls_not_distinct=row["nulls_not_distinct"],
                predicate=row["predicate"],
                backing_constraint=row["backing_constraint"],
                definition=row["definition"],
            )

            indexes[key].append(index)

    return {key: tuple(table_indexes) for key, table_indexes in indexes.items()}
