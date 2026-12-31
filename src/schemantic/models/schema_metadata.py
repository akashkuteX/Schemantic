from typing import Literal

from pydantic import BaseModel, ConfigDict

ReferentialAction = Literal[
    "no_action",
    "restrict",
    "cascade",
    "set_null",
    "set_default",
]


class ColumnMetadata(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    ordinal_position: int
    data_type: str
    nullable: bool

    default_expression: str | None = None
    identity: Literal["always", "by_default"] | None = None
    generation_expression: str | None = None
    description: str | None = None

    enum_values: tuple[str, ...] = ()


class PrimaryKeyMetadata(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    columns: tuple[str, ...]

    deferrable: bool
    initially_deferred: bool


class ForeignKeyMetadata(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    columns: tuple[str, ...]

    referenced_schema: str
    referenced_table: str
    referenced_columns: tuple[str, ...]

    on_update: ReferentialAction
    on_delete: ReferentialAction

    match_type: Literal["simple", "full", "partial"]

    deferrable: bool
    initially_deferred: bool
    validated: bool

    @property
    def referenced_qualified_name(self) -> str:
        return f"{self.referenced_schema}.{self.referenced_table}"


class UniqueConstraintMetadata(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    columns: tuple[str, ...]

    nulls_not_distinct: bool
    deferrable: bool
    initially_deferred: bool


class CheckConstraintMetadata(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    columns: tuple[str, ...]
    expression: str

    validated: bool
    no_inherit: bool


class IndexMetadata(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    method: str

    key_columns: tuple[str | None, ...]
    key_definitions: tuple[str, ...]
    included_columns: tuple[str, ...] = ()

    is_unique: bool
    is_primary: bool
    is_valid: bool
    is_ready: bool
    nulls_not_distinct: bool

    predicate: str | None = None
    backing_constraint: str | None = None
    definition: str


class TableMetadata(BaseModel):
    model_config = ConfigDict(frozen=True)

    schema_name: str
    table_name: str
    table_type: Literal["table", "partitioned_table"]

    description: str | None = None
    estimated_row_count: int | None = None

    columns: tuple[ColumnMetadata, ...] = ()

    primary_key: PrimaryKeyMetadata | None = None
    foreign_keys: tuple[ForeignKeyMetadata, ...] = ()

    unique_constraints: tuple[UniqueConstraintMetadata, ...] = ()
    check_constraints: tuple[CheckConstraintMetadata, ...] = ()
    indexes: tuple[IndexMetadata, ...] = ()

    @property
    def qualified_name(self) -> str:
        return f"{self.schema_name}.{self.table_name}"


class DatabaseMetadata(BaseModel):
    model_config = ConfigDict(frozen=True)

    database_name: str
    schema_names: tuple[str, ...]
    tables: tuple[TableMetadata, ...]
