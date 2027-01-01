import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from schemantic.models.schema_metadata import DatabaseMetadata


class SchemaSnapshot(BaseModel):
    model_config = ConfigDict(frozen=True)

    format_version: Literal[1] = 1

    fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")

    captured_at: datetime
    metadata: DatabaseMetadata


def canonical_schema(
    metadata: DatabaseMetadata,
) -> dict[str, object]:
    """Create a deterministic representation of database structure."""

    tables: list[dict[str, object]] = []

    for table in sorted(
        metadata.tables,
        key=lambda item: (
            item.schema_name,
            item.table_name,
        ),
    ):
        normalized = table.model_copy(
            update={
                "columns": tuple(
                    sorted(
                        table.columns,
                        key=lambda column: (
                            column.ordinal_position,
                            column.name,
                        ),
                    )
                ),
                "foreign_keys": tuple(
                    sorted(
                        table.foreign_keys,
                        key=lambda item: item.name,
                    )
                ),
                "unique_constraints": tuple(
                    sorted(
                        table.unique_constraints,
                        key=lambda item: item.name,
                    )
                ),
                "check_constraints": tuple(
                    sorted(
                        table.check_constraints,
                        key=lambda item: item.name,
                    )
                ),
                "indexes": tuple(
                    sorted(
                        table.indexes,
                        key=lambda item: item.name,
                    )
                ),
            }
        )

        tables.append(
            normalized.model_dump(
                mode="json",
                exclude={"estimated_row_count"},
            )
        )

    return {
        "format_version": 1,
        "schema_names": sorted(set(metadata.schema_names)),
        "tables": tables,
    }


def serialize_schema(
    metadata: DatabaseMetadata,
) -> str:
    """Serialize structural metadata into canonical JSON."""

    return json.dumps(
        canonical_schema(metadata),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )


def fingerprint_schema(
    metadata: DatabaseMetadata,
) -> str:
    """Calculate the SHA-256 fingerprint of the schema."""

    serialized = serialize_schema(metadata)

    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def create_snapshot(
    metadata: DatabaseMetadata,
) -> SchemaSnapshot:
    return SchemaSnapshot(
        fingerprint=fingerprint_schema(metadata),
        captured_at=datetime.now(UTC),
        metadata=metadata,
    )


def save_snapshot(
    snapshot: SchemaSnapshot,
    path: Path,
) -> None:
    """Persist a snapshot using atomic file replacement."""

    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    temporary_path: Path | None = None

    try:
        with NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)

            temporary_file.write(snapshot.model_dump_json(indent=2) + "\n")

        temporary_path.replace(path)

    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def load_snapshot(path: Path) -> SchemaSnapshot:
    """Load a snapshot and verify its structural fingerprint."""

    snapshot = SchemaSnapshot.model_validate_json(path.read_text(encoding="utf-8"))

    calculated = fingerprint_schema(snapshot.metadata)

    if calculated != snapshot.fingerprint:
        raise ValueError("Schema snapshot fingerprint mismatch")

    return snapshot
