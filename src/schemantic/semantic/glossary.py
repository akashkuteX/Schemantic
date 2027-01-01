from importlib.resources import files
from pathlib import Path

from schemantic.models.schema_metadata import DatabaseMetadata
from schemantic.models.table_glossary import TableGlossary


def load_glossary(path: Path | None = None) -> TableGlossary:
    if path is None:
        content = files("schemantic.semantic").joinpath("tables.json").read_text(encoding="utf-8")
    else:
        content = path.read_text(encoding="utf-8")

    return TableGlossary.model_validate_json(content)


def validate_glossary(
    glossary: TableGlossary,
    metadata: DatabaseMetadata,
) -> None:
    schema_tables = {
        table.qualified_name: {column.name for column in table.columns}
        for table in metadata.tables
        if table.schema_name == "business"
    }

    glossary_tables = {table.table_name for table in glossary.tables}

    errors: list[str] = []

    missing_tables = set(schema_tables) - glossary_tables
    unknown_tables = glossary_tables - set(schema_tables)

    for table_name in sorted(missing_tables):
        errors.append(f"Missing glossary definition: {table_name}")

    for table_name in sorted(unknown_tables):
        errors.append(f"Unknown glossary table: {table_name}")

    for table in glossary.tables:
        actual_columns = schema_tables.get(table.table_name)

        if actual_columns is None:
            continue

        for column in table.columns:
            if column not in actual_columns:
                errors.append(f"Unknown column: {table.table_name}.{column}")

    if errors:
        raise ValueError("Table glossary validation failed:\n" + "\n".join(errors))
