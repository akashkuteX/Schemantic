from collections import defaultdict
from collections.abc import Sequence

from psycopg import Connection
from psycopg.rows import TupleRow, dict_row

from schemantic.models.schema_metadata import (
    ForeignKeyMetadata,
    PrimaryKeyMetadata,
)

TableKey = tuple[str, str]


KEY_QUERY = """
SELECT
    n.nspname AS schema_name,
    c.relname AS table_name,
    con.conname AS constraint_name,
    con.contype AS constraint_type,

    ARRAY(
        SELECT a.attname::TEXT
        FROM UNNEST(con.conkey)
            WITH ORDINALITY AS k(attnum, position)
        JOIN pg_catalog.pg_attribute a
            ON a.attrelid = con.conrelid
            AND a.attnum = k.attnum
        ORDER BY k.position
    ) AS columns,

    rn.nspname AS referenced_schema,
    rc.relname AS referenced_table,

    ARRAY(
        SELECT a.attname::TEXT
        FROM UNNEST(con.confkey)
            WITH ORDINALITY AS k(attnum, position)
        JOIN pg_catalog.pg_attribute a
            ON a.attrelid = con.confrelid
            AND a.attnum = k.attnum
        ORDER BY k.position
    ) AS referenced_columns,

    CASE con.confupdtype
        WHEN 'a' THEN 'no_action'
        WHEN 'r' THEN 'restrict'
        WHEN 'c' THEN 'cascade'
        WHEN 'n' THEN 'set_null'
        WHEN 'd' THEN 'set_default'
    END AS on_update,

    CASE con.confdeltype
        WHEN 'a' THEN 'no_action'
        WHEN 'r' THEN 'restrict'
        WHEN 'c' THEN 'cascade'
        WHEN 'n' THEN 'set_null'
        WHEN 'd' THEN 'set_default'
    END AS on_delete,

    CASE con.confmatchtype
        WHEN 's' THEN 'simple'
        WHEN 'f' THEN 'full'
        WHEN 'p' THEN 'partial'
    END AS match_type,

    con.condeferrable AS deferrable,
    con.condeferred AS initially_deferred,
    con.convalidated AS validated

FROM pg_catalog.pg_constraint con

JOIN pg_catalog.pg_class c
    ON con.conrelid = c.oid

JOIN pg_catalog.pg_namespace n
    ON c.relnamespace = n.oid

LEFT JOIN pg_catalog.pg_class rc
    ON con.confrelid = rc.oid

LEFT JOIN pg_catalog.pg_namespace rn
    ON rc.relnamespace = rn.oid

WHERE n.nspname = ANY(%s)
  AND c.relkind IN ('r', 'p')
  AND con.contype IN ('p', 'f')

ORDER BY
    n.nspname,
    c.relname,
    con.conname
"""


def introspect_keys(
    conn: Connection[TupleRow],
    schemas: Sequence[str],
) -> tuple[
    dict[TableKey, PrimaryKeyMetadata],
    dict[TableKey, tuple[ForeignKeyMetadata, ...]],
]:
    """Discover primary and foreign key constraints."""

    primary_keys: dict[TableKey, PrimaryKeyMetadata] = {}

    foreign_keys: dict[TableKey, list[ForeignKeyMetadata]] = defaultdict(list)

    with conn.cursor(row_factory=dict_row) as cursor:
        cursor.execute(
            KEY_QUERY,
            (list(schemas),),
        )

        for row in cursor:
            key = (
                row["schema_name"],
                row["table_name"],
            )

            if row["constraint_type"] == "p":
                primary_keys[key] = PrimaryKeyMetadata(
                    name=row["constraint_name"],
                    columns=tuple(row["columns"]),
                    deferrable=row["deferrable"],
                    initially_deferred=row["initially_deferred"],
                )

            elif row["constraint_type"] == "f":
                foreign_key = ForeignKeyMetadata(
                    name=row["constraint_name"],
                    columns=tuple(row["columns"]),
                    referenced_schema=row["referenced_schema"],
                    referenced_table=row["referenced_table"],
                    referenced_columns=tuple(row["referenced_columns"]),
                    on_update=row["on_update"],
                    on_delete=row["on_delete"],
                    match_type=row["match_type"],
                    deferrable=row["deferrable"],
                    initially_deferred=row["initially_deferred"],
                    validated=row["validated"],
                )

                foreign_keys[key].append(foreign_key)

    return primary_keys, {key: tuple(keys) for key, keys in foreign_keys.items()}
