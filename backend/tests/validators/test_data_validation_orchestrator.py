"""Tests for DataValidationOrchestrator and fetch strategies."""

from unittest.mock import AsyncMock, Mock, patch

import pandas as pd
import pytest

from backend.app.models.validation import DataValidationStatus, EntityDataValidationStatus
from backend.app.services.shapeshift_service import ProjectNormalizationResult, ShapeShiftService
from backend.app.validators.data_validation_orchestrator import (
    DataValidationOrchestrator,
    FullDataFetchStrategy,
    PreviewDataFetchStrategy,
    SinglePassDataFetchStrategy,
    TableStoreDataFetchStrategy,
)
from src.exceptions import MissingBusinessKeyError
from src.model import ShapeShiftProject
from src.normalizer import ShapeShifter
from src.specifications.constraints import ConstraintIssue
from src.table_store import TableStore
from src.validators.data_validators import DataValidationIssue, UnresolvedExtraColumnsValidator


@pytest.mark.asyncio
async def test_table_store_strategy_returns_existing_data():
    """Test TableStoreDataFetchStrategy returns data from provided table_store."""
    table_store: TableStore = TableStore(
        {
            "entity1": pd.DataFrame({"a": [1, 2, 3], "b": [4, 5, 6]}),
            "entity2": pd.DataFrame({"x": [7, 8], "y": [9, 10]}),
        }
    )

    strategy = TableStoreDataFetchStrategy(table_store)

    # Test fetching existing entity
    df = await strategy.fetch("any_project", "entity1")
    assert len(df) == 3
    assert list(df.columns) == ["a", "b"]

    # Test fetching another entity
    df2 = await strategy.fetch("any_project", "entity2")
    assert len(df2) == 2
    assert list(df2.columns) == ["x", "y"]

    with pytest.raises(KeyError, match="not available"):
        await strategy.fetch("any_project", "missing")


class _SinglePassServiceStub:
    """Minimal ShapeShiftService stand-in that returns a prepared normalization result."""

    def __init__(self, result: ProjectNormalizationResult) -> None:
        self.result: ProjectNormalizationResult = result
        self.calls: list[str] = []

    async def normalize_project(self, project_name: str) -> ProjectNormalizationResult:
        """Record the call and return the prepared result."""
        self.calls.append(project_name)
        return self.result


def _result_stub(
    table_store: TableStore,
    incomplete_entities: dict[str, str] | None = None,
) -> ProjectNormalizationResult:
    """Build a ProjectNormalizationResult with a normalizer stub."""
    normalizer = Mock()
    normalizer.unresolved_extra_columns = {}
    normalizer.linker.validators = []
    return ProjectNormalizationResult(
        table_store=table_store,
        validation_issues_by_entity={},
        incomplete_entities=incomplete_entities or {},
        normalizer=normalizer,
        project_version=1,
    )


@pytest.mark.asyncio
async def test_single_pass_strategy_normalizes_once_and_serves_entities():
    """The strategy normalizes the project once and returns each produced entity."""
    table_store = TableStore(
        {
            "site": pd.DataFrame({"site_id": [1, 2]}),
            "sample": pd.DataFrame({"sample_id": [10]}),
        }
    )
    service = _SinglePassServiceStub(_result_stub(table_store))
    strategy = SinglePassDataFetchStrategy(service)  # type: ignore[arg-type]

    await strategy.prepare("test_project")
    site_df = await strategy.fetch("test_project", "site")
    sample_df = await strategy.fetch("test_project", "sample")

    assert service.calls == ["test_project"]
    assert list(site_df["site_id"]) == [1, 2]
    assert list(sample_df["sample_id"]) == [10]


@pytest.mark.asyncio
async def test_single_pass_strategy_reports_incomplete_entity_reason():
    """An entity that could not be normalized raises with its failure reason."""
    service = _SinglePassServiceStub(_result_stub(TableStore({}), {"sample": "missing value column"}))
    strategy = SinglePassDataFetchStrategy(service)  # type: ignore[arg-type]

    await strategy.prepare("test_project")

    with pytest.raises(RuntimeError, match="missing value column"):
        await strategy.fetch("test_project", "sample")


@pytest.mark.asyncio
async def test_single_pass_strategy_requires_prepare():
    """Fetching before preparation is a programming error, not a data error."""
    strategy = SinglePassDataFetchStrategy(_SinglePassServiceStub(_result_stub(TableStore({}))))  # type: ignore[arg-type]

    with pytest.raises(RuntimeError, match="was not normalized"):
        await strategy.fetch("test_project", "site")


