import argparse
from pathlib import Path
from time import perf_counter

from schemantic.core.config import get_settings
from schemantic.database.connection import create_connection_pool
from schemantic.database.introspection import introspect_database
from schemantic.database.schema_snapshot import (
    create_snapshot,
    load_snapshot,
    save_snapshot,
)


def main() -> None:
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/schema_snapshot.json"),
    )

    args = parser.parse_args()

    settings = get_settings()

    with create_connection_pool(settings) as pool:
        pool.wait(timeout=10)

        with pool.connection() as conn:
            start = perf_counter()

            metadata = introspect_database(conn)

            introspection_time = perf_counter() - start

    start = perf_counter()

    snapshot = create_snapshot(metadata)

    fingerprint_time = perf_counter() - start

    print(f"Database: {metadata.database_name}")
    print(f"Tables: {len(metadata.tables)}")
    print(f"Fingerprint: {snapshot.fingerprint}")

    if args.output.exists():
        previous = load_snapshot(args.output)

        print(f"Previous fingerprint: {previous.fingerprint}")

        if snapshot.fingerprint == previous.fingerprint:
            print("Schema is unchanged.")
        else:
            print("Schema change detected.")
    else:
        print("First schema snapshot created.")

    save_snapshot(snapshot, args.output)

    print(f"Snapshot saved: {args.output}")
    print(f"Introspection time: {introspection_time:.6f} seconds")
    print(f"Fingerprint time: {fingerprint_time:.6f} seconds")


if __name__ == "__main__":
    main()
