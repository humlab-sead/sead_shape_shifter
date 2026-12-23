"""Pydantic models for project."""

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal, Type

from pydantic import BaseModel, ConfigDict, Field, field_serializer
from pydantic.json_schema import GenerateJsonSchema

from backend.app.models.validation import ValidationError
from src.configuration import find_unresolved_directives


class ExcelMetadataResponse(BaseModel):
    """Metadata for an Excel file (sheets + columns for a selected sheet)."""

    sheets: list[str] = Field(default_factory=list, description="Available worksheet names")
    columns: list[str] = Field(default_factory=list, description="Column names for the selected sheet (empty if none)")


class ProjectFileInfo(BaseModel):
    """Metadata about a file stored under a project uploads directory."""

    name: str = Field(..., description="Filename")
    path: str = Field(..., description="Path relative to server root")
    location: Literal["global", "local"] = Field(..., description="File location: 'global' (shared) or 'local' (project-specific)")
    size_bytes: int = Field(..., description="File size in bytes")
    modified_at: float = Field(..., description="Last modified timestamp (Unix timestamp)")

    @field_serializer("modified_at")
    def serialize_timestamp(self, value: float) -> str | None:
        """Convert Unix timestamp to ISO 8601 string for API responses."""
        if value <= 0:
            return None
        return datetime.fromtimestamp(value, tz=timezone.utc).isoformat()


class TargetModelFileOption(BaseModel):
    """A project-local or shared YAML file available to project metadata."""

    name: str = Field(..., description="Target model filename")
    label: str = Field(..., description="Picker label that identifies the target model location")
    value: str = Field(..., description="Target model @load: reference to save in project metadata")
    location: Literal["project", "shared"] = Field(..., description="Whether the model is project-local or shared")


class TargetModelRequiredLink(BaseModel):
    """A required target-model link shown as reference information."""

    path: list[str] = Field(..., description="Target entity names after the selected entity")
    missing_entities: list[str] = Field(..., description="Path entities that are not configured in the project")
    required_when_has_new_rows: str | None = Field(
        ...,
        description="Source entity that makes the link required after reconciliation, or null for an unconditional link",
    )


class TargetModelEntityOption(BaseModel):
    """A target-model entity that is not configured in the project."""

    name: str = Field(..., description="Target-model entity name")
    role: Literal["fact", "lookup", "classifier", "bridge"] | None = Field(..., description="Target-model entity role")
    required: bool = Field(..., description="Whether the target model requires this entity")
    description: str | None = Field(..., description="Target-model entity description")
    target_table: str | None = Field(..., description="Target database table")
    public_id: str | None = Field(..., description="Target identity column name")
    required_columns: list[str] = Field(..., description="Required non-generated target columns")
    required_links: list[TargetModelRequiredLink] = Field(..., description="Required target-model links")


class TargetModelEntityOptionsResponse(BaseModel):
    """Missing target-model entity options for a project."""

    configured: bool = Field(..., description="Whether the project has a valid target model configured")
    entities: list[TargetModelEntityOption] = Field(..., description="Target-model entities absent from the project")


class TargetModelDirectForeignKeyOption(BaseModel):
    """A direct target-model foreign key eligible for a direct target ID."""

    target_entity: str = Field(..., description="Target-model entity the relationship points to")
    public_id: str = Field(..., description="Target identity column name")
    target_table: str = Field(..., description="Target database table")


class TargetModelDirectForeignKeysResponse(BaseModel):
    """Direct target-model foreign keys eligible for direct target IDs.

    ``relationships`` is empty only when the target model is not configured, when
    it cannot be resolved, or when the named entity declares no eligible direct
    foreign key in a resolved model.
    """

    state: Literal["not_configured", "unresolvable", "resolved"] = Field(
        ...,
        description="Target model outcome: not configured, unresolvable, or resolved",
    )
    relationships: list[TargetModelDirectForeignKeyOption] = Field(
        default_factory=list,
        description="Direct target-model foreign keys eligible for a direct target ID",
    )


class ProjectIdentityOverride(BaseModel):
    """Supported project override for a reconciled target-model entity."""

    model_config = ConfigDict(extra="forbid")

    identity_tracking: Literal["tracked"] = Field(
        ...,
        description="Use a tracked identity for rows that need a new target ID.",
    )
    reconciliation: Literal["allocate"] = Field(
        ...,
        description="Request allocation for rows without a target ID.",
    )


