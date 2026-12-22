"""Pydantic models for ingester API requests and responses."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.app.models.execute import OutputExpectationResult


class IngesterMetadataResponse(BaseModel):
    """Response model for ingester metadata."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "key": "sead_change_request",
                "name": "SEAD Change Request",
                "description": "Build a Change Request deploy bundle from a saved project",
                "version": "0.1.0",
                "supported_formats": [],
            }
        }
    )

    key: str = Field(..., description="Unique identifier for the ingester")
    name: str = Field(..., description="Display name of the ingester")
    description: str = Field(..., description="Description of what the ingester does")
    version: str = Field(..., description="Version of the ingester")
    supported_formats: list[str] = Field(..., description="List of supported file formats")
    deprecated: bool = Field(default=False, description="Whether the ingester is superseded and kept only for existing callers")
    deprecation_message: str | None = Field(
        default=None, description="Operator-facing explanation of the replacement for a deprecated ingester"
    )


class ValidateRequest(BaseModel):
    """Request model for validation endpoint."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "source": "/path/to/data.xlsx",
                "config": {"ignore_columns": ["date_updated", "*_uuid"]},
            }
        }
    )

    source: str = Field(..., description="Path to source file or data to validate")
    project_name: str | None = Field(
        default=None,
        description="Authorized saved project name for ingesters that act on one project, such as SEAD Change Request",
    )
    config: dict[str, Any] = Field(default_factory=dict, description="Optional configuration parameters for validation")
    submission_context: dict[str, Any] | None = Field(
        default=None, description="Optional submission context for ingesters that need operator metadata"
    )
    deploy_strategy: str | None = Field(
        default=None, description="Optional deploy artifact strategy for ingesters that support multiple outputs"
    )


class ValidateResponse(BaseModel):
    """Response model for validation endpoint."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "is_valid": True,
                "errors": [],
                "warnings": ["Column 'date_updated' will be ignored"],
            }
        }
    )

    is_valid: bool = Field(..., description="Whether the data is valid")
    errors: list[str] = Field(default_factory=list, description="List of validation errors")
    warnings: list[str] = Field(default_factory=list, description="List of validation warnings")
    infos: list[str] = Field(default_factory=list, description="List of informational messages")
    pending_confirmation_report: dict[str, Any] | None = Field(
        default=None,
        description="Pending confirmation report when Binding Set confirmation blocks progress",
    )
    run_id_conflict: bool = Field(
        default=False,
        description="Whether SIMS answered HTTP 409, so a run ID that was used before cannot be used again",
    )


class IngestRequest(BaseModel):
    """Request model for ingestion endpoint."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "source": "/path/to/data.xlsx",
                "config": {
                    "database": {
                        "host": "localhost",
                        "port": 5432,
                        "dbname": "sead_staging",
                        "user": "sead_user",
                    },
                    "ignore_columns": ["date_updated", "*_uuid"],
                },
                "submission_name": "dendro_2026_01",
                "data_types": "dendro",
                "output_folder": "output/dendro",
                "do_register": True,
                "explode": True,
            }
        }
    )

    source: str = Field(..., description="Path to source file or data to ingest")
    project_name: str | None = Field(
        default=None,
        description="Authorized saved project name for ingesters that act on one project, such as SEAD Change Request",
    )
    config: dict[str, Any] = Field(default_factory=dict, description="Configuration parameters for ingestion")
    submission_name: str = Field(..., description="Name for this submission")
    data_types: str = Field(..., description="Type of data being ingested (e.g., 'dendro', 'ceramics')")
    output_folder: str = Field(default="output", description="Folder for output files")
    do_register: bool = Field(default=False, description="Register submission in database")
    explode: bool = Field(default=False, description="Explode submission into public tables")
    submission_context: dict[str, Any] | None = Field(
        default=None, description="Optional submission context for ingesters that need operator metadata"
    )
    deploy_strategy: str | None = Field(
        default=None, description="Optional deploy artifact strategy for ingesters that support multiple outputs"
    )


class ProjectSubmissionOptions(BaseModel):
    """Named submission details accepted by the project-only ingester helper."""

    model_config = ConfigDict(extra="forbid")

    submission_name: str = Field(..., min_length=1)
    timestamp: datetime
    datatype: str = Field(..., min_length=1)
    identifier: str = Field(..., min_length=1)
    description: str | None = None
    issue_identifier: str | None = None
    author: str | None = None
    run_id: str | None = None


class ProjectIngesterRequest(BaseModel):
    """Strict input for validating or ingesting a saved project's normalized tables."""

    model_config = ConfigDict(extra="forbid")

    project_name: str = Field(..., min_length=1)
    translate: bool = False
    drop_foreign_keys: bool = False
    default_entity: str | None = None
    submission_context: ProjectSubmissionOptions
    deploy_strategy: str | None = None

    @field_validator("project_name")
    @classmethod
    def project_name_must_not_be_blank(cls, value: str) -> str:
        """Reject project names that contain only whitespace."""
        if not value.strip():
            raise ValueError("project_name must not be blank")
        return value


