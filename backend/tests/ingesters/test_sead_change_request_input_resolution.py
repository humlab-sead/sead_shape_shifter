"""Tests for SEAD change request input resolution of the run ID."""

from datetime import datetime
from pathlib import Path
from types import MappingProxyType

import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from backend.app.ingesters import IngesterConfig
from ingesters.sead_change_request.contracts import (
    CHANGE_REQUEST_FILE_INPUT_RETIRED_MESSAGE,
    SourceTableBundle,
    SubmissionContext,
    TrustedProjectContext,
)
from ingesters.sead_change_request.input_resolution import (
    DeployStrategyError,
    IdentityAssignmentError,
    ReconciliationApprovalError,
    SourceBundleError,
    SubmissionContextError,
    TargetModelError,
    _build_source_bundle,
    _resolve_deploy_strategy,
    _resolve_foreign_key_value_sources,
    _resolve_identity_assignments,
    _resolve_run_id,
    _resolve_source_bundle,
    _resolve_staging_target_schema,
    _resolve_submission_context,
    _resolve_trusted_project_context,
    resolve_inputs,
)
from ingesters.sead_change_request.sql_builder import (
    COPY_CSV_DEPLOY_ARTIFACT_STRATEGY,
    INLINE_STAGING_DEPLOY_ARTIFACT_STRATEGY,
    CopyCsvDeployStrategy,
    InlineInsertDeployStrategy,
    InlineStagingDeployStrategy,
)
from src.target_model.models import TargetModel


def _config_with_context(context_data: dict) -> IngesterConfig:
    return IngesterConfig(
        host="localhost",
        port=5432,
        dbname="test_db",
        user="test_user",
        submission_name="test_submission",
        data_types="test",
        extra={"submission_context": context_data},
    )


class TestResolveRunId:
    """Tests for run-ID persistence and minting."""

    def test_persisted_run_id_is_preserved(self):
        run_id = _resolve_run_id({"run_id": "run-123"})

        assert run_id == "run-123"

    def test_missing_run_id_mints_a_uuid(self):
        run_id = _resolve_run_id({})

        assert run_id is not None
        assert run_id != ""

    def test_submission_context_preserves_supplied_run_id(self):
        context = _resolve_submission_context(
            _config_with_context(
                {
                    "submission_name": "test-submission",
                    "project_name": "test-project",
                    "timestamp": "2026-05-23T22:00:00",
                    "datatype": "mal",
                    "identifier": "TEST_SUBMISSION",
                    "run_id": "run-456",
                }
            )
        )

        assert context.run_id == "run-456"

    def test_submission_context_mints_run_id_when_absent(self):
        context = _resolve_submission_context(
            _config_with_context(
                {
                    "submission_name": "test-submission",
                    "project_name": "test-project",
                    "timestamp": "2026-05-23T22:00:00",
                    "datatype": "mal",
                    "identifier": "TEST_SUBMISSION",
                }
            )
        )

        assert context.run_id is not None
        assert context.run_id != ""

    def test_submission_context_instance_mints_run_id_when_absent(self):
        existing = SubmissionContext(
            submission_name="test-submission",
            project_name="test-project",
            timestamp=datetime(2026, 5, 23, 22, 0, 0),
        )
        config = IngesterConfig(
            host="localhost",
            port=5432,
            dbname="test_db",
            user="test_user",
            submission_name="test_submission",
            data_types="test",
            extra={"submission_context": existing},
        )

        context = _resolve_submission_context(config)

        assert context.run_id is not None
        assert context.run_id != ""