@pytest.mark.asyncio
async def test_orchestrator_single_pass_marks_only_failed_entity():
    """One failing entity must not hide validation results for the rest of the project."""
    table_store = TableStore({"site": pd.DataFrame({"site_id": [1, 2]})})
    service = _SinglePassServiceStub(_result_stub(table_store, {"sample": "missing value column"}))
    strategy = SinglePassDataFetchStrategy(service)  # type: ignore[arg-type]
    orchestrator = DataValidationOrchestrator(fetch_strategy=strategy)

    core_project = ShapeShiftProject(
        cfg={
            "entities": {
                "site": {"columns": ["site_id"]},
                "sample": {"columns": ["sample_id"]},
            }
        }
    )

    issues = await orchestrator.validate_all_entities(
        core_project=core_project,
        project_name="test_project",
        entity_names=["site", "sample"],
    )

    assert isinstance(issues, list)
    assert orchestrator.entity_statuses["site"].status == EntityDataValidationStatus.COMPLETED
    assert orchestrator.entity_statuses["sample"].status == EntityDataValidationStatus.FAILED
    assert "missing value column" in (orchestrator.entity_statuses["sample"].reason or "")
    assert orchestrator.status == DataValidationStatus.PARTIAL


@pytest.mark.asyncio
async def test_orchestrator_with_table_store_strategy():
    """Test orchestrator with TableStoreDataFetchStrategy injected."""
    # Pre-existing table store
    table_store = TableStore(
        {
            "test_entity": pd.DataFrame({"col1": [1, 2], "col2": [3, 4]}),
        }
    )

    # Mock core project
    mock_core_project = Mock()
    mock_core_project.cfg.get.return_value = {
        "test_entity": {
            "columns": ["col1", "col2"],
            "keys": ["col1"],
        }
    }

    # Inject TableStoreDataFetchStrategy
    strategy = TableStoreDataFetchStrategy(table_store)
    orchestrator = DataValidationOrchestrator(fetch_strategy=strategy)

    # Validate entities
    issues = await orchestrator.validate_all_entities(
        core_project=mock_core_project,
        project_name="test_project",
        entity_names=["test_entity"],
    )

    # Should return domain ValidationIssues (not API models)
    assert isinstance(issues, list)


@pytest.mark.asyncio
async def test_orchestrator_validates_unnested_copy_without_reporting_its_source() -> None:
    """Validate a normalized copy without requiring its discarded source column."""
    source = pd.DataFrame({"Projekt": ["19_0013"], "Befu": ["1"], "Anmerkung": ["A note"]})
    project = ShapeShiftProject(
        cfg={
            "entities": {
                "survey": {"columns": ["Projekt", "Befu", "Anmerkung"]},
                "feature_property": {
                    "type": "entity",
                    "source": "survey",
                    "public_id": "feature_property_id",
                    "columns": ["Projekt", "Befu", "Anmerkung"],
                    "keys": ["Projekt", "Befu", "property_type"],
                    "extra_columns": {
                        "property_group": "feature_property_scope",
                        "Remarks on the feature": "Anmerkung",
                    },
                    "unnest": {
                        "id_vars": ["Projekt", "Befu", "property_group"],
                        "value_vars": ["Remarks on the feature"],
                        "var_name": "property_type",
                        "value_name": "property_value",
                    },
                },
            }
        }
    )
    normalizer = ShapeShifter(project=project, default_entity="survey", table_store=TableStore({"survey": source}))
    await normalizer.normalize()
    result = normalizer.table_store["feature_property"]
    orchestrator = DataValidationOrchestrator(fetch_strategy=TableStoreDataFetchStrategy(normalizer.table_store))

    issues = await orchestrator.validate_all_entities(
        core_project=project,
        project_name="test_project",
        entity_names=["feature_property"],
        validators=["column_exists"],
    )

    assert "Anmerkung" not in result.columns
    assert result["property_value"].tolist() == ["A note"]
    assert not [issue for issue in issues if issue.code == "COLUMN_NOT_FOUND"]


@pytest.mark.asyncio
async def test_orchestrator_reports_unproduced_business_key():
    """Data validation reports a business key the entity output does not contain."""
    table_store = TableStore(
        {
            "test_entity": pd.DataFrame({"col1": [1, 2], "col2": [3, 4]}),
        }
    )

    mock_core_project = Mock()
    mock_core_project.cfg.get.return_value = {
        "test_entity": {
            "columns": ["col1", "col2"],
            "keys": ["col1", "missing_key"],
        }
    }

    strategy = TableStoreDataFetchStrategy(table_store)
    orchestrator = DataValidationOrchestrator(fetch_strategy=strategy)

    issues = await orchestrator.validate_all_entities(
        core_project=mock_core_project,
        project_name="test_project",
        entity_names=["test_entity"],
    )

    key_issues = [issue for issue in issues if issue.code == "BUSINESS_KEY_NOT_PRODUCED"]
    assert len(key_issues) == 1
    assert key_issues[0].entity == "test_entity"
    assert key_issues[0].field == "keys"
    assert key_issues[0].column == "missing_key"
    assert "missing_key" in key_issues[0].message