class ProjectMetadata(BaseModel):
    """Metadata about a project."""

    name: str = Field(..., description="Project name")
    type: str | None = Field(default="shapeshifter-project", description="Project type identifier")
    description: str | None = Field(default=None, description="Project description")
    version: str | None = Field(default=None, description="Project version")
    data_provider_code: str | None = Field(default=None, description="Stable SEAD data provider code for the project")
    provider_schema: str | None = Field(default=None, description="Stable schema code for the project's data provider")
    file_path: str | None = Field(default=None, description="File path if loaded from file")
    entity_count: int = Field(
        ...,
        description="Number of entities (computed)",
        json_schema_extra={"exclude_from_schema": True},
    )
    created_at: float = Field(default=0, description="Creation timestamp (Unix timestamp)")
    modified_at: float = Field(default=0, description="Last modification timestamp (Unix timestamp)")
    is_valid: bool = Field(default=True, description="Whether project is valid")
    default_entity: str | None = Field(default=None, description="Default source entity name")
    target_model: str | dict[str, Any] | None = Field(default=None, description="Target model spec: inline dict or @load: path string")
    identity_overrides: dict[str, ProjectIdentityOverride] | None = Field(
        default=None,
        description=("Project-specific identity strategy overrides. The first supported transition is " "reconciled to tracked/allocate."),
    )

    @field_serializer("created_at", "modified_at")
    def serialize_timestamp(self, value: float) -> str | None:
        """Convert Unix timestamp to ISO 8601 string for API responses."""
        if value <= 0:
            return None
        return datetime.fromtimestamp(value, tz=timezone.utc).isoformat()

    @classmethod
    def model_json_schema(
        cls,
        by_alias: bool = True,
        ref_template: str = "{model}",
        schema_generator: Type[GenerateJsonSchema] = GenerateJsonSchema,
        mode: Literal["validation", "serialization"] = "validation",
        *,
        union_format: Literal["any_of", "primitive_type_array"] = "any_of",
    ) -> dict[str, Any]:
        """Customize JSON schema to exclude fields marked with exclude_from_schema."""
        schema = super().model_json_schema(
            by_alias=by_alias,
            ref_template=ref_template,
            schema_generator=schema_generator,
            mode=mode,
            union_format=union_format,
        )

        # Remove fields marked with exclude_from_schema=True
        if "properties" in schema:
            fields_to_remove: list[str] = [
                field_name
                for field_name, field_info in cls.model_fields.items()
                if isinstance(field_info.json_schema_extra, dict) and field_info.json_schema_extra.get("exclude_from_schema")
            ]

            for field_name in fields_to_remove:
                schema["properties"].pop(field_name, None)
                if "required" in schema and field_name in schema["required"]:
                    schema["required"].remove(field_name)

        return schema


class Project(BaseModel):
    """Complete project containing all entities."""

    entities: dict[str, dict[str, Any]] = Field(default_factory=dict, description="Map of entity name to entity (raw dicts)")
    options: dict[str, Any] = Field(default_factory=dict, description="Global options")
    task_list: dict[str, Any] | None = Field(default=None, description="Task list for entity progress tracking")
    metadata: ProjectMetadata | None = Field(default=None, description="Project metadata")
    load_warnings: list[str] = Field(default_factory=list, description="Non-fatal normalization warnings detected while loading")
    load_errors: list[ValidationError] = Field(default_factory=list, description="Configuration errors detected while loading")

    @property
    def ingesters(self) -> dict[str, Any]:
        """Get ingester configurations from options."""
        return self.options.get("ingesters", {}) or {}  # pylint: disable=no-member

    def get_entity(self, name: str) -> dict[str, Any] | None:
        """Get entity by name."""
        return self.entities.get(name)  # pylint: disable=no-member

    def add_entity(self, name: str, entity_data: dict[str, Any]) -> None:
        """Add or update an entity."""
        self.entities[name] = entity_data

    def remove_entity(self, name: str) -> bool:
        """Remove an entity by name. Returns True if entity was removed."""
        if name in self.entities:
            del self.entities[name]
            return True
        return False

    @property
    def entity_names(self) -> list[str]:
        """Get list of entity names."""
        return list(self.entities.keys())  # pylint: disable=no-member

    @property
    def filename(self) -> str | None:
        """Get project filename from metadata."""
        return self.metadata.file_path if self.metadata else None  # pylint: disable=no-member

    @property
    def folder(self) -> Path:
        """Get project folder from metadata."""
        if self.metadata and self.metadata.file_path:  # pylint: disable=no-member
            return Path(self.metadata.file_path).parent  # pylint: disable=no-member
        return Path(".")

    def has_table(self, entity_name: str) -> bool:
        """Check if entity exists in project."""
        return entity_name in self.entities  # pylint: disable=no-member

    def is_resolved(self) -> bool:
        """Check if the project has any unresolved references."""
        return not self.unresolved_directives()

    def unresolved_directives(self) -> list[str]:
        """Check if the project has any unresolved references."""
        return find_unresolved_directives(self.entities) + find_unresolved_directives(self.options)

    @property
    def data_sources(self) -> dict[str, Any]:
        """Get data source configurations from options."""
        return self.options.get("data_sources", {}) or {}  # pylint: disable=no-member