class TestResolveDeployStrategy:
    """Tests for selecting a deploy strategy and its required staging schema."""

    def test_absent_strategy_keeps_the_direct_default(self):
        config = _config_with_context({})

        strategy = _resolve_deploy_strategy(config)

        assert isinstance(strategy, InlineInsertDeployStrategy)
        assert _resolve_staging_target_schema(config) is None

    def test_copy_csv_stays_available_without_a_staging_schema(self):
        config = IngesterConfig(
            host="localhost",
            port=5432,
            dbname="test_db",
            user="test_user",
            extra={"deploy_strategy": COPY_CSV_DEPLOY_ARTIFACT_STRATEGY},
        )

        strategy = _resolve_deploy_strategy(config)

        assert isinstance(strategy, CopyCsvDeployStrategy)

    def test_inline_staging_uses_the_explicit_schema(self):
        config = IngesterConfig(
            host="localhost",
            port=5432,
            dbname="test_db",
            user="test_user",
            extra={"deploy_strategy": INLINE_STAGING_DEPLOY_ARTIFACT_STRATEGY, "staging_target_schema": "public"},
        )

        strategy = _resolve_deploy_strategy(config, _resolve_staging_target_schema(config))

        assert isinstance(strategy, InlineStagingDeployStrategy)
        assert strategy.target_schema == "public"

    def test_inline_staging_requires_a_schema(self):
        config = IngesterConfig(
            host="localhost",
            port=5432,
            dbname="test_db",
            user="test_user",
            extra={"deploy_strategy": INLINE_STAGING_DEPLOY_ARTIFACT_STRATEGY},
        )

        with pytest.raises(DeployStrategyError, match="requires a non-empty 'staging_target_schema'"):
            _resolve_deploy_strategy(config)

    @pytest.mark.parametrize("unsafe_schema", ["public; DROP TABLE x", "1public", "pub lic", ""])
    def test_inline_staging_rejects_an_unsafe_schema(self, unsafe_schema: str):
        config = IngesterConfig(
            host="localhost",
            port=5432,
            dbname="test_db",
            user="test_user",
            extra={"deploy_strategy": INLINE_STAGING_DEPLOY_ARTIFACT_STRATEGY, "staging_target_schema": unsafe_schema},
        )

        with pytest.raises(DeployStrategyError):
            _resolve_deploy_strategy(config, _resolve_staging_target_schema(config))

    def test_non_string_staging_schema_is_rejected(self):
        config = IngesterConfig(
            host="localhost",
            port=5432,
            dbname="test_db",
            user="test_user",
            extra={"staging_target_schema": 7},
        )

        with pytest.raises(DeployStrategyError, match="must be a string"):
            _resolve_staging_target_schema(config)

    def test_direct_strategy_rejects_a_staging_schema(self):
        config = IngesterConfig(
            host="localhost",
            port=5432,
            dbname="test_db",
            user="test_user",
            extra={"staging_target_schema": "public"},
        )

        with pytest.raises(DeployStrategyError, match="does not accept 'staging_target_schema'"):
            _resolve_deploy_strategy(config, _resolve_staging_target_schema(config))


class TestResolveForeignKeyValueSources:
    """Tests for the standalone target-model FK value-source input."""

    @staticmethod
    def _target_model(*, target_public_id: str | None = "location_type_id", target_table: str | None = "tbl_location_types", via=None):
        return TargetModel.model_validate(
            {
                "model": {"name": "Test", "version": "1"},
                "entities": {
                    "location_type": {"role": "lookup", "public_id": target_public_id, "target_table": target_table},
                    "location": {
                        "role": "fact",
                        "public_id": "location_id",
                        "foreign_keys": [{"entity": "location_type", **({"via": via} if via else {})}],
                    },
                },
                "constraints": [],
            }
        )

    def test_absent_map_defaults_to_local_ids(self):
        config = IngesterConfig(host="localhost", port=5432, dbname="test_db", user="test_user", extra={})

        assert not _resolve_foreign_key_value_sources(config, self._target_model())

    def test_resolve_inputs_carries_a_copy_of_the_checked_map(self):
        model = self._target_model()
        raw_sources = {"location": {"location_type": "public_id"}}
        config = IngesterConfig(
            host="localhost",
            port=5432,
            dbname="test_db",
            user="test_user",
            extra={
                "target_model": model,
                "foreign_key_value_sources": raw_sources,
                "submission_context": {
                    "submission_name": "test-submission",
                    "project_name": "test-project",
                    "timestamp": "2026-05-23T22:00:00",
                    "datatype": "mal",
                    "identifier": "TEST_SUBMISSION",
                },
            },
        )

        inputs = resolve_inputs(config, {"location": pd.DataFrame({"location_type_id": [42]})})

        assert inputs.foreign_key_value_sources == raw_sources
        assert inputs.foreign_key_value_sources is not raw_sources
        assert inputs.foreign_key_value_sources["location"] is not raw_sources["location"]

    @pytest.mark.parametrize("value_source", ["system_id", "public_id"])
    def test_accepts_explicit_supported_sources(self, value_source: str):
        config = IngesterConfig(
            host="localhost",
            port=5432,
            dbname="test_db",
            user="test_user",
            extra={"foreign_key_value_sources": {"location": {"location_type": value_source}}},
        )

        assert _resolve_foreign_key_value_sources(config, self._target_model()) == {"location": {"location_type": value_source}}

    @pytest.mark.parametrize(
        ("value_sources", "target_model", "message"),
        [
            ([], None, "must map source entity names"),
            ({"missing": {"location_type": "public_id"}}, None, "source entity 'missing'"),
            ({"location": {"missing": "public_id"}}, None, "target entity 'missing'"),
            ({"location": {"location_type": "system_id"}}, "no_fk", "no direct target-model foreign key"),
            ({"location": {"location_type": "local_id"}}, None, "must be 'system_id' or 'public_id'"),
            ({"location": {"location_type": "public_id"}}, "missing_public_id", "must declare public_id"),
            ({"location": {"location_type": "public_id"}}, "missing_table", "must declare target_table"),
            ({"location": {"location_type": "public_id"}}, "via", "uses via 'location_type_bridge'"),
        ],
    )
    def test_rejects_malformed_or_ineligible_maps(self, value_sources, target_model, message):
        config = IngesterConfig(
            host="localhost",
            port=5432,
            dbname="test_db",
            user="test_user",
            extra={"foreign_key_value_sources": value_sources},
        )
        model = self._target_model(
            target_public_id=None if target_model == "missing_public_id" else "location_type_id",
            target_table=None if target_model == "missing_table" else "tbl_location_types",
            via="location_type_bridge" if target_model == "via" else None,
        )
        if target_model == "no_fk":
            model.entities["location"].foreign_keys = []

        with pytest.raises(TargetModelError, match=message):
            _resolve_foreign_key_value_sources(config, model)


