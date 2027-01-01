from time import perf_counter

from schemantic.core.config import get_settings
from schemantic.database.connection import create_connection_pool
from schemantic.database.introspection import introspect_database
from schemantic.semantic.glossary import (
    load_glossary,
    validate_glossary,
)


def main() -> None:
    start = perf_counter()

    glossary = load_glossary()

    load_elapsed = perf_counter() - start

    with create_connection_pool(get_settings()) as pool:
        pool.wait(timeout=10)

        with pool.connection() as conn:
            metadata = introspect_database(conn)

    validation_start = perf_counter()

    validate_glossary(glossary, metadata)

    validation_elapsed = perf_counter() - validation_start

    alias_count = sum(len(table.aliases) for table in glossary.tables)

    column_count = sum(len(table.columns) for table in glossary.tables)

    note_count = sum(len(table.notes) for table in glossary.tables)

    print("Schemantic Business Glossary")
    print("-" * 70)

    print(f"Glossary version: {glossary.glossary_version}")
    print(f"Business tables: {len(glossary.tables)}")
    print(f"Business aliases: {alias_count}")
    print(f"Column definitions: {column_count}")
    print(f"Business rules and notes: {note_count}")
    print("Schema validation: PASS")

    print("\nTable definitions")
    print("-" * 70)

    for table in glossary.tables:
        print(f"\n{table.table_name}")
        print(f"  Description: {table.description}")
        print(f"  Grain: {table.grain}")
        print(f"  Aliases: {', '.join(table.aliases)}")
        print(f"  Documented columns: {len(table.columns)}")

    print("\nPerformance")
    print("-" * 70)

    print(f"Glossary loading: {load_elapsed * 1000:.3f} ms")
    print(f"Schema validation: {validation_elapsed * 1000:.3f} ms")


if __name__ == "__main__":
    main()
