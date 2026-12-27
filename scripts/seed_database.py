import argparse
from time import perf_counter

from schemantic.core.config import get_settings
from schemantic.database.connection import create_connection_pool
from schemantic.database.seeding.catalog import seed_catalog
from schemantic.database.seeding.config import SeedConfig


def main() -> None:
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--profile",
        choices=["smoke", "full"],
        default="smoke",
    )

    args = parser.parse_args()

    config = SeedConfig.smoke() if args.profile == "smoke" else SeedConfig()

    settings = get_settings()
    start = perf_counter()

    print(f"Starting {args.profile} data generation")

    with create_connection_pool(settings) as pool:
        pool.wait(timeout=10)

        with pool.connection() as conn:
            stats = seed_catalog(conn, config)

            for table, count in stats.items():
                print(f"{table}: {count:,} records")

            conn.rollback()
            print("Preview completed. Data changes rolled back.")

    elapsed = perf_counter() - start

    print(f"Generation time: {elapsed:.2f} seconds")


if __name__ == "__main__":
    main()