class TestResolveSourceBundle:
    """The retired file input must fail before config extras or file access."""

    @pytest.mark.parametrize("source", ["submission.xlsx", Path("submission.xlsx")])
    def test_string_and_path_sources_are_rejected(self, source: str | Path):
        config = IngesterConfig(host="localhost", port=5432, dbname="test_db", user="test_user")

        with pytest.raises(SourceBundleError, match=CHANGE_REQUEST_FILE_INPUT_RETIRED_MESSAGE):
            _resolve_source_bundle(config, source)

    @pytest.mark.parametrize(
        "extras",
        [
            {},
            {"source_bundle": SourceTableBundle(tables={"sample": pd.DataFrame({"sample_id": [1]})})},
            {"tables": {"sample": pd.DataFrame({"sample_id": [1]})}},
        ],
    )
    @pytest.mark.parametrize("source", ["submission.xlsx", Path("submission.xlsx")])
    def test_path_shaped_sources_cannot_select_extras(self, source: str | Path, extras: dict):
        config = IngesterConfig(host="localhost", port=5432, dbname="test_db", user="test_user", extra=extras)

        with pytest.raises(SourceBundleError, match=CHANGE_REQUEST_FILE_INPUT_RETIRED_MESSAGE):
            _resolve_source_bundle(config, source)

    def test_path_source_is_rejected_without_reading_the_file(self, tmp_path: Path):
        source_path = tmp_path / "submission.xlsx"
        source_path.write_bytes(b"not a workbook")
        config = IngesterConfig(
            host="localhost",
            port=5432,
            dbname="test_db",
            user="test_user",
            extra={"tables": {"sample": pd.DataFrame({"sample_id": [1]})}},
        )

        with pytest.raises(SourceBundleError, match=CHANGE_REQUEST_FILE_INPUT_RETIRED_MESSAGE):
            _resolve_source_bundle(config, source_path)

    def test_source_bundle_argument_is_accepted(self):
        bundle = SourceTableBundle(tables={"sample": pd.DataFrame({"sample_id": [1]})})
        config = IngesterConfig(host="localhost", port=5432, dbname="test_db", user="test_user")

        assert _resolve_source_bundle(config, bundle) is bundle

    def test_configured_source_bundle_is_accepted(self):
        bundle = SourceTableBundle(tables={"sample": pd.DataFrame({"sample_id": [1]})})
        config = IngesterConfig(host="localhost", port=5432, dbname="test_db", user="test_user", extra={"source_bundle": bundle})

        assert _resolve_source_bundle(config, None) is bundle

    def test_configured_tables_are_built_into_a_bundle(self):
        config = IngesterConfig(
            host="localhost",
            port=5432,
            dbname="test_db",
            user="test_user",
            extra={"tables": {"sample": pd.DataFrame({"sample_id": [1]})}},
        )

        bundle = _resolve_source_bundle(config, None)

        assert list(bundle.tables) == ["sample"]

    def test_non_dataframe_table_values_are_rejected_when_building_the_bundle(self):
        with pytest.raises(SourceBundleError, match="must be a pandas DataFrame"):
            _build_source_bundle({"sample": [{"sample_id": 1}]})

    def test_empty_table_mappings_are_rejected_when_building_the_bundle(self):
        with pytest.raises(SourceBundleError, match="No source tables were provided"):
            _build_source_bundle({})


