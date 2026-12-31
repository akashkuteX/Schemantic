import pytest
from psycopg import Connection
from psycopg.rows import TupleRow
from psycopg_pool import ConnectionPool

from schemantic.database.introspection import introspect_database

pytestmark = pytest.mark.integration


def test_business_schema(
    postgres_pool: ConnectionPool[Connection[TupleRow]],
) -> None:
    with postgres_pool.connection() as conn:
        metadata = introspect_database(conn)

    assert len(metadata.tables) == 20

    assert all(table.primary_key is not None for table in metadata.tables)

    orders = next(table for table in metadata.tables if table.table_name == "orders")

    assert orders.primary_key is not None
    assert orders.primary_key.columns == ("order_id",)

    assert any(
        fk.columns == ("customer_id",)
        and fk.referenced_table == "customers"
        and fk.referenced_columns == ("customer_id",)
        for fk in orders.foreign_keys
    )


def test_composite_keys(
    postgres_pool: ConnectionPool[Connection[TupleRow]],
) -> None:
    with postgres_pool.connection() as conn:
        conn.execute(
            """
            CREATE TEMP TABLE metadata_parent (
                entity_id INTEGER,
                tenant_id INTEGER,
                PRIMARY KEY (tenant_id, entity_id)
            ) ON COMMIT DROP
            """
        )

        conn.execute(
            """
            CREATE TEMP TABLE metadata_child (
                entity_ref INTEGER,
                tenant_ref INTEGER,
                FOREIGN KEY (tenant_ref, entity_ref)
                    REFERENCES metadata_parent (
                        tenant_id,
                        entity_id
                    )
                    ON DELETE CASCADE
            ) ON COMMIT DROP
            """
        )

        result = conn.execute(
            """
            SELECT nspname
            FROM pg_catalog.pg_namespace
            WHERE oid = pg_my_temp_schema()
            """
        ).fetchone()

        assert result is not None

        metadata = introspect_database(
            conn,
            schemas=(str(result[0]),),
        )

        parent = next(table for table in metadata.tables if table.table_name == "metadata_parent")

        child = next(table for table in metadata.tables if table.table_name == "metadata_child")

        assert parent.primary_key is not None

        assert parent.primary_key.columns == (
            "tenant_id",
            "entity_id",
        )

        foreign_key = child.foreign_keys[0]

        assert foreign_key.columns == (
            "tenant_ref",
            "entity_ref",
        )

        assert foreign_key.referenced_columns == (
            "tenant_id",
            "entity_id",
        )

        assert foreign_key.on_delete == "cascade"


def test_business_constraints(
    postgres_pool: ConnectionPool[Connection[TupleRow]],
) -> None:
    with postgres_pool.connection() as conn:
        metadata = introspect_database(conn)

    tables = {table.table_name: table for table in metadata.tables}

    inventory = tables["inventory"]

    assert any(
        constraint.columns == ("warehouse_id", "product_id")
        for constraint in inventory.unique_constraints
    )

    categories = tables["categories"]

    assert any(constraint.nulls_not_distinct for constraint in categories.unique_constraints)

    order_items = tables["order_items"]

    assert any(
        constraint.name == "chk_order_item_quantity" for constraint in order_items.check_constraints
    )

    addresses = tables["addresses"]

    partial_index = next(
        index for index in addresses.indexes if index.name == "uq_customer_default_shipping"
    )

    assert partial_index.is_unique
    assert partial_index.key_columns == ("customer_id",)
    assert partial_index.predicate is not None
    assert partial_index.backing_constraint is None


def test_expression_index(
    postgres_pool: ConnectionPool[Connection[TupleRow]],
) -> None:
    with postgres_pool.connection() as conn:
        conn.execute(
            """
            CREATE TEMP TABLE metadata_index_test (
                first_name TEXT,
                email TEXT,
                active BOOLEAN
            ) ON COMMIT DROP
            """
        )

        conn.execute(
            """
            CREATE UNIQUE INDEX metadata_expression_idx
            ON metadata_index_test (LOWER(email))
            INCLUDE (first_name)
            WHERE active
            """
        )

        result = conn.execute(
            """
            SELECT nspname
            FROM pg_catalog.pg_namespace
            WHERE oid = pg_my_temp_schema()
            """
        ).fetchone()

        assert result is not None

        metadata = introspect_database(
            conn,
            schemas=(str(result[0]),),
        )

        table = next(
            table for table in metadata.tables if table.table_name == "metadata_index_test"
        )

        index = table.indexes[0]

        assert index.is_unique
        assert index.key_columns == (None,)
        assert "lower(email)" in index.key_definitions[0].lower()
        assert index.included_columns == ("first_name",)
        assert index.predicate is not None
