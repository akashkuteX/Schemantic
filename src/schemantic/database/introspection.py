from collections import defaultdict
from collections.abc import Sequence

from psycopg import Connection
from psycopg.rows import TupleRow, dict_row

from schemantic.database.constraint_introspection import introspect_constraints
from schemantic.database.index_introspection import introspect_indexes
from schemantic.database.key_introspection import introspect_keys
from schemantic.models.schema_metadata import (
    ColumnMetadata,
    DatabaseMetadata,
    TableMetadata,
)

TABLE_QUERY = """
SELECT
    n.nspname AS schema_name,
    c.relname AS table_name,

    CASE c.relkind
        WHEN 'r' THEN 'table'
        WHEN 'p' THEN 'partitioned_table'
    END AS table_type,

    obj_description(c.oid, 'pg_class') AS description,

    CASE
        WHEN c.reltuples >= 0
            THEN c.reltuples::BIGINT
        ELSE NULL
    END AS estimated_row_count

FROM pg_catalog.pg_class c

JOIN pg_catalog.pg_namespace n
    ON c.relnamespace = n.oid

WHERE n.nspname = ANY(%s)
  AND c.relkind IN ('r', 'p')

ORDER BY n.nspname, c.relname
"""


COLUMN_QUERY = """
SELECT
    n.nspname AS schema_name,
    c.relname AS table_name,
    a.attname AS column_name,
    a.attnum AS ordinal_position,

    pg_catalog.format_type(
        a.atttypid,
        a.atttypmod
    ) AS data_type,

    NOT a.attnotnull AS nullable,

    CASE
        WHEN a.attgenerated = ''
         AND a.attidentity = ''
        THEN pg_catalog.pg_get_expr(
            ad.adbin,
            ad.adrelid
        )
        ELSE NULL
    END AS default_expression,

    CASE a.attidentity
        WHEN 'a' THEN 'always'
        WHEN 'd' THEN 'by_default'
        ELSE NULL
    END AS identity,

    CASE
        WHEN a.attgenerated <> ''
        THEN pg_catalog.pg_get_expr(
            ad.adbin,
            ad.adrelid
        )
        ELSE NULL
    END AS generation_expression,

    col_description(
        c.oid,
        a.attnum
    ) AS description,

    ARRAY(
        SELECT e.enumlabel::TEXT
        FROM pg_catalog.pg_enum e
        WHERE e.enumtypid = a.atttypid
        ORDER BY e.enumsortorder
    ) AS enum_values

FROM pg_catalog.pg_attribute a

JOIN pg_catalog.pg_class c
    ON a.attrelid = c.oid

JOIN pg_catalog.pg_namespace n
    ON c.relnamespace = n.oid

LEFT JOIN pg_catalog.pg_attrdef ad
    ON ad.adrelid = c.oid
    AND ad.adnum = a.attnum

WHERE n.nspname = ANY(%s)
  AND c.relkind IN ('r', 'p')
  AND a.attnum > 0
  AND NOT a.attisdropped

ORDER BY
    n.nspname,
    c.relname,
    a.attnum
"""


def introspect_database(
    conn: Connection[TupleRow],
    schemas: Sequence[str] = ("business",),
) -> DatabaseMetadata:
    """Discover complete structural database metadata."""

    schema_names = tuple(dict.fromkeys(schemas))

    if not schema_names:
        raise ValueError("At least one schema must be specified")

    result = conn.execute("SELECT current_database()").fetchone()

    if result is None:
        raise RuntimeError("Unable to determine database name")

    database_name = str(result[0])

    columns_by_table: dict[tuple[str, str], list[ColumnMetadata]] = defaultdict(list)

    with conn.cursor(row_factory=dict_row) as cursor:
        # Discover tables
        cursor.execute(
            TABLE_QUERY,
            (list(schema_names),),
        )

        table_rows = cursor.fetchall()

        # Discover columns
        cursor.execute(
            COLUMN_QUERY,
            (list(schema_names),),
        )

        for row in cursor:
            key = (
                row["schema_name"],
                row["table_name"],
            )

            column = ColumnMetadata(
                name=row["column_name"],
                ordinal_position=row["ordinal_position"],
                data_type=row["data_type"],
                nullable=row["nullable"],
                default_expression=row["default_expression"],
                identity=row["identity"],
                generation_expression=row["generation_expression"],
                description=row["description"],
                enum_values=tuple(row["enum_values"]),
            )

            columns_by_table[key].append(column)

    # Discover primary and foreign keys
    primary_keys, foreign_keys = introspect_keys(
        conn,
        schema_names,
    )

    # Discover unique and check constraints
    unique_constraints, check_constraints = introspect_constraints(
        conn,
        schema_names,
    )

    # Discover indexes
    indexes = introspect_indexes(
        conn,
        schema_names,
    )

    # Assemble complete table metadata
    tables: list[TableMetadata] = []

    for row in table_rows:
        key = (
            row["schema_name"],
            row["table_name"],
        )

        table = TableMetadata(
            schema_name=row["schema_name"],
            table_name=row["table_name"],
            table_type=row["table_type"],
            description=row["description"],
            estimated_row_count=row["estimated_row_count"],
            columns=tuple(columns_by_table.get(key, [])),
            primary_key=primary_keys.get(key),
            foreign_keys=foreign_keys.get(key, ()),
            unique_constraints=unique_constraints.get(key, ()),
            check_constraints=check_constraints.get(key, ()),
            indexes=indexes.get(key, ()),
        )

        tables.append(table)

    return DatabaseMetadata(
        database_name=database_name,
        schema_names=schema_names,
        tables=tuple(tables),
    )