class TestBuildSourceBundle:
    """The adapter copies caller frames and sanitizes only the copied columns."""

    def test_preserves_entity_names_values_dtypes_and_timezones(self):
        source_frame = pd.DataFrame(
            {
                "Sample ID": [1, 2],
                "Collected At": pd.Series(pd.to_datetime(["2026-05-23 10:15:00+02:00", "2026-05-24 11:30:00+02:00"])).dt.tz_convert(
                    "Europe/Stockholm"
                ),
            }
        )
        original_columns = source_frame.columns.tolist()

        bundle = _build_source_bundle({"sample": source_frame}, source_name="normalized submission")

        expected_frame = source_frame.copy()
        expected_frame.columns = ["sample_id", "collected_at"]
        copied_frame = bundle.tables["sample"]

        assert bundle.source_name == "normalized submission"
        assert list(bundle.tables) == ["sample"]
        assert copied_frame is not source_frame
        assert source_frame.columns.tolist() == original_columns
        assert_frame_equal(copied_frame, expected_frame)
        assert str(copied_frame["collected_at"].dt.tz) == "Europe/Stockholm"

    def test_sanitized_duplicate_columns_remain_unique(self):
        source_frame = pd.DataFrame([[1, 2]], columns=["Sample ID", "Sample ID"])

        bundle = _build_source_bundle({"sample": source_frame})

        assert bundle.tables["sample"].columns.tolist() == ["sample_id", "sample_id_1"]

    def test_internal_workflow_columns_keep_their_labels(self):
        source_frame = pd.DataFrame(
            {
                "Sample Name": ["new name"],
                "sample_name__existing": ["old name"],
                "_row_state": ["existing_entity"],
            }
        )

        bundle = _build_source_bundle({"sample": source_frame})

        assert bundle.tables["sample"].columns.tolist() == ["sample_name", "sample_name__existing", "_row_state"]

    def test_mapping_instances_are_accepted_by_source_resolution(self):
        config = IngesterConfig(host="localhost", port=5432, dbname="test_db", user="test_user")
        source = MappingProxyType({"sample": pd.DataFrame({"sample_id": [1]})})

        bundle = _resolve_source_bundle(config, source)

        assert list(bundle.tables) == ["sample"]
        assert bundle.tables["sample"]["sample_id"].tolist() == [1]

    def test_blank_table_names_are_rejected(self):
        with pytest.raises(SourceBundleError, match="must be non-empty strings"):
            _build_source_bundle({"   ": pd.DataFrame({"sample_id": [1]})})

    def test_non_string_table_names_are_rejected(self):
        with pytest.raises(SourceBundleError, match="must be non-empty strings"):
            _build_source_bundle({1: pd.DataFrame({"sample_id": [1]})})  # type: ignore[dict-item]


def _alias_context_values(**overrides: object) -> dict:
    values: dict[str, object] = {
        "project_name": "pilot",
        "provider_code": "SEAD",
        "provider_schema": "pilot",
        "scope_name": "provider://pilot",
        "data_provider_id": 51,
        "mapping_project_name": "pilot",
        "local_key_columns_by_entity": {"feature_type": ("feature_type_name",)},
        "verified_local_only_aliases": {"feature_type": {"C": "P"}, "method": {}},
    }
    values.update(overrides)
    return values


@pytest.mark.parametrize("typed", [True, False])
def test_trusted_context_keeps_verified_aliases(typed: bool):
    values = _alias_context_values()
    raw = TrustedProjectContext(**values) if typed else values

    context = _resolve_trusted_project_context(
        IngesterConfig(host="h", port=1, dbname="d", user="u", extra={"trusted_project_context": raw})
    )

    assert context is not None
    assert context.verified_local_only_aliases == {"feature_type": {"C": "P"}}


