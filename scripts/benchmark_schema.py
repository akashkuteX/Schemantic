import argparse
from math import ceil
from statistics import median
from time import perf_counter

from schemantic.core.config import get_settings
from schemantic.database.connection import create_connection_pool
from schemantic.database.introspection import introspect_database
from schemantic.database.relationship_graph import RelationshipGraph
from schemantic.database.schema_snapshot import fingerprint_schema


def percentile_95(values: list[float]) -> float:
    ordered = sorted(values)

    index = ceil(0.95 * len(ordered)) - 1

    return ordered[index]


def main() -> None:
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--runs",
        type=int,
        default=20,
    )

    parser.add_argument(
        "--warmup",
        type=int,
        default=3,
    )

    args = parser.parse_args()

    if args.runs < 1 or args.warmup < 0:
        parser.error("Invalid benchmark configuration")

    timings: dict[str, list[float]] = {
        "Introspection": [],
        "Fingerprinting": [],
        "Graph construction": [],
        "Join path search": [],
        "Complete pipeline": [],
    }

    baseline: str | None = None

    settings = get_settings()

    with create_connection_pool(settings) as pool:
        pool.wait(timeout=10)

        with pool.connection() as conn:
            for iteration in range(args.warmup + args.runs):
                pipeline_start = perf_counter()

                # Database introspection
                start = perf_counter()

                metadata = introspect_database(conn)

                introspection_ms = (perf_counter() - start) * 1000

                # Schema fingerprinting
                start = perf_counter()

                fingerprint = fingerprint_schema(metadata)

                fingerprint_ms = (perf_counter() - start) * 1000

                # Verify fingerprint consistency
                if baseline is None:
                    baseline = fingerprint

                elif fingerprint != baseline:
                    raise RuntimeError("Schema changed during benchmark")

                # Relationship graph construction
                start = perf_counter()

                graph = RelationshipGraph(metadata)

                graph_ms = (perf_counter() - start) * 1000

                # Multi-hop join path discovery
                start = perf_counter()

                result = graph.find_shortest_paths(
                    "business.customer_segments",
                    "business.categories",
                )

                search_ms = (perf_counter() - start) * 1000

                if not result.paths:
                    raise RuntimeError("Join path not found")

                pipeline_ms = (perf_counter() - pipeline_start) * 1000

                # Exclude warm-up iterations from measurements
                if iteration < args.warmup:
                    continue

                timings["Introspection"].append(introspection_ms)

                timings["Fingerprinting"].append(fingerprint_ms)

                timings["Graph construction"].append(graph_ms)

                timings["Join path search"].append(search_ms)

                timings["Complete pipeline"].append(pipeline_ms)

    print("\nSchema pipeline benchmark")
    print(f"Warm-up iterations: {args.warmup}")
    print(f"Measured iterations: {args.runs}")
    print(f"Fingerprint: {baseline}")
    print("Fingerprint consistency: PASS")

    print()

    print(f"{'Component':<25}{'Min (ms)':>12}{'P50 (ms)':>12}{'P95 (ms)':>12}{'Max (ms)':>12}")

    print("-" * 73)

    for name, values in timings.items():
        print(
            f"{name:<25}"
            f"{min(values):>12.3f}"
            f"{median(values):>12.3f}"
            f"{percentile_95(values):>12.3f}"
            f"{max(values):>12.3f}"
        )


if __name__ == "__main__":
    main()