@pytest.mark.asyncio
async def test_orchestrator_marks_unavailable_entity_failed_without_dataframe_checks():
    """An unavailable table is a workflow failure, not an empty-data validation result."""

    class MissingKeyFetchStrategy(TableStoreDataFetchStrategy):
        """Strategy whose fetch fails the way normalization does for an unproduced key."""

        async def fetch(self, project_name: str, entity_name: str) -> pd.DataFrame:
            raise MissingBusinessKeyError(
                f"Entity '{entity_name}': key column(s) ['missing_key'] are missing from processed output.",
                entity_name=entity_name,
                missing_keys=["missing_key"],
            )

    mock_core_project = Mock()
    mock_core_project.cfg.get.return_value = {
        "test_entity": {
            "columns": ["col1"],
            "keys": ["missing_key"],
        }
    }

    strategy = MissingKeyFetchStrategy(TableStore())
    orchestrator = DataValidationOrchestrator(fetch_strategy=strategy)

    issues = await orchestrator.validate_all_entities(
        core_project=mock_core_project,
        project_name="test_project",
        entity_names=["test_entity"],
    )

    assert issues == []
    assert orchestrator.status == DataValidationStatus.FAILED
    assert orchestrator.entity_statuses["test_entity"].status == EntityDataValidationStatus.FAILED
    assert "missing_key" in (orchestrator.entity_statuses["test_entity"].reason or "")


@pytest.mark.asyncio
async def test_full_data_strategy_does_not_validate_partial_tables_after_normalization_error():
    """A normalization failure prevents dataframe validators from reading partial tables."""
    core_project = ShapeShiftProject(
        cfg={
            "entities": {
                "broken_entity": {"columns": ["value"], "keys": ["missing_key"]},
                "later_entity": {"columns": ["value"]},
            }
        }
    )
    normalizer = Mock()
    normalizer.table_store = TableStore(
        {
            "broken_entity": pd.DataFrame({"value": [1]}),
            "later_entity": pd.DataFrame(),
        }
    )
    normalizer.unresolved_extra_columns = {}
    normalizer.incomplete_entities = {}
    normalizer.normalize = AsyncMock(
        side_effect=MissingBusinessKeyError(
            "Entity 'broken_entity': key column(s) ['missing_key'] are missing.",
            entity_name="broken_entity",
            missing_keys=["missing_key"],
        )
    )
    project_service = Mock()
    project_service.load_project.return_value = Mock()
    strategy = FullDataFetchStrategy(project_service=project_service)
    orchestrator = DataValidationOrchestrator(fetch_strategy=strategy)

    with (
        patch("backend.app.validators.data_validation_orchestrator.ProjectMapper.to_core", return_value=core_project),
        patch("backend.app.validators.data_validation_orchestrator.ShapeShifter", return_value=normalizer),
    ):
        issues = await orchestrator.validate_all_entities(
            core_project=core_project,
            project_name="test_project",
        )

    normalizer.normalize.assert_awaited_once()
    assert issues == []
    assert orchestrator.status == DataValidationStatus.FAILED
    assert orchestrator.entity_statuses["broken_entity"].status == EntityDataValidationStatus.FAILED
    assert "missing_key" in (orchestrator.entity_statuses["broken_entity"].reason or "")
    assert orchestrator.entity_statuses["later_entity"].status == EntityDataValidationStatus.SKIPPED


@pytest.mark.asyncio
async def test_full_data_strategy_does_not_validate_incomplete_normalization_output():
    """An incomplete entity prevents dataframe checks from inspecting its pre-unnest frame."""
    core_project = ShapeShiftProject(
        cfg={
            "entities": {
                "broken_entity": {"columns": ["id", "metric"]},
                "later_entity": {"columns": ["value"]},
            }
        }
    )
    normalizer = Mock()
    normalizer.table_store = TableStore({"broken_entity": pd.DataFrame({"id": [1], "metric": [10]})})
    normalizer.unresolved_extra_columns = {}
    normalizer.incomplete_entities = {"broken_entity": "Unnest skipped because all `value_vars` columns overlap with `id_vars`: ['metric']"}
    normalizer.normalize = AsyncMock(return_value=normalizer)
    project_service = Mock()
    project_service.load_project.return_value = Mock()
    strategy = FullDataFetchStrategy(project_service=project_service)
    orchestrator = DataValidationOrchestrator(fetch_strategy=strategy)
    orchestrator._validate_entity = AsyncMock()

    with (
        patch("backend.app.validators.data_validation_orchestrator.ProjectMapper.to_core", return_value=core_project),
        patch("backend.app.validators.data_validation_orchestrator.ShapeShifter", return_value=normalizer),
    ):
        issues = await orchestrator.validate_all_entities(core_project=core_project, project_name="test_project")

    normalizer.normalize.assert_awaited_once()
    orchestrator._validate_entity.assert_not_awaited()
    assert issues == []
    assert orchestrator.status == DataValidationStatus.FAILED
    assert orchestrator.entity_statuses["broken_entity"].status == EntityDataValidationStatus.FAILED
    assert "overlap" in (orchestrator.entity_statuses["broken_entity"].reason or "")
    assert orchestrator.entity_statuses["later_entity"].status == EntityDataValidationStatus.SKIPPED


