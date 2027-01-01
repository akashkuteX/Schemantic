import re
import unicodedata
from collections import defaultdict
from importlib.resources import files
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from schemantic.models.semantic_metadata import SemanticCatalog
from schemantic.models.table_glossary import TableGlossary
from schemantic.models.terminology import (
    TerminologyResolution,
    TermMatch,
    TermTarget,
)
from schemantic.semantic.catalog import load_catalog
from schemantic.semantic.glossary import load_glossary

TOKEN_PATTERN = re.compile(r"[^\W_]+", re.UNICODE)


def tokenize(text: str) -> tuple[str, ...]:
    normalized = unicodedata.normalize("NFKC", text).casefold()

    return tuple(TOKEN_PATTERN.findall(normalized))


def normalize_text(text: str) -> str:
    return " ".join(tokenize(text))


class TerminologyRules(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    ambiguous_metric_terms: dict[str, tuple[str, ...]]


def load_terminology_rules(
    path: Path | None = None,
) -> TerminologyRules:
    if path is None:
        content = (
            files("schemantic.semantic").joinpath("terminology.json").read_text(encoding="utf-8")
        )
    else:
        content = path.read_text(encoding="utf-8")

    return TerminologyRules.model_validate_json(content)


class TerminologyResolver:
    def __init__(
        self,
        catalog: SemanticCatalog,
        glossary: TableGlossary,
        rules: TerminologyRules,
    ) -> None:
        index: dict[
            tuple[str, ...],
            set[TermTarget],
        ] = defaultdict(set)

        known_metric_ids = {metric.metric_id for metric in catalog.metrics}

        for metric in catalog.metrics:
            target = TermTarget(
                kind="metric",
                identifier=metric.metric_id,
            )

            terms = (
                metric.metric_id,
                metric.display_name,
                *metric.aliases,
            )

            for term in terms:
                tokens = tokenize(term)

                if tokens:
                    index[tokens].add(target)

        for table in glossary.tables:
            target = TermTarget(
                kind="table",
                identifier=table.table_name,
            )

            short_name = table.table_name.rsplit(".", 1)[-1]

            terms = (
                table.table_name,
                short_name,
                table.display_name,
                *table.aliases,
            )

            for term in terms:
                tokens = tokenize(term)

                if tokens:
                    index[tokens].add(target)

        for term, metric_ids in rules.ambiguous_metric_terms.items():
            tokens = tokenize(term)

            if not tokens:
                raise ValueError("Ambiguous terminology cannot be empty")

            distinct_ids = set(metric_ids)

            if len(distinct_ids) < 2:
                raise ValueError(f"Ambiguous term '{term}' requires multiple metrics")

            unknown_ids = distinct_ids - known_metric_ids

            if unknown_ids:
                raise ValueError(f"Unknown metrics for '{term}': {sorted(unknown_ids)}")

            for metric_id in distinct_ids:
                index[tokens].add(
                    TermTarget(
                        kind="metric",
                        identifier=metric_id,
                    )
                )

        self._index = {tokens: tuple(sorted(targets)) for tokens, targets in index.items()}

        self._max_phrase_length = max(
            (len(tokens) for tokens in self._index),
            default=0,
        )

    @property
    def vocabulary_size(self) -> int:
        return len(self._index)

    def resolve(
        self,
        query: str,
    ) -> TerminologyResolution:
        tokens = tokenize(query)

        matches: list[TermMatch] = []

        position = 0

        while position < len(tokens):
            max_length = min(
                self._max_phrase_length,
                len(tokens) - position,
            )

            matched = False

            for length in range(max_length, 0, -1):
                end = position + length

                phrase_tokens = tokens[position:end]

                targets = self._index.get(phrase_tokens)

                if targets is None:
                    continue

                matches.append(
                    TermMatch(
                        phrase=" ".join(phrase_tokens),
                        start_token=position,
                        end_token=end,
                        targets=targets,
                    )
                )

                position = end
                matched = True

                break

            if not matched:
                position += 1

        return TerminologyResolution(
            query=query,
            normalized_query=" ".join(tokens),
            matches=tuple(matches),
        )


def create_terminology_resolver() -> TerminologyResolver:
    return TerminologyResolver(
        catalog=load_catalog(),
        glossary=load_glossary(),
        rules=load_terminology_rules(),
    )
