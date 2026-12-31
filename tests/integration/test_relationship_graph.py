import pytest
from psycopg import Connection
from psycopg.rows import TupleRow
from psycopg_pool import ConnectionPool

from schemantic.database.introspection import introspect_database
from schemantic.database.relationship_graph import RelationshipGraph

pytestmark = pytest.mark.integration


@pytest.fixture
def graph(
    postgres_pool: ConnectionPool[Connection[TupleRow]],
) -> RelationshipGraph:
    with postgres_pool.connection() as conn:
        return RelationshipGraph(introspect_database(conn))


def test_relationship_count(graph: RelationshipGraph) -> None:
    assert graph.table_count == 20
    assert graph.relationship_count == 24


def test_direct_relationship(graph: RelationshipGraph) -> None:
    result = graph.find_shortest_paths(
        "business.orders",
        "business.customers",
    )

    assert len(result.paths) == 1

    path = result.paths[0]

    assert path.hops == 1

    assert path.edges[0].column_pairs == (("customer_id", "customer_id"),)

    assert path.edges[0].relationship == "many_to_one"


def test_reverse_relationship(graph: RelationshipGraph) -> None:
    result = graph.find_shortest_paths(
        "business.customers",
        "business.orders",
    )

    assert result.paths[0].edges[0].relationship == "one_to_many"


def test_multi_hop_path(graph: RelationshipGraph) -> None:
    result = graph.find_shortest_paths(
        "business.customers",
        "business.products",
    )

    assert result.paths[0].tables == (
        "business.customers",
        "business.orders",
        "business.order_items",
        "business.products",
    )

    assert result.paths[0].hops == 3


def test_multiple_shortest_paths(graph: RelationshipGraph) -> None:
    result = graph.find_shortest_paths(
        "business.order_items",
        "business.payments",
    )

    assert len(result.paths) == 2

    assert all(path.hops == 2 for path in result.paths)


def test_path_limit(graph: RelationshipGraph) -> None:
    result = graph.find_shortest_paths(
        "business.customers",
        "business.products",
        max_hops=2,
    )

    assert result.paths == ()


def test_unknown_table(graph: RelationshipGraph) -> None:
    with pytest.raises(ValueError):
        graph.find_shortest_paths(
            "business.unknown",
            "business.orders",
        )


def test_same_table(graph: RelationshipGraph) -> None:
    result = graph.find_shortest_paths(
        "business.orders",
        "business.orders",
    )

    assert result.paths[0].hops == 0
