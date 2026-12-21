"""Protocol definitions for data ingesters.

This module defines the standard interface that all ingesters must implement,
along with configuration and result data classes.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

import pandas as pd


@dataclass
class IngesterMetadata:
    """Metadata about an ingester.

    Attributes:
        key: Unique identifier for the ingester (e.g., 'your_ingester')
        name: Human-readable name (e.g., 'Your Ingester')
        description: Description of what the ingester does
        version: Ingester version string
        supported_formats: List of supported file formats (e.g., ['xlsx', 'xls'])
        requires_config: Whether ingester requires configuration
        deprecated: Whether the ingester is superseded and kept only for existing callers
        deprecation_message: Operator-facing explanation of the replacement for a deprecated ingester
    """

    key: str
    name: str
    description: str
    version: str
    supported_formats: list[str]
    requires_config: bool
    deprecated: bool = False
    deprecation_message: str | None = None


@dataclass
class ValidationResult:
    """Result of ingester validation.

    Attributes:
        is_valid: Whether validation passed
        errors: List of error messages
        warnings: List of warning messages
        infos: List of informational messages
        run_id_conflict: Whether SIMS answered HTTP 409, so a run ID that was used before cannot be used again
    """

    is_valid: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    infos: list[str] = field(default_factory=list)
    pending_confirmation_report: dict[str, Any] | None = None
    run_id_conflict: bool = False

    @property
    def has_errors(self) -> bool:
        """Check if validation has errors."""
        return len(self.errors) > 0

    @property
    def has_warnings(self) -> bool:
        """Check if validation has warnings."""
        return len(self.warnings) > 0


@dataclass
class IngestionResult:
    """Result of ingestion operation.

    Attributes:
        success: Whether ingestion succeeded
        message: Success or error message
        submission_id: ID of created submission (if applicable)
        tables_processed: Number of tables processed
        records_inserted: Number of records inserted
        error_details: Detailed error information if failed
        run_id_conflict: Whether SIMS answered HTTP 409, so a run ID that was used before cannot be used again
    """

    success: bool
    message: str
    submission_id: int | None = None
    tables_processed: int = 0
    records_inserted: int = 0
    error_details: str | None = None
    deploy_artifact: dict[str, Any] | None = None
    pending_confirmation_report: dict[str, Any] | None = None
    scope_name: str | None = None
    run_id: str | None = None
    output_path: str | None = None
    run_id_conflict: bool = False

    @staticmethod
    def create_success_result(
        *,
        message: str,
        tables_processed: int,
        records_inserted: int,
        deploy_artifact: dict[str, Any],
        scope_name: str | None = None,
        run_id: str | None = None,
        output_path: str | None = None,
    ) -> "IngestionResult":
        """Build a standard successful ingestion result."""
        return IngestionResult(
            success=True,
            message=message,
            submission_id=None,
            tables_processed=tables_processed,
            records_inserted=records_inserted,
            error_details=None,
            deploy_artifact=deploy_artifact,
            pending_confirmation_report=None,
            scope_name=scope_name,
            run_id=run_id,
            output_path=output_path,
        )

    @staticmethod
    def create_failed_result(
        *,
        message: str,
        details: str,
        deploy_artifact: dict[str, Any] | None = None,
        pending_confirmation_report: dict[str, Any] | None = None,
        scope_name: str | None = None,
        run_id: str | None = None,
        run_id_conflict: bool = False,
    ) -> "IngestionResult":
        """Build a standard failed ingestion result."""
        return IngestionResult(
            success=False,
            message=message,
            submission_id=None,
            tables_processed=0,
            records_inserted=0,
            error_details=details,
            deploy_artifact=deploy_artifact,
            pending_confirmation_report=pending_confirmation_report,
            scope_name=scope_name,
            run_id=run_id,
            run_id_conflict=run_id_conflict,
        )


@dataclass
class IngesterConfig:
    """Configuration for an ingester instance.

    This is the base configuration class. Specific ingesters may require
    additional configuration fields passed via the 'extra' dictionary.

    Attributes:
        host: Database host
        port: Database port
        dbname: Database name
        user: Database user
        password: Database password (optional)
        submission_name: Name for the submission
        data_types: Description of data types being ingested
        output_folder: Folder for intermediate output files
        check_only: Only validate, don't ingest
        register: Register submission in database
        explode: Explode data to public tables
        extra: Additional ingester-specific options
    """

    host: str
    port: int
    dbname: str
    user: str
    password: str | None = None
    submission_name: str = ""
    data_types: str = ""
    output_folder: str = "output"
    check_only: bool = False
    register: bool = True
    explode: bool = True
    extra: dict[str, Any] | None = None


@runtime_checkable
class Ingester(Protocol):
    """Protocol defining the standard ingester interface.

    All ingesters must implement this protocol to be compatible with
    the Shape Shifter ingestion system.
    """

    @classmethod
    def get_metadata(cls) -> IngesterMetadata:
        """Get metadata about this ingester.

        Returns:
            IngesterMetadata with ingester details
        """
        ...

    def __init__(self, config: IngesterConfig) -> None:
        """Initialize ingester with configuration.

        Args:
            config: Ingester configuration
        """
        ...

    async def validate(self, excel_file: Path | str) -> ValidationResult:
        """Validate Excel file without ingesting.

        This method should check that the Excel file conforms to the
        expected schema and contains valid data. It should not make
        any changes to the database.

        Args:
            excel_file: Path to Excel file to validate

        Returns:
            ValidationResult with errors, warnings, and info messages
        """
        ...

    async def ingest(self, excel_file: Path | str, validate_first: bool = True) -> IngestionResult:
        """Ingest Excel file into target system.

        This method performs the actual data ingestion. If validate_first
        is True, it should run validation before ingesting and abort if
        validation fails.

        Args:
            excel_file: Path to Excel file to ingest
            validate_first: Run validation before ingesting

        Returns:
            IngestionResult with success status and details
        """
        ...


@runtime_checkable
class TableSourceIngester(Protocol):
    """Optional capability for ingesters that accept normalized tables in memory.

    This capability is independent of :class:`Ingester`. An ingester may support
    file input, table input, or both, and callers discover table support with a
    runtime check instead of inspecting ``supported_formats``.
    """

    async def validate_tables(self, tables: Mapping[str, pd.DataFrame], *, source_name: str = "") -> ValidationResult:
        """Validate normalized tables without writing any artifact.

        Args:
            tables: Entity or table name mapped to one normalized DataFrame.
            source_name: Diagnostic label for error messages; never a file path.

        Returns:
            ValidationResult with errors, warnings, and info messages.
        """
        ...

    async def ingest_tables(
        self,
        tables: Mapping[str, pd.DataFrame],
        *,
        source_name: str = "",
        validate_first: bool = True,
    ) -> IngestionResult:
        """Ingest normalized tables into the target system.

        Args:
            tables: Entity or table name mapped to one normalized DataFrame.
            source_name: Diagnostic label for error messages; never a file path.
            validate_first: Run validation before ingesting.

        Returns:
            IngestionResult with success status and details.
        """
        ...


@runtime_checkable
class ConfiguredTableIngester(Ingester, TableSourceIngester, Protocol):
    """An ingester built from an :class:`IngesterConfig` that accepts normalized tables.

    Combines the :class:`Ingester` constructor and lifecycle with the
    :class:`TableSourceIngester` table methods for callers that construct
    table ingesters from backend settings.
    """