@pytest.mark.asyncio
async def test_sample_validation_continues_independent_previews_after_failure():
    """A failed preview skips its dependents but does not stop independent previews."""
    core_project = ShapeShiftProject(
        cfg={
            "entities": {
                "root": {"type": "entity", "columns": ["value"]},
                "dependent": {"type": "entity", "source": "root", "columns": ["value"]},
                "independent": {"type": "entity", "columns": ["value"]},
            }
        }
    )
    preview_service = Mock(spec=ShapeShiftService)
    preview_service.preview_entity = AsyncMock(
        side_effect=[
            RuntimeError("root preview failed"),
            Mock(rows=[{"value": 1}], validation_issues=[]),
        ]
    )
    orchestrator = DataValidationOrchestrator(fetch_strategy=PreviewDataFetchStrategy(preview_service))

    issues = await orchestrator.validate_all_entities(core_project, "test_project")

    assert issues == []
    assert preview_service.preview_entity.await_count == 2
    assert orchestrator.entity_statuses["root"].status == EntityDataValidationStatus.FAILED
    assert orchestrator.entity_statuses["dependent"].status == EntityDataValidationStatus.SKIPPED
    assert orchestrator.entity_statuses["independent"].status == EntityDataValidationStatus.COMPLETED
    assert orchestrator.status == DataValidationStatus.PARTIAL


@pytest.mark.asyncio
async def test_sample_validation_surfaces_preview_issues_without_dependency_duplicates():
    """Sample validation returns structured preview issues once, including dependency findings."""
    core_project = ShapeShiftProject(
        cfg={
            "entities": {
                "root": {"type": "entity", "columns": ["value"]},
                "dependent": {"type": "entity", "source": "root", "columns": ["value"]},
            }
        }
    )
    linker_issue = {
        "type": "row_count_mismatch",
        "severity": "warning",
        "local_entity": "root",
        "remote_entity": "source",
        "message": "root -> source: join changed the row count",
        "metadata": {"row_count_before": 2, "row_count_after": 1},
    }
    preview_service = Mock(spec=ShapeShiftService)
    preview_service.preview_entity = AsyncMock(
        side_effect=[
            Mock(rows=[{"value": 1}], validation_issues=[linker_issue]),
            Mock(rows=[{"value": 1}], validation_issues=[linker_issue]),
        ]
    )
    orchestrator = DataValidationOrchestrator(fetch_strategy=PreviewDataFetchStrategy(preview_service))

    issues = await orchestrator.validate_all_entities(core_project, "test_project")

    linker_issues = [issue for issue in issues if issue.code == "ROW_COUNT_MISMATCH"]
    assert len(linker_issues) == 1
    assert linker_issues[0].severity == "warning"
    assert linker_issues[0].entity == "root"
    assert linker_issues[0].message == linker_issue["message"]
    assert linker_issues[0].metadata == {
        "row_count_before": 2,
        "row_count_after": 1,
        "issue_type": "row_count_mismatch",
        "remote_entity": "source",
    }


@pytest.mark.asyncio
async def test_preview_strategy_fetches_from_service():
    """Test PreviewDataFetchStrategy uses preview service."""
    mock_service = Mock(spec=ShapeShiftService)
    mock_result = Mock()
    mock_result.rows = [{"a": 1, "b": 2}, {"a": 3, "b": 4}]
    mock_result.validation_issues = []
    mock_service.preview_entity = AsyncMock(return_value=mock_result)

    strategy = PreviewDataFetchStrategy(mock_service, limit=100)

    df = await strategy.fetch("test_project", "test_entity")

    # Verify service was called correctly
    mock_service.preview_entity.assert_called_once_with(
        project_name="test_project",
        entity_name="test_entity",
        limit=100,
    )

    # Verify DataFrame was created from rows
    assert len(df) == 2
    assert list(df.columns) == ["a", "b"]


