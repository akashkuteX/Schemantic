from time import perf_counter

from schemantic.core.config import get_settings
from schemantic.database.connection import create_connection_pool
from schemantic.database.introspection import introspect_database


def main() -> None:
    settings = get_settings()

    with create_connection_pool(settings) as pool:
        pool.wait(timeout=10)

        with pool.connection() as conn:
            start = perf_counter()

            metadata = introspect_database(conn)

            elapsed = perf_counter() - start

    print(f"Database: {metadata.database_name}")
    print(f"Schemas: {', '.join(metadata.schema_names)}")
    print(f"Tables: {len(metadata.tables)}")

    total_columns = sum(len(table.columns) for table in metadata.tables)

    print(f"Columns: {total_columns}")

    primary_key_count = sum(table.primary_key is not None for table in metadata.tables)

    foreign_key_count = sum(len(table.foreign_keys) for table in metadata.tables)

    print(f"Primary keys: {primary_key_count}")
    print(f"Foreign keys: {foreign_key_count}")

    unique_count = sum(len(table.unique_constraints) for table in metadata.tables)

    check_count = sum(len(table.check_constraints) for table in metadata.tables)

    index_count = sum(len(table.indexes) for table in metadata.tables)

    print(f"Unique constraints: {unique_count}")
    print(f"Check constraints: {check_count}")
    print(f"Indexes: {index_count}")

    print("\nDiscovered tables")

    for table in metadata.tables:
        print(
            f"{table.qualified_name}: "
            f"{len(table.columns)} columns, "
            f"~{table.estimated_row_count} rows"
        )

    print("\nOrders table metadata")

    orders = next(table for table in metadata.tables if table.table_name == "orders")

    print(orders.model_dump_json(indent=2))

    print(f"\nIntrospection time: {elapsed:.4f} seconds")


if __name__ == "__main__":
    main()
