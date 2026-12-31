from collections import defaultdict
from collections.abc import Sequence

from psycopg import Connection
from psycopg.rows import TupleRow, dict_row

from schemantic.models.schema_metadata import (
    CheckConstraintMetadata,
    UniqueConstraintMetadata,
)

TableKey = tuple[str, str]


CONSTRAINT_QUERY = """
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

    pg_catalog.pg_get_expr(
        con.conbin,
        con.conrelid
    ) AS expression,

    COALESCE(
        i.indnullsnotdistinct,
        FALSE
    ) AS nulls_not_distinct,

    con.condeferrable AS deferrable,
    con.condeferred AS initially_deferred,
    con.convalidated AS validated,
    con.connoinherit AS no_inherit

FROM pg_catalog.pg_constraint con

JOIN pg_catalog.pg_class c
    ON con.conrelid = c.oid

JOIN pg_catalog.pg_namespace n
    ON c.relnamespace = n.oid

LEFT JOIN pg_catalog.pg_index i
    ON con.conindid = i.indexrelid

WHERE n.nspname = ANY(%s)
  AND c.relkind IN ('r', 'p')
  AND con.contype IN ('u', 'c')

ORDER BY
    n.nspname,
    c.relname,
    con.conname
"""


def introspect_constraints(
    conn: Connection[TupleRow],
    schemas: Sequence[str],
) -> tuple[
    dict[TableKey, tuple[UniqueConstraintMetadata, ...]],
    dict[TableKey, tuple[CheckConstraintMetadata, ...]],
]:
    """Discover unique constraints and check constraints."""

    unique_constraints: dict[TableKey, list[UniqueConstraintMetadata]] = defaultdict(list)

    check_constraints: dict[TableKey, list[CheckConstraintMetadata]] = defaultdict(list)

    with conn.cursor(row_factory=dict_row) as cursor:
        cursor.execute(
            CONSTRAINT_QUERY,
            (list(schemas),),
        )

        for row in cursor:
            key = (
                row["schema_name"],
                row["table_name"],
            )

            if row["constraint_type"] == "u":
                constraint = UniqueConstraintMetadata(
                    name=row["constraint_name"],
                    columns=tuple(row["columns"]),
                    nulls_not_distinct=row["nulls_not_distinct"],
                    deferrable=row["deferrable"],
                    initially_deferred=row["initially_deferred"],
                )

                unique_constraints[key].append(constraint)

            elif row["constraint_type"] == "c":
                check = CheckConstraintMetadata(
                    name=row["constraint_name"],
                    columns=tuple(row["columns"]),
                    expression=row["expression"],
                    validated=row["validated"],
                    no_inherit=row["no_inherit"],
                )

                check_constraints[key].append(check)

    return (
        {key: tuple(constraints) for key, constraints in unique_constraints.items()},
        {key: tuple(constraints) for key, constraints in check_constraints.items()},
    )