@pytest.mark.asyncio
async def test_preview_strategy_handles_empty_results():
    """Test PreviewDataFetchStrategy returns empty DataFrame when no rows."""
    mock_service = Mock(spec=ShapeShiftService)
    mock_result = Mock()
    mock_result.rows = []
    mock_result.validation_issues = []
    mock_service.preview_entity = AsyncMock(return_value=mock_result)

    strategy = PreviewDataFetchStrategy(mock_service)

    df = await strategy.fetch("test_project", "test_entity")

    assert df.empty


def test_orchestrator_with_injected_strategy():
    """Test orchestrator accepts injected fetch strategy."""
    table_store = TableStore(
        {
            "entity": pd.DataFrame({"a": [1]}),
        }
    )

    # Inject TableStoreDataFetchStrategy
    strategy = TableStoreDataFetchStrategy(table_store)
    orchestrator = DataValidationOrchestrator(fetch_strategy=strategy)

    # Verify strategy was injected
    assert orchestrator.fetch_strategy is strategy
    assert isinstance(orchestrator.fetch_strategy, TableStoreDataFetchStrategy)


@pytest.mark.asyncio
async def test_orchestrator_surfaces_unresolved_extra_columns_in_full_data_mode():
    """Full-data validation should report unresolved deferred extra_columns as structured issues."""
    core_project = ShapeShiftProject(
        cfg={
            "entities": {
                "sample": {
                    "type": "fixed",
                    "public_id": "sample_id",
                    "keys": ["sample_name"],
                    "columns": ["sample_name"],
                    "values": [["Soil"]],
                    "extra_columns": {
                        "sample_label": "=concat(sample_name, ' / ', country_name)",
                    },
                }
            }
        }
    )

    mock_project_service = Mock()
    mock_project_service.load_project.return_value = Mock()

    with patch("backend.app.validators.data_validation_orchestrator.ProjectMapper.to_core", return_value=core_project):
        strategy = FullDataFetchStrategy(mock_project_service)
        orchestrator = DataValidationOrchestrator(fetch_strategy=strategy)

        issues = await orchestrator.validate_all_entities(
            core_project=core_project,
            project_name="test_project",
            entity_names=["sample"],
        )

    unresolved_issues = [issue for issue in issues if issue.code == "EXTRA_COLUMN_UNRESOLVED"]

    assert len(unresolved_issues) == 1
    assert unresolved_issues[0].entity == "sample"
    assert unresolved_issues[0].field == "extra_columns.sample_label"
    assert "Entity 'sample', field 'extra_columns.sample_label':" in unresolved_issues[0].message
    assert "country_name" in unresolved_issues[0].message
    assert "=concat(sample_name, ' / ', country_name)" in unresolved_issues[0].message


@pytest.mark.asyncio
async def test_full_data_validation_surfaces_linker_issues_for_local_entity():
    """Complete validation maps linker findings to data issues for their local entity."""
    core_project = ShapeShiftProject(
        cfg={
            "entities": {
                "orders": {
                    "type": "fixed",
                    "public_id": "order_id",
                    "keys": ["value"],
                    "columns": ["value"],
                    "values": [[1]],
                }
            }
        }
    )
    linker_issue = ConstraintIssue(
        issue_type="row_count_mismatch",
        severity="warning",
        local_entity="orders",
        remote_entity="customers",
        message="orders -> customers: join changed the row count",
        metadata={"row_count_before": 4, "row_count_after": 2},
    )
    normalizer = Mock()
    normalizer.table_store = TableStore({"orders": pd.DataFrame({"value": [1]})})
    normalizer.unresolved_extra_columns = {}
    normalizer.incomplete_entities = {}
    normalizer.normalize = AsyncMock()
    normalizer.linker.validators = [Mock(issues=[linker_issue])]
    project_service = Mock()
    project_service.load_project.return_value = Mock()

    with (
        patch("backend.app.validators.data_validation_orchestrator.ProjectMapper.to_core", return_value=core_project),
        patch("backend.app.validators.data_validation_orchestrator.ShapeShifter", return_value=normalizer),
    ):
        strategy = FullDataFetchStrategy(project_service)
        orchestrator = DataValidationOrchestrator(fetch_strategy=strategy)

        issues = await orchestrator.validate_all_entities(core_project, "test_project")

    linker_issues = [issue for issue in issues if issue.code == "ROW_COUNT_MISMATCH"]
    assert len(linker_issues) == 1
    assert linker_issues[0].severity == "warning"
    assert linker_issues[0].entity == "orders"
    assert linker_issues[0].message == linker_issue.message
    assert linker_issues[0].metadata == {
        "row_count_before": 4,
        "row_count_after": 2,
        "issue_type": "row_count_mismatch",
        "remote_entity": "customers",
    }


