from pathlib import Path

import pytest

from schemantic.database.schema_snapshot import (
    create_snapshot,
    fingerprint_schema,
    load_snapshot,
    save_snapshot,
)
from schemantic.models.schema_metadata import (
    ColumnMetadata,
    DatabaseMetadata,
    TableMetadata,
)


def example_metadata() -> DatabaseMetadata:
    return DatabaseMetadata(
        database_name="schemantic",
        schema_names=("business",),
        tables=(
            TableMetadata(
                schema_name="business",
                table_name="customers",
                table_type="table",
                estimated_row_count=100,
                columns=(
                    ColumnMetadata(
                        name="customer_id",
                        ordinal_position=1,
                        data_type="bigint",
                        nullable=False,
                    ),
                    ColumnMetadata(
                        name="email",
                        ordinal_position=2,
                        data_type="text",
                        nullable=False,
                    ),
                ),
            ),
            TableMetadata(
                schema_name="business",
                table_name="orders",
                table_type="table",
                estimated_row_count=500,
                columns=(
                    ColumnMetadata(
                        name="order_id",
                        ordinal_position=1,
                        data_type="bigint",
                        nullable=False,
                    ),
                ),
            ),
        ),
    )


def test_deterministic_fingerprint() -> None:
    metadata = example_metadata()

    assert fingerprint_schema(metadata) == fingerprint_schema(metadata)


def test_fingerprint_length() -> None:
    assert len(fingerprint_schema(example_metadata())) == 64


def test_table_order_independence() -> None:
    metadata = example_metadata()

    reordered = metadata.model_copy(
        update={
            "tables": tuple(reversed(metadata.tables)),
        }
    )

    assert fingerprint_schema(metadata) == fingerprint_schema(reordered)


def test_column_order_independence() -> None:
    metadata = example_metadata()

    table = metadata.tables[0]

    reordered_table = table.model_copy(
        update={
            "columns": tuple(reversed(table.columns)),
        }
    )

    reordered = metadata.model_copy(
        update={
            "tables": (
                reordered_table,
                metadata.tables[1],
            ),
        }
    )

    assert fingerprint_schema(metadata) == fingerprint_schema(reordered)


def test_row_counts_do_not_change_fingerprint() -> None:
    metadata = example_metadata()

    updated_table = metadata.tables[0].model_copy(
        update={
            "estimated_row_count": 1_000_000,
        }
    )

    updated = metadata.model_copy(
        update={
            "tables": (
                updated_table,
                metadata.tables[1],
            ),
        }
    )

    assert fingerprint_schema(metadata) == fingerprint_schema(updated)


def test_column_type_changes_fingerprint() -> None:
    metadata = example_metadata()

    table = metadata.tables[0]

    modified_column = table.columns[0].model_copy(
        update={
            "data_type": "integer",
        }
    )

    modified_table = table.model_copy(
        update={
            "columns": (
                modified_column,
                table.columns[1],
            ),
        }
    )

    modified = metadata.model_copy(
        update={
            "tables": (
                modified_table,
                metadata.tables[1],
            ),
        }
    )

    assert fingerprint_schema(metadata) != fingerprint_schema(modified)


def test_snapshot_round_trip(tmp_path: Path) -> None:
    snapshot = create_snapshot(example_metadata())

    path = tmp_path / "schema_snapshot.json"

    save_snapshot(snapshot, path)

    loaded = load_snapshot(path)

    assert loaded == snapshot


def test_invalid_fingerprint(tmp_path: Path) -> None:
    snapshot = create_snapshot(example_metadata())

    corrupted = snapshot.model_copy(
        update={
            "fingerprint": "0" * 64,
        }
    )

    path = tmp_path / "schema_snapshot.json"

    save_snapshot(corrupted, path)

    with pytest.raises(
        ValueError,
        match="fingerprint mismatch",
    ):
        load_snapshot(path)
