import argparse
from collections.abc import Callable
from time import perf_counter

from psycopg import Connection
from psycopg.rows import TupleRow

from schemantic.core.config import get_settings
from schemantic.database.connection import create_connection_pool
from schemantic.database.seeding.catalog import seed_catalog
from schemantic.database.seeding.config import SeedConfig
from schemantic.database.seeding.customers import seed_customers
from schemantic.database.seeding.finance import seed_finance
from schemantic.database.seeding.inventory import seed_inventory
from schemantic.database.seeding.logistics import seed_shipments
from schemantic.database.seeding.marketing import seed_marketing
from schemantic.database.seeding.order_items import seed_order_items
from schemantic.database.seeding.reviews import seed_reviews
from schemantic.database.seeding.sales import seed_orders
from schemantic.database.seeding.validation import validate_dataset

SeedStage = Callable[
    [Connection[TupleRow], SeedConfig],
    dict[str, int],
]


def main() -> None:
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--profile",
        choices=["smoke", "full"],
        default="smoke",
    )

    parser.add_argument(
        "--apply",
        action="store_true",
        help="Persist the generated dataset after validation",
    )

    args = parser.parse_args()

    config = SeedConfig.smoke() if args.profile == "smoke" else SeedConfig()

    settings = get_settings()
    start = perf_counter()

    stages: list[tuple[str, SeedStage]] = [
        ("Product catalog", seed_catalog),
        ("Customers and addresses", seed_customers),
        ("Marketing", seed_marketing),
        ("Orders and status history", seed_orders),
        ("Order items", seed_order_items),
        ("Payments and refunds", seed_finance),
        ("Warehouses and inventory", seed_inventory),
        ("Shipments", seed_shipments),
        ("Product reviews", seed_reviews),
    ]

    stats: dict[str, int] = {}

    mode = "APPLY" if args.apply else "PREVIEW"

    print(f"Profile: {args.profile}", flush=True)
    print(f"Mode: {mode}", flush=True)

    with create_connection_pool(settings) as pool:
        pool.wait(timeout=10)

        with pool.connection() as conn:
            for name, generator in stages:
                stage_start = perf_counter()

                print(f"\nGenerating {name}...", flush=True)

                stage_stats = generator(conn, config)
                stats.update(stage_stats)

                stage_elapsed = perf_counter() - stage_start

                print(
                    f"Completed in {stage_elapsed:.2f} seconds",
                    flush=True,
                )

                for table, count in stage_stats.items():
                    print(f"  {table}: {count:,} records")

            validation_start = perf_counter()

            actual_counts = validate_dataset(
                conn,
                config,
                stats,
            )

            validation_elapsed = perf_counter() - validation_start

            print(f"Validation time: {validation_elapsed:.2f} seconds")

            print(f"\nTotal tables: {len(actual_counts)}")
            print(f"Total records: {sum(actual_counts.values()):,}")

            if args.apply:
                conn.commit()
                print("Dataset persisted successfully.")
            else:
                conn.rollback()
                print("Preview completed. Data changes rolled back.")

    elapsed = perf_counter() - start

    print(f"Total execution time: {elapsed:.2f} seconds")


if __name__ == "__main__":
    main()