@pytest.mark.asyncio
async def test_full_data_validation_with_unresolved_extra_columns():
    """Test full data validation detects unresolved extra_columns.

    This test verifies that the validation system correctly identifies
    extra_columns that reference non-existent columns after normalization.
    """
    # Create a minimal test project with intentionally unresolved extra_columns
    test_config: dict = {
        "metadata": {"name": "test_unresolved", "description": "Test unresolved extra columns"},
        "options": {"data_sources": {}},
        "entities": {
            "test_entity": {
                "type": "fixed",
                "columns": ["col_a", "col_b"],
                "values": [[1, 2], [3, 4]],
                "keys": ["col_a"],
                "public_id": "test_entity_id",
                "extra_columns": {
                    "valid_concat": "=concat(col_a, col_b)",  # Should resolve
                    "invalid_ref": "nonexistent_column",  # Should NOT resolve
                    "invalid_formula": "=upper(missing_col)",  # Should NOT resolve
                },
            }
        },
    }

    project = ShapeShiftProject(cfg=test_config)

    # Run full normalization
    normalizer = ShapeShifter(project)
    await normalizer.normalize()

    # Verify unresolved extra columns were tracked
    assert "test_entity" in normalizer.unresolved_extra_columns, "Should track unresolved extra columns"
    unresolved = normalizer.unresolved_extra_columns["test_entity"]

    print(f"\nUnresolved extra columns: {unresolved}")

    # Verify that the problematic extra_columns are in the unresolved set
    # Note: 'invalid_ref' referring to a plain column name may be handled differently than formulas
    assert len(unresolved) >= 1, f"Expected at least 1 unresolved extra column, found {len(unresolved)}"

    # Create a custom strategy that includes unresolved extra column issues
    class TestDataFetchStrategy(TableStoreDataFetchStrategy):
        """Custom strategy that includes unresolved extra column validation."""

        def __init__(self, table_store: TableStore, unresolved_map: dict[str, dict[str, dict]]) -> None:
            super().__init__(table_store)
            self.unresolved_map = unresolved_map

        async def get_additional_issues(self, project_name: str, entity_name: str) -> list[DataValidationIssue]:
            """Return unresolved extra column issues."""

            unresolved_extra_columns = self.unresolved_map.get(entity_name, {})
            return UnresolvedExtraColumnsValidator.validate(unresolved_extra_columns, entity_name)

    # Create validation strategy with unresolved tracking
    strategy = TestDataFetchStrategy(
        table_store=normalizer.table_store,
        unresolved_map=normalizer.unresolved_extra_columns,
    )
    orchestrator = DataValidationOrchestrator(fetch_strategy=strategy)

    # Run validation
    issues: list[DataValidationIssue] = await orchestrator.validate_all_entities(
        core_project=project,
        project_name="test_unresolved",
        entity_names=["test_entity"],
    )

    # Print validation issues for debugging
    print(f"\nFound {len(issues)} validation issues:")
    for issue in issues:
        print(f"  - {issue.severity} [{issue.code}] {issue.entity}.{issue.field}: {issue.message}")

    # Verify that unresolved extra column errors were detected
    unresolved_errors = [issue for issue in issues if issue.code == "EXTRA_COLUMN_UNRESOLVED"]

    assert len(unresolved_errors) >= 1, f"Expected unresolved extra column errors, found {len(unresolved_errors)}"

    # Verify error details mention the problematic extra columns
    error_messages = " ".join(issue.message for issue in unresolved_errors)
    assert (
        "invalid_" in error_messages.lower() or "missing" in error_messages.lower()
    ), f"Expected errors to mention missing columns, got: {error_messages}"


@pytest.mark.asyncio
async def test_orchestrator_attaches_saved_identity_to_each_integrity_issue():
    """Two links to the same remote entity keep their own saved index and signature."""
    core_project = ShapeShiftProject(
        cfg={
            "entities": {
                "orders": {
                    "columns": ["order_id", "customer_id", "customer_code"],
                    "foreign_keys": [
                        {"entity": "customers", "local_keys": ["customer_id"], "remote_keys": ["id"]},
                        {"entity": "customers", "local_keys": ["customer_code"], "remote_keys": ["code"]},
                    ],
                },
                "customers": {"columns": ["id", "code"], "public_id": "customer_public_id"},
            }
        }
    )
    table_store = TableStore(
        {
            "orders": pd.DataFrame({"order_id": [1, 2, 3], "customer_id": [1, 99, 98], "customer_code": ["A", "B", "Z"]}),
            "customers": pd.DataFrame({"id": [1], "code": ["A"]}),
        }
    )
    orchestrator = DataValidationOrchestrator(fetch_strategy=TableStoreDataFetchStrategy(table_store))

    issues = await orchestrator.validate_all_entities(core_project, "test_project", entity_names=["orders"])

    integrity_issues = [issue for issue in issues if issue.code == "FK_DATA_INTEGRITY"]
    saved_foreign_keys = core_project.get_table("orders").foreign_keys
    assert [issue.metadata["fk_index"] for issue in integrity_issues] == [0, 1]
    assert [issue.metadata["fk_signature"] for issue in integrity_issues] == [
        saved_foreign_keys[0].identity_signature,
        saved_foreign_keys[1].identity_signature,
    ]
    assert [issue.metadata["orphan_count"] for issue in integrity_issues] == [2, 2]


