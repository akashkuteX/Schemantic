from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from schemantic.models.semantic_metadata import QualifiedTable


class TableDefinition(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    table_name: QualifiedTable
    display_name: str
    description: str
    grain: str

    aliases: tuple[str, ...] = ()
    columns: dict[str, str] = Field(min_length=1)
    notes: tuple[str, ...] = ()


class TableGlossary(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    glossary_version: int = Field(default=1, ge=1)
    tables: tuple[TableDefinition, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_unique_tables(self) -> Self:
        names = [table.table_name for table in self.tables]

        if len(names) != len(set(names)):
            raise ValueError("Duplicate table definitions")

        return self

    def get_table(self, table_name: str) -> TableDefinition:
        for table in self.tables:
            if table.table_name == table_name:
                return table

        raise KeyError(f"Unknown table: {table_name}")
