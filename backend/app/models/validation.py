"""Pydantic models for validation results."""

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


class ValidationCategory(str, Enum):
    """Category of validation check."""

    STRUCTURAL = "structural"  # Configuration structure issues
    DATA = "data"  # Issues found in actual data
    PERFORMANCE = "performance"  # Performance-related warnings
    CONFORMANCE = "conformance"  # Target-model conformance issues


DEFAULT_SAMPLE_SIZE = 1000
"""Rows read for each entity in a sample data check when the caller gives no number."""

MAX_SAMPLE_SIZE = 10_000
"""Largest number of rows that a caller can ask a sample data check to read for each entity."""


class DataValidationMode(str, Enum):
    """Mode for data validation."""

    SAMPLE = "sample"  # Fast validation using preview samples (a limited number of rows)
    COMPLETE = "complete"  # Full validation using complete normalized dataset
    SINGLE_PASS = "single_pass"  # Full validation from one project-wide normalization pass


class DataValidationStatus(str, Enum):
    """Execution status for a data-validation run."""

    COMPLETED = "completed"
    PARTIAL = "partial"
    FAILED = "failed"
    SKIPPED = "skipped"


DataValidatorKey = Literal["column_exists", "natural_key_uniqueness", "non_empty_result"]
"""Data checks a caller may switch on or off for one run.

These are the selectable checks offered with the data-validation options. Checks
that are not listed here, such as foreign-key integrity, always run so a run
cannot silently drop them.
"""

DATA_VALIDATOR_KEYS: tuple[DataValidatorKey, ...] = ("column_exists", "natural_key_uniqueness", "non_empty_result")
"""Every selectable data check, in the order the options present them."""


class EntityDataValidationStatus(str, Enum):
    """Execution status for one entity's data-validation checks."""

    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


class ValidationPriority(str, Enum):
    """Priority level for validation checks."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class ValidationError(BaseModel):
    """A validation error or warning."""

    severity: Literal["error", "warning", "info"] = Field(..., description="Severity level")
    entity: str | None = Field(default=None, description="Entity name where error occurred")
    branch_name: str | None = Field(default=None, description="Merged-entity branch name, if issue is branch-scoped")
    branch_source: str | None = Field(default=None, description="Merged-entity branch source, if issue is branch-scoped")
    field: str | None = Field(default=None, description="Field name where error occurred")
    message: str = Field(..., description="Error message")
    code: str | None = Field(default=None, description="Error code for programmatic handling")
    suggestion: str | None = Field(default=None, description="Suggested fix")
    category: ValidationCategory = Field(default=ValidationCategory.STRUCTURAL, description="Validation category")
    priority: ValidationPriority = Field(default=ValidationPriority.MEDIUM, description="Validation priority")
    auto_fixable: bool = Field(default=False, description="Whether this issue can be auto-fixed")
    metadata: dict[str, Any] = Field(default_factory=dict, description="Additional issue details")


class EntityDataValidationResult(BaseModel):
    """Execution status and optional reason for one entity's data-validation checks."""

    status: EntityDataValidationStatus
    reason: str | None = None


class ValidationResult(BaseModel):
    """Result of configuration validation."""

    is_valid: bool = Field(..., description="Whether configuration is valid")
    errors: list[ValidationError] = Field(default_factory=list, description="Validation errors")
    warnings: list[ValidationError] = Field(default_factory=list, description="Validation warnings")
    info: list[ValidationError] = Field(default_factory=list, description="Informational messages")
    error_count: int = Field(default=0, description="Number of errors")
    warning_count: int = Field(default=0, description="Number of warnings")
    validation_mode: DataValidationMode | None = Field(default=None, description="Data validation mode used")
    status: DataValidationStatus | None = Field(default=None, description="Execution status for data validation")
    status_reason: str | None = Field(default=None, description="Reason a check failed, was skipped or did not run")
    entity_statuses: dict[str, EntityDataValidationResult] = Field(
        default_factory=dict, description="Execution status and reason for each entity"
    )

    @model_validator(mode="after")
    def calculate_counts(self) -> "ValidationResult":
        """Calculate error and warning counts from lists."""
        self.error_count = len(self.errors)
        self.warning_count = len(self.warnings)
        return self

    @property
    def total_issues(self) -> int:
        """Total number of issues (errors + warnings + info)."""
        return self.error_count + self.warning_count + len(self.info)

    def get_errors_for_entity(self, entity_name: str) -> list[ValidationError]:
        """Get all errors for a specific entity."""
        return [e for e in self.errors if e.entity == entity_name]

    def get_warnings_for_entity(self, entity_name: str) -> list[ValidationError]:
        """Get all warnings for a specific entity."""
        return [e for e in self.warnings if e.entity == entity_name]
