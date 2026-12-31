from time import perf_counter

from schemantic.core.config import get_settings
from schemantic.database.connection import create_connection_pool
from schemantic.database.introspection import introspect_database
from schemantic.database.relationship_graph import RelationshipGraph


def main() -> None:
    settings = get_settings()

    with create_connection_pool(settings) as pool:
        pool.wait(timeout=10)

        with pool.connection() as conn:
            metadata = introspect_database(conn)

    start = perf_counter()

    graph = RelationshipGraph(metadata)

    elapsed = perf_counter() - start

    print(f"Tables: {graph.table_count}")
    print(f"Relationships: {graph.relationship_count}")
    print(f"Graph construction: {elapsed:.6f} seconds")

    examples = [
        ("business.customers", "business.products"),
        ("business.customer_segments", "business.categories"),
        ("business.order_items", "business.payments"),
    ]

    for source, target in examples:
        start = perf_counter()

        result = graph.find_shortest_paths(source, target)

        elapsed = perf_counter() - start

        print(f"\nSource: {source}")
        print(f"Target: {target}")
        print(f"Search time: {elapsed:.6f} seconds")
        print(f"Paths found: {len(result.paths)}")

        for path in result.paths:
            print(f"\nHops: {path.hops}")
            print(" -> ".join(path.tables))

            for edge in path.edges:
                for left, right in edge.column_pairs:
                    print(
                        f"  {edge.source_table}.{left} = "
                        f"{edge.target_table}.{right} "
                        f"({edge.relationship})"
                    )

        if result.truncated:
            print("Additional shortest paths exist.")


if __name__ == "__main__":
    main()
