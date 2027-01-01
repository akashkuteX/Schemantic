from time import perf_counter

from schemantic.semantic.resolver import create_terminology_resolver

QUERIES = (
    "Show net revenue by vendors",
    "What is the on-time delivery rate by shipping carriers?",
    "Show stock on hand across fulfillment centers",
    "Compare gross sales by product brands",
    "Show sales by categories",
    "Show revenue by customer segments",
    "Compare net revenue and gross profit",
    "Show customer orders and payment transactions",
    "Show NET_REVENUE by SUPPLIERS",
    "What is the weather today?",
)


def main() -> None:
    start = perf_counter()

    resolver = create_terminology_resolver()

    initialization_time = perf_counter() - start

    print("Schemantic Terminology Resolver")
    print("=" * 70)

    print(f"Vocabulary size: {resolver.vocabulary_size}")
    print(f"Initialization time: {initialization_time * 1000:.3f} ms")

    for query in QUERIES:
        query_start = perf_counter()

        result = resolver.resolve(query)

        elapsed = perf_counter() - query_start

        print("\n" + "-" * 70)
        print(f"Question: {query}")
        print(f"Normalized: {result.normalized_query}")

        print("\nMatched terminology:")

        if not result.has_matches:
            print("  No recognized terminology")

        for match in result.matches:
            print(f"  {match.phrase}")

            for target in match.targets:
                print(f"    [{target.kind.upper()}] {target.identifier}")

            if match.is_ambiguous:
                print("    WARNING: Ambiguous terminology")

        print(f"\nMetric candidates: {result.metric_candidates}")
        print(f"Table candidates: {result.table_candidates}")
        print(f"Requires clarification: {result.requires_clarification}")
        print(f"Resolution time: {elapsed * 1000:.4f} ms")


if __name__ == "__main__":
    main()
