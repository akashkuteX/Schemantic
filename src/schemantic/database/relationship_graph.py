from collections import defaultdict, deque
from collections.abc import Iterator
from dataclasses import dataclass
from itertools import islice
from typing import Literal

from schemantic.models.schema_metadata import (
    DatabaseMetadata,
    TableMetadata,
)

RelationshipType = Literal[
    "one_to_one",
    "many_to_one",
    "one_to_many",
]


@dataclass(frozen=True, slots=True)
class JoinEdge:
    source_table: str
    target_table: str
    constraint_name: str

    column_pairs: tuple[tuple[str, str], ...]

    relationship: RelationshipType
    validated: bool


@dataclass(frozen=True, slots=True)
class JoinPath:
    source_table: str
    target_table: str
    edges: tuple[JoinEdge, ...]

    @property
    def hops(self) -> int:
        return len(self.edges)

    @property
    def tables(self) -> tuple[str, ...]:
        return (
            self.source_table,
            *(edge.target_table for edge in self.edges),
        )


@dataclass(frozen=True, slots=True)
class PathSearchResult:
    paths: tuple[JoinPath, ...]
    truncated: bool = False


def is_unique_key(
    table: TableMetadata,
    columns: tuple[str, ...],
) -> bool:
    """Determine whether foreign key columns are unique."""

    column_set = set(columns)

    if table.primary_key is not None:
        if set(table.primary_key.columns).issubset(column_set):
            return True

    for constraint in table.unique_constraints:
        if set(constraint.columns).issubset(column_set):
            return True

    # Valid, non-partial unique indexes also establish uniqueness
    for index in table.indexes:
        if (
            index.is_unique
            and index.is_valid
            and index.is_ready
            and index.predicate is None
            and index.key_columns
            and all(column is not None for column in index.key_columns)
            and set(index.key_columns).issubset(column_set)
        ):
            return True

    return False


class RelationshipGraph:
    def __init__(self, metadata: DatabaseMetadata) -> None:
        tables = {table.qualified_name: table for table in metadata.tables}

        if len(tables) != len(metadata.tables):
            raise ValueError("Duplicate table names in metadata")

        adjacency: dict[str, list[JoinEdge]] = {name: [] for name in tables}

        relationship_count = 0

        for table in metadata.tables:
            source = table.qualified_name

            for foreign_key in table.foreign_keys:
                target = foreign_key.referenced_qualified_name

                # Restrict traversal to discovered schemas
                if target not in tables:
                    continue

                pairs = tuple(
                    zip(
                        foreign_key.columns,
                        foreign_key.referenced_columns,
                        strict=True,
                    )
                )

                unique = is_unique_key(
                    table,
                    foreign_key.columns,
                )

                forward = JoinEdge(
                    source_table=source,
                    target_table=target,
                    constraint_name=foreign_key.name,
                    column_pairs=pairs,
                    relationship=("one_to_one" if unique else "many_to_one"),
                    validated=foreign_key.validated,
                )

                reverse = JoinEdge(
                    source_table=target,
                    target_table=source,
                    constraint_name=foreign_key.name,
                    column_pairs=tuple((right, left) for left, right in pairs),
                    relationship=("one_to_one" if unique else "one_to_many"),
                    validated=foreign_key.validated,
                )

                adjacency[source].append(forward)
                adjacency[target].append(reverse)

                relationship_count += 1

        self._adjacency = {
            name: tuple(
                sorted(
                    edges,
                    key=lambda edge: (
                        edge.target_table,
                        edge.constraint_name,
                        edge.column_pairs,
                    ),
                )
            )
            for name, edges in adjacency.items()
        }

        self._relationship_count = relationship_count

    @property
    def table_count(self) -> int:
        return len(self._adjacency)

    @property
    def relationship_count(self) -> int:
        return self._relationship_count

    @property
    def table_names(self) -> tuple[str, ...]:
        return tuple(sorted(self._adjacency))

    def neighbors(self, table: str) -> tuple[JoinEdge, ...]:
        if table not in self._adjacency:
            raise ValueError(f"Unknown table: {table}")

        return self._adjacency[table]

    def find_shortest_paths(
        self,
        source: str,
        target: str,
        max_hops: int = 6,
        max_paths: int = 20,
    ) -> PathSearchResult:
        """Find equally short join paths using BFS."""

        if source not in self._adjacency:
            raise ValueError(f"Unknown source table: {source}")

        if target not in self._adjacency:
            raise ValueError(f"Unknown target table: {target}")

        if max_hops < 0 or max_paths < 1:
            raise ValueError("Invalid path search limits")

        if source == target:
            return PathSearchResult(
                paths=(
                    JoinPath(
                        source_table=source,
                        target_table=target,
                        edges=(),
                    ),
                )
            )

        queue = deque([source])

        distances: dict[str, int] = {
            source: 0,
        }

        predecessors: dict[str, list[JoinEdge]] = defaultdict(list)

        # Discover shortest distances and preserve alternative paths
        while queue:
            current = queue.popleft()
            distance = distances[current]

            if distance >= max_hops:
                continue

            if target in distances and distance >= distances[target]:
                continue

            for edge in self._adjacency[current]:
                next_table = edge.target_table
                next_distance = distance + 1

                known_distance = distances.get(next_table)

                if known_distance is None:
                    distances[next_table] = next_distance
                    predecessors[next_table].append(edge)
                    queue.append(next_table)

                elif known_distance == next_distance:
                    predecessors[next_table].append(edge)

        if target not in distances:
            return PathSearchResult(paths=())

        # Reconstruct paths from the predecessor graph
        def reconstruct(
            current: str,
            reversed_edges: tuple[JoinEdge, ...],
        ) -> Iterator[tuple[JoinEdge, ...]]:
            if current == source:
                yield tuple(reversed(reversed_edges))
                return

            for edge in predecessors[current]:
                yield from reconstruct(
                    edge.source_table,
                    reversed_edges + (edge,),
                )

        discovered = list(
            islice(
                reconstruct(target, ()),
                max_paths + 1,
            )
        )

        paths = tuple(
            JoinPath(
                source_table=source,
                target_table=target,
                edges=edges,
            )
            for edges in discovered[:max_paths]
        )

        return PathSearchResult(
            paths=paths,
            truncated=len(discovered) > max_paths,
        )
