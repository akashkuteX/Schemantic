from schemantic.core.config import get_settings
from schemantic.database.connection import create_connection_pool
from schemantic.database.introspection import introspect_database
from schemantic.semantic.catalog import (
    load_catalog,
    validate_catalog,
)


def main() -> None:
    catalog = load_catalog()

    settings = get_settings()

    with create_connection_pool(settings) as pool:
        pool.wait(timeout=10)

        with pool.connection() as conn:
            metadata = introspect_database(conn)

    validate_catalog(catalog, metadata)

    print(f"Business: {catalog.business_name}")
    print(f"Catalog version: {catalog.catalog_version}")
    print(f"Metrics: {len(catalog.metrics)}")
    print(f"Dataset cutoff: {catalog.dataset_as_of}")
    print("Schema reference validation: PASS")

    for metric in catalog.metrics:
        print(f"\n{metric.display_name}")
        print(f"  ID: {metric.metric_id}")
        print(f"  Grain: {metric.grain}")
        print(f"  Calculation: {metric.calculation}")
        print(f"  Required columns: {len(metric.required_columns)}")

        for rule in metric.filters:
            print(f"  Filter: {rule}")


if __name__ == "__main__":
    main()