@pytest.mark.asyncio
async def test_orchestrator_keeps_saved_index_for_links_that_emit_no_integrity_issue():
    """A clean earlier link does not shift the index of the link that warns."""
    core_project = ShapeShiftProject(
        cfg={
            "entities": {
                "orders": {
                    "columns": ["order_id", "customer_id", "customer_code"],
                    "foreign_keys": [
                        {"entity": "customers", "local_keys": ["customer_id"], "remote_keys": ["id"]},
                        {"entity": "customers", "local_keys": ["customer_code"], "remote_keys": ["code"]},
                    ],
                },
                "customers": {"columns": ["id", "code"], "public_id": "customer_public_id"},
            }
        }
    )
    table_store = TableStore(
        {
            "orders": pd.DataFrame({"order_id": [1, 2, 3], "customer_id": [1, 1, 1], "customer_code": ["A", "B", "Z"]}),
            "customers": pd.DataFrame({"id": [1], "code": ["A"]}),
        }
    )
    orchestrator = DataValidationOrchestrator(fetch_strategy=TableStoreDataFetchStrategy(table_store))

    issues = await orchestrator.validate_all_entities(core_project, "test_project", entity_names=["orders"])

    integrity_issues = [issue for issue in issues if issue.code == "FK_DATA_INTEGRITY"]
    assert len(integrity_issues) == 1
    assert integrity_issues[0].metadata == {
        "orphan_count": 2,
        "fk_index": 1,
        "fk_signature": core_project.get_table("orders").foreign_keys[1].identity_signature,
    }


async def _check_link_on_public_id(
    *, local_key: str, codes: list[int], public_ids: list[int | None]
) -> tuple[pd.DataFrame, dict[str, str]]:
    """Link `dataset` to the public ID of `dataset_type`. Return the linked rows, and the code and text of each message about keys."""
    project = ShapeShiftProject(
        cfg={
            "metadata": {"name": "demo"},
            "entities": {
                "dataset": {
                    "type": "fixed",
                    "public_id": "dataset_id",
                    "keys": ["dataset_name"],
                    "columns": ["dataset_name", local_key],
                    "values": [[f"D{index}", code] for index, code in enumerate(codes)],
                    "foreign_keys": [
                        {"entity": "dataset_type", "local_keys": [local_key], "remote_keys": ["dataset_type_id"], "how": "left"}
                    ],
                },
                "dataset_type": {
                    "type": "fixed",
                    "public_id": "dataset_type_id",
                    "keys": ["type_name"],
                    "columns": ["type_name"],
                    "values": [[index, public_id, f"T{index}"] for index, public_id in enumerate(public_ids, start=1)],
                },
            },
        }
    )
    normalizer = ShapeShifter(project)
    await normalizer.normalize()
    orchestrator = DataValidationOrchestrator(fetch_strategy=TableStoreDataFetchStrategy(normalizer.table_store))

    issues = await orchestrator.validate_all_entities(project, "demo", entity_names=["dataset"])

    messages = {str(issue.code): issue.message for issue in issues if str(issue.code).startswith("FK_")}
    return normalizer.table_store["dataset"], messages


@pytest.mark.asyncio
@pytest.mark.parametrize("public_ids", [[50, 60], [None, None]], ids=["public IDs with values", "public IDs without values"])
async def test_link_on_a_public_id_that_finds_its_rows_gives_no_warning(public_ids: list[int | None]):
    """The link compares such a remote key with the parent's `system_id`, so the check must not use the public IDs."""
    linked, messages = await _check_link_on_public_id(local_key="type_number", codes=[1, 2], public_ids=public_ids)

    assert linked["dataset_type_id"].tolist() == [1, 2]
    assert messages == {}


