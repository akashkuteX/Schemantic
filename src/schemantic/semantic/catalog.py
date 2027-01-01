from importlib.resources import files
from pathlib import Path

from schemantic.models.schema_metadata import DatabaseMetadata
from schemantic.models.semantic_metadata import SemanticCatalog


def load_catalog(
    path: Path | None = None,
) -> SemanticCatalog:
    """Load and validate business metric definitions."""

    if path is None:
        content = files("schemantic.semantic").joinpath("catalog.json").read_text(encoding="utf-8")
    else:
        content = path.read_text(encoding="utf-8")

    return SemanticCatalog.model_validate_json(content)


def validate_catalog(
    catalog: SemanticCatalog,
    metadata: DatabaseMetadata,
) -> None:
    """Verify semantic references against actual database metadata."""

    tables = {
        table.qualified_name: {column.name for column in table.columns} for table in metadata.tables
    }

    errors: list[str] = []

    for metric in catalog.metrics:
        if metric.base_table not in tables:
            errors.append(f"{metric.metric_id}: Unknown base table {metric.base_table}")

        for reference in metric.required_columns:
            table_name, column_name = reference.rsplit(".", 1)

            if table_name not in tables:
                errors.append(f"{metric.metric_id}: Unknown table {table_name}")

            elif column_name not in tables[table_name]:
                errors.append(f"{metric.metric_id}: Unknown column {reference}")

    if errors:
        raise ValueError("Semantic catalog validation failed:\n" + "\n".join(errors))
