from dataclasses import dataclass
from typing import Literal

EntityKind = Literal["metric", "table"]


@dataclass(frozen=True, slots=True, order=True)
class TermTarget:
    kind: EntityKind
    identifier: str


@dataclass(frozen=True, slots=True)
class TermMatch:
    phrase: str
    start_token: int
    end_token: int
    targets: tuple[TermTarget, ...]

    @property
    def metric_ids(self) -> tuple[str, ...]:
        return tuple(target.identifier for target in self.targets if target.kind == "metric")

    @property
    def table_names(self) -> tuple[str, ...]:
        return tuple(target.identifier for target in self.targets if target.kind == "table")

    @property
    def is_ambiguous(self) -> bool:
        return len(self.metric_ids) > 1 or len(self.table_names) > 1


@dataclass(frozen=True, slots=True)
class TerminologyResolution:
    query: str
    normalized_query: str
    matches: tuple[TermMatch, ...]

    @property
    def metric_candidates(self) -> tuple[str, ...]:
        return tuple(
            sorted({metric_id for match in self.matches for metric_id in match.metric_ids})
        )

    @property
    def table_candidates(self) -> tuple[str, ...]:
        return tuple(
            sorted({table_name for match in self.matches for table_name in match.table_names})
        )

    @property
    def ambiguous_matches(self) -> tuple[TermMatch, ...]:
        return tuple(match for match in self.matches if match.is_ambiguous)

    @property
    def requires_clarification(self) -> bool:
        return bool(self.ambiguous_matches)

    @property
    def has_matches(self) -> bool:
        return bool(self.matches)