@pytest.mark.parametrize("typed", [True, False])
@pytest.mark.parametrize(
    ("overrides", "expected_error"),
    [
        ({"verified_local_only_aliases": ["C"]}, "must map entities"),
        ({"verified_local_only_aliases": {" ": {"C": "P"}}}, "non-empty entity names"),
        ({"verified_local_only_aliases": {"feature_type": ["C"]}}, "'feature_type' must map child keys"),
        ({"verified_local_only_aliases": {"feature_type": {" ": "P"}}}, "'feature_type' require non-empty child keys"),
        ({"verified_local_only_aliases": {"feature_type": {"C": 7}}}, "'feature_type' key 'C' requires a non-empty parent key"),
        ({"verified_local_only_aliases": {"feature_type": {"C": "C"}}}, "'feature_type' key 'C' cannot be its own parent"),
        ({"local_key_columns_by_entity": {}}, "local-only aliases for 'feature_type' require saved local-key columns"),
        ({"mapping_project_name": None}, "aliases require mapping sidecar metadata"),
    ],
)
def test_trusted_context_rejects_invalid_aliases(typed: bool, overrides: dict, expected_error: str):
    values = _alias_context_values(**overrides)
    raw = TrustedProjectContext(**values) if typed else values

    with pytest.raises(ReconciliationApprovalError, match=expected_error):
        _resolve_trusted_project_context(IngesterConfig(host="h", port=1, dbname="d", user="u", extra={"trusted_project_context": raw}))


def test_trusted_context_types_nullable_keys_from_a_dict():
    values = _alias_context_values(
        business_keys={"abundance": ["sample_name", "material"]},
        nullable_keys={"abundance": ["material"]},
    )

    context = _resolve_trusted_project_context(
        IngesterConfig(host="h", port=1, dbname="d", user="u", extra={"trusted_project_context": values})
    )

    assert context is not None
    assert context.nullable_keys == {"abundance": ("material",)}


def test_trusted_context_nullable_keys_default_to_empty():
    context = _resolve_trusted_project_context(
        IngesterConfig(host="h", port=1, dbname="d", user="u", extra={"trusted_project_context": _alias_context_values()})
    )

    assert context is not None
    assert context.nullable_keys == {}


@pytest.mark.parametrize(
    ("nullable_keys", "expected_error"),
    [
        (["material"], "nullable_keys must map entity names to key lists"),
        ({" ": ["material"]}, "nullable_keys requires non-empty entity names"),
        ({"abundance": "material"}, r"nullable_keys\['abundance'\] must be a list of column names"),
    ],
)
def test_trusted_context_rejects_invalid_nullable_keys(nullable_keys: object, expected_error: str):
    values = _alias_context_values(nullable_keys=nullable_keys)

    with pytest.raises(SubmissionContextError, match=expected_error):
        _resolve_trusted_project_context(IngesterConfig(host="h", port=1, dbname="d", user="u", extra={"trusted_project_context": values}))


def test_resolve_inputs_copies_verified_aliases():
    config = IngesterConfig(
        host="h",
        port=1,
        dbname="d",
        user="u",
        extra={
            "target_model": {
                "model": {"name": "SEAD Test Model", "version": "2.0.0"},
                "entities": {"feature_type": {"role": "classifier", "public_id": "feature_type_id"}},
                "constraints": [],
            },
            "submission_context": {
                "submission_name": "run",
                "project_name": "pilot",
                "timestamp": "2026-12-05T10:00:00",
                "datatype": "mal",
                "identifier": "RUN",
            },
            "trusted_project_context": _alias_context_values(),
        },
    )

    inputs = resolve_inputs(config, {"feature_type": pd.DataFrame({"feature_type_id": [None]})})

    assert inputs.local_only_aliases == {"feature_type": {"C": "P"}}


class TestResolveTrackedIdentityUuid:
    """The optional UUID of a supplied identity assignment."""

    @staticmethod
    def _config(**assignment: object) -> IngesterConfig:
        return IngesterConfig(
            host="localhost",
            port=5432,
            dbname="test_db",
            user="test_user",
            extra={"identity_assignments": {"site": {0: {"state": "newly_allocated_entity", "target_id": 501, **assignment}}}},
        )

    def test_accepts_a_uuid(self):
        config = self._config(tracked_identity_uuid="11111111-2222-5333-8444-555555555555")

        assert _resolve_identity_assignments(config)["site"][0].tracked_identity_uuid == "11111111-2222-5333-8444-555555555555"

    def test_uuid_is_optional(self):
        assert _resolve_identity_assignments(self._config())["site"][0].tracked_identity_uuid is None

    def test_refuses_a_value_that_is_not_a_uuid(self):
        with pytest.raises(IdentityAssignmentError, match="tracked_identity_uuid must be a UUID"):
            _resolve_identity_assignments(self._config(tracked_identity_uuid="not-a-uuid"))