@pytest.mark.asyncio
async def test_link_on_a_public_id_has_the_data_type_of_the_system_id():
    """Public IDs that are text do not matter for a link that compares whole numbers."""
    project = ShapeShiftProject(
        cfg={
            "entities": {
                "orders": {
                    "columns": ["customer_number"],
                    "foreign_keys": [{"entity": "customers", "local_keys": ["customer_number"], "remote_keys": ["customer_id"]}],
                },
                "customers": {"columns": ["customer_id"], "public_id": "customer_id"},
            }
        }
    )
    table_store = TableStore(
        {
            "orders": pd.DataFrame({"customer_number": [1, 2]}),
            "customers": pd.DataFrame({"system_id": [1, 2], "customer_id": ["C-1", "C-2"]}),
        }
    )
    orchestrator = DataValidationOrchestrator(fetch_strategy=TableStoreDataFetchStrategy(table_store))

    issues = await orchestrator.validate_all_entities(project, "demo", entity_names=["orders"])

    assert [issue.code for issue in issues if str(issue.code).startswith("FK_")] == []


@pytest.mark.asyncio
async def test_link_on_a_public_id_warns_about_the_values_that_the_link_does_not_find():
    """A public ID is not a `system_id`, so the link leaves the row without a parent."""
    linked, messages = await _check_link_on_public_id(local_key="type_number", codes=[1, 50], public_ids=[50, 60])

    assert linked["dataset_type_id"].isna().tolist() == [False, True]
    assert messages == {"FK_DATA_INTEGRITY": "1 foreign key value(s) not found in 'dataset_type' (50)"}


@pytest.mark.asyncio
async def test_skipped_link_on_a_public_id_is_still_compared_with_the_public_ids():
    """The child already has the foreign-key column, so nothing is linked and the column keeps its own values."""
    linked, messages = await _check_link_on_public_id(local_key="dataset_type_id", codes=[50, 70], public_ids=[50, 60])

    assert linked["dataset_type_id"].tolist() == [50, 70]
    assert messages == {"FK_DATA_INTEGRITY": "1 foreign key value(s) not found in 'dataset_type' (70)"}


def _key_project(*, bound: bool) -> ShapeShiftProject:
    """Returns a core project with one entity keyed on Fustel and EVNr."""
    metadata = {"data_provider_code": "provider-code", "provider_schema": "schema-code"} if bound else {}
    return ShapeShiftProject(
        cfg={"metadata": metadata, "entities": {"site": {"type": "entity", "keys": ["Fustel", "EVNr"], "columns": ["Fustel", "EVNr"]}}}
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("bound, severity", [(True, "error"), (False, "warning")])
async def test_orchestrator_reports_missing_key_values(bound: bool, severity: str):
    """A missing business key value is an error for a bound project and a warning for an unbound one."""
    table_store = TableStore({"site": pd.DataFrame({"Fustel": ["A", "B"], "EVNr": ["1", None]})})
    orchestrator = DataValidationOrchestrator(fetch_strategy=TableStoreDataFetchStrategy(table_store))

    issues = await orchestrator.validate_all_entities(core_project=_key_project(bound=bound), project_name="p")

    found = [i for i in issues if i.code == "MISSING_KEY_VALUE"]
    assert [(i.entity, i.column, i.severity) for i in found] == [("site", "EVNr", severity)]
    assert orchestrator.entity_statuses["site"].status == EntityDataValidationStatus.COMPLETED


@pytest.mark.asyncio
async def test_orchestrator_reports_no_missing_key_finding_when_values_are_present():
    table_store = TableStore({"site": pd.DataFrame({"Fustel": ["A", "B"], "EVNr": ["1", "2"]})})
    orchestrator = DataValidationOrchestrator(fetch_strategy=TableStoreDataFetchStrategy(table_store))

    issues = await orchestrator.validate_all_entities(core_project=_key_project(bound=True), project_name="p")

    assert not [i for i in issues if i.code == "MISSING_KEY_VALUE"]


@pytest.mark.asyncio
async def test_full_run_normalizes_without_enforcing_business_keys():
    """Validation must finish normalization so missing key values become findings, not a failed run."""
    core_project = _key_project(bound=True)
    normalizer = Mock()
    normalizer.table_store = TableStore({"site": pd.DataFrame({"Fustel": ["A"], "EVNr": [None]})})
    normalizer.unresolved_extra_columns = {}
    normalizer.incomplete_entities = {}
    normalizer.linker.validators = []
    normalizer.normalize = AsyncMock(return_value=normalizer)
    project_service = Mock()
    project_service.load_project.return_value = Mock()
    orchestrator = DataValidationOrchestrator(fetch_strategy=FullDataFetchStrategy(project_service=project_service))

    with (
        patch("backend.app.validators.data_validation_orchestrator.ProjectMapper.to_core", return_value=core_project),
        patch("backend.app.validators.data_validation_orchestrator.ShapeShifter", return_value=normalizer) as shape_shifter,
    ):
        issues = await orchestrator.validate_all_entities(core_project=core_project, project_name="p")

    shape_shifter.assert_called_once_with(core_project, enforce_business_keys=False)
    assert [i.code for i in issues if i.code == "MISSING_KEY_VALUE"] == ["MISSING_KEY_VALUE"]
