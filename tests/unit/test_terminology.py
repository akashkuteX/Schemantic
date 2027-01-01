import pytest

from schemantic.semantic.catalog import load_catalog
from schemantic.semantic.glossary import load_glossary
from schemantic.semantic.resolver import (
    TerminologyResolver,
    TerminologyRules,
    create_terminology_resolver,
    normalize_text,
)


@pytest.fixture(scope="module")
def resolver() -> TerminologyResolver:
    return create_terminology_resolver()


def test_normalization() -> None:
    assert normalize_text("NET_REVENUE") == "net revenue"

    assert normalize_text("  On-Time Delivery!  ") == "on time delivery"


def test_metric_alias(
    resolver: TerminologyResolver,
) -> None:
    result = resolver.resolve("Show net revenue")

    assert result.metric_candidates == ("net_merchandise_revenue",)

    assert not result.requires_clarification


def test_table_alias(
    resolver: TerminologyResolver,
) -> None:
    result = resolver.resolve("Show all vendors")

    assert result.table_candidates == ("business.suppliers",)


def test_multiple_entities(
    resolver: TerminologyResolver,
) -> None:
    result = resolver.resolve("Show net revenue by vendors")

    assert result.metric_candidates == ("net_merchandise_revenue",)

    assert result.table_candidates == ("business.suppliers",)


def test_longest_phrase_matching(
    resolver: TerminologyResolver,
) -> None:
    result = resolver.resolve("Show net revenue")

    phrases = tuple(match.phrase for match in result.matches)

    assert "net revenue" in phrases
    assert "revenue" not in phrases

    assert not result.requires_clarification


def test_ambiguous_sales(
    resolver: TerminologyResolver,
) -> None:
    result = resolver.resolve("Show sales")

    assert result.requires_clarification

    assert set(result.metric_candidates) == {
        "gross_merchandise_sales",
        "discount_adjusted_sales",
        "net_merchandise_revenue",
    }


def test_ambiguous_revenue(
    resolver: TerminologyResolver,
) -> None:
    result = resolver.resolve("Show revenue")

    assert result.requires_clarification
    assert len(result.metric_candidates) == 2


def test_specific_sales_phrase(
    resolver: TerminologyResolver,
) -> None:
    result = resolver.resolve("Show gross sales")

    assert result.metric_candidates == ("gross_merchandise_sales",)

    assert not result.requires_clarification


def test_case_insensitive_matching(
    resolver: TerminologyResolver,
) -> None:
    result = resolver.resolve("Show NET_REVENUE")

    assert result.metric_candidates == ("net_merchandise_revenue",)


def test_hyphenated_phrase(
    resolver: TerminologyResolver,
) -> None:
    result = resolver.resolve("Show on-time delivery rate")

    assert result.metric_candidates == ("on_time_delivery_rate",)


def test_word_boundaries(
    resolver: TerminologyResolver,
) -> None:
    result = resolver.resolve("The storefront is beautiful")

    assert not result.has_matches


def test_unknown_question(
    resolver: TerminologyResolver,
) -> None:
    result = resolver.resolve("What is the weather today?")

    assert not result.has_matches
    assert not result.requires_clarification


def test_empty_question(
    resolver: TerminologyResolver,
) -> None:
    result = resolver.resolve("")

    assert not result.has_matches
    assert result.normalized_query == ""


def test_duplicate_entity_deduplication(
    resolver: TerminologyResolver,
) -> None:
    result = resolver.resolve("Compare vendors and suppliers")

    assert result.table_candidates == ("business.suppliers",)

    assert len(result.matches) == 2


def test_qualified_table_name(
    resolver: TerminologyResolver,
) -> None:
    result = resolver.resolve("Inspect business.order_items")

    assert result.table_candidates == ("business.order_items",)


def test_sales_orders_not_ambiguous(
    resolver: TerminologyResolver,
) -> None:
    result = resolver.resolve("Show sales orders")

    assert result.table_candidates == ("business.orders",)

    assert not result.metric_candidates
    assert not result.requires_clarification


def test_deterministic_resolution(
    resolver: TerminologyResolver,
) -> None:
    query = "Compare net revenue by vendors and brands"

    first = resolver.resolve(query)
    second = resolver.resolve(query)

    assert first == second


def test_unknown_metric_rule() -> None:
    rules = TerminologyRules(
        ambiguous_metric_terms={
            "example": (
                "net_merchandise_revenue",
                "nonexistent_metric",
            )
        }
    )

    with pytest.raises(ValueError, match="Unknown metrics"):
        TerminologyResolver(
            catalog=load_catalog(),
            glossary=load_glossary(),
            rules=rules,
        )


def test_invalid_ambiguity_rule() -> None:
    rules = TerminologyRules(ambiguous_metric_terms={"example": ("net_merchandise_revenue",)})

    with pytest.raises(ValueError, match="multiple metrics"):
        TerminologyResolver(
            catalog=load_catalog(),
            glossary=load_glossary(),
            rules=rules,
        )