class IngestResponse(BaseModel):
    """Response model for ingestion endpoint."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "success": True,
                "records_processed": 1250,
                "message": "Successfully ingested dendro_2026_01",
                "submission_id": 42,
                "output_path": "output/dendro/dendro_2026_01_20260111_143022",
            }
        }
    )

    success: bool = Field(..., description="Whether ingestion was successful")
    records_processed: int = Field(default=0, description="Number of records processed")
    message: str = Field(..., description="Status message")
    submission_id: int | None = Field(default=None, description="Database submission ID if registered")
    output_path: str | None = Field(default=None, description="Path to output files")
    error_details: str | None = Field(default=None, description="Detailed error information when ingestion is incomplete or failed")
    scope_name: str | None = Field(default=None, description="Effective SIMS scope used for this run")
    run_id: str | None = Field(default=None, description="Effective run ID within the SIMS scope")
    deploy_artifact: dict[str, Any] | None = Field(
        default=None,
        description="In-memory deploy artifact containing SQL statements and package metadata",
    )
    pending_confirmation_report: dict[str, Any] | None = Field(
        default=None,
        description="Pending confirmation report when Binding Set confirmation blocks progress",
    )
    run_id_conflict: bool = Field(
        default=False,
        description="Whether SIMS answered HTTP 409, so a run ID that was used before cannot be used again",
    )
    output_expectation_results: list[OutputExpectationResult] = Field(
        default_factory=list,
        description="Results of configured output expectation checks for a full project-table run",
    )


class DryRunResponse(BaseModel):
    """Response model for a Change Request dry run; never contains the deploy SQL."""

    success: bool = Field(..., description="Whether the dry run created a complete Change Request")
    message: str = Field(..., description="Status message")
    output_path: str | None = Field(default=None, description="Folder with the saved requests and Change Request files, when it was kept")
    error_details: str | None = Field(default=None, description="Detailed error information when the dry run failed")
    scope_name: str | None = Field(default=None, description="SIMS scope a normal run would use")
    run_id: str | None = Field(default=None, description="Run ID within the SIMS scope")
    simulated_new_identities: dict[str, int] = Field(
        default_factory=dict,
        description="Number of distinct new SIMS identities per entity; leaves out IDs that come from a SEAD database sequence",
    )
    skipped_sead_checks: dict[str, int] = Field(
        default_factory=dict,
        description="Number of SEAD lookups per table that were not made because they contain a placeholder ID",
    )
    sims_checks_not_made: list[str] = Field(default_factory=list, description="SIMS checks that a dry run cannot make")
    output_expectation_results: list[OutputExpectationResult] = Field(
        default_factory=list,
        description="Results of configured output expectation checks for the normalized tables",
    )
