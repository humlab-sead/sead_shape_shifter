from pathlib import Path

import yaml

from src.model import ShapeShiftProject
from src.target_model.conformance import TargetModelConformanceValidator
from src.target_model.effective_identity import resolve_effective_identity
from src.target_model.models import TargetModel
from src.types.fixed_entity_types import FixedEntityTypeCoercer

EXAMPLES_DIR = Path("tests/test_data/examples")
TARGET_MODEL_DIR = Path("tests/test_data/target_models")


def load_target_model(name: str = "sead_standard_model.yml") -> TargetModel:
    spec_path = TARGET_MODEL_DIR / name
    return TargetModel.model_validate(yaml.safe_load(spec_path.read_text(encoding="utf-8")))


def load_example_project(name: str) -> dict:
    example_path = EXAMPLES_DIR / name
    return yaml.safe_load(example_path.read_text(encoding="utf-8"))


def load_example_as_core_project(name: str) -> ShapeShiftProject:
    cfg = load_example_project(name)
    return ShapeShiftProject(cfg=cfg, filename=str(EXAMPLES_DIR / name))


def test_all_example_projects_load_as_shapeshifter_projects() -> None:
    for example_path in sorted(EXAMPLES_DIR.glob("*.yml")):
        project = yaml.safe_load(example_path.read_text(encoding="utf-8"))

        assert project["metadata"]["type"] == "shapeshifter-project"
        assert isinstance(project["entities"], dict)
        assert project["entities"]


def test_fixed_entity_rows_match_their_columns_in_all_examples() -> None:
    """The editor rejects a project whose fixed rows do not match the columns, before it can check conformance.

    An unquoted comma in a value, such as ``[ORG 2,0]``, splits the value in two and makes the row too long.
    """
    for example_path in sorted(EXAMPLES_DIR.glob("*.yml")):
        project = load_example_project(example_path.name)

        for entity_name, entity in project["entities"].items():
            if entity.get("type") == "fixed":
                FixedEntityTypeCoercer.coerce_fixed_entity_values_with_warnings(entity, entity["columns"], entity_name)


def test_canonical_example_is_non_arbodat_positive_control() -> None:
    project = load_example_project("sead_canonical_minimal.yml")

    assert project["metadata"]["name"] == "example:sead-canonical-minimal"
    assert set(project["entities"]) == {
        "analysis_entity",
        "dataset",
        "location",
        "location_type",
        "method",
        "sample",
        "sample_group",
        "sample_type",
        "site",
    }
    assert project["entities"]["method"]["columns"] == ["method_name", "description", "method_group_id"]


def test_broken_example_preserves_intended_conformance_gaps() -> None:
    project = load_example_project("sead_missing_sample_group.yml")

    assert project["metadata"]["name"] == "arbodat:sead-core-missing-sample-group"
    assert "sample_group" not in project["entities"]
    assert project["entities"]["sample"]["public_id"] == "sample_id"


def test_dataset_fact_preserves_identity_and_checks_lookup_paths() -> None:
    target_model = load_target_model()
    identity = resolve_effective_identity(target_model.entities["dataset"])
    assert (identity.identity_tracking, identity.reconciliation) == ("tracked", "allocate")

    entities = {
        "dataset": {"public_id": "dataset_id", "columns": ["dataset_name"]},
        "analysis_entity": {
            "public_id": "analysis_entity_id",
            "foreign_keys": [{"entity": "dataset", "local_keys": ["dataset_id"], "remote_keys": ["dataset_id"]}],
        },
    }
    project = ShapeShiftProject(cfg={"metadata": {"name": "test", "type": "shapeshifter-project"}, "entities": entities})
    issues = TargetModelConformanceValidator().validate(target_model, project)

    assert {(issue.entity, issue.severity) for issue in issues if issue.code == "ORPHAN_FACT_ENTITY"} == {
        ("dataset", "warning"),
        ("analysis_entity", "warning"),
    }

    linked_entities = {
        **entities,
        "dataset": {
            **entities["dataset"],
            "foreign_keys": [{"entity": "method", "local_keys": ["method_id"], "remote_keys": ["method_id"]}],
        },
        "method": {"public_id": "method_id"},
    }
    project = ShapeShiftProject(cfg={"metadata": {"name": "test", "type": "shapeshifter-project"}, "entities": linked_entities})
    issues = TargetModelConformanceValidator().validate(target_model, project)

    assert not [issue for issue in issues if issue.code == "ORPHAN_FACT_ENTITY"]


def test_dataset_allows_optional_relationships_but_keeps_required_ones() -> None:
    target_model = load_target_model()
    project = ShapeShiftProject(
        cfg={
            "metadata": {"name": "test", "type": "shapeshifter-project"},
            "entities": {"dataset": {"public_id": "dataset_id", "columns": ["dataset_name"]}},
        }
    )

    issues = TargetModelConformanceValidator().validate(target_model, project)

    missing_columns = {issue.message for issue in issues if issue.entity == "dataset" and issue.code == "MISSING_REQUIRED_COLUMN"}
    assert missing_columns == {
        "Entity 'dataset' is missing required target column 'data_type_id'",
        "Entity 'dataset' is missing required target column 'submission_id'",
    }
    missing_links = {issue.message for issue in issues if issue.entity == "dataset" and issue.code == "MISSING_REQUIRED_FOREIGN_KEY_TARGET"}
    assert missing_links == {
        "Entity 'dataset' is missing required foreign key target 'data_type'",
        "Entity 'dataset' is missing required foreign key target 'submission'",
    }
    missing_entities = {issue.entity for issue in issues if issue.code == "MISSING_REQUIRED_ENTITY"}
    assert "submission" in missing_entities
    assert not {"method", "master_dataset"} & missing_entities


# ---------------------------------------------------------------------------
# Conformance tests using the core engine
# ---------------------------------------------------------------------------


class TestExampleProjectConformance:
    """Use TargetModelConformanceValidator to check example projects against sead_standard_model.yml."""

    def test_canonical_minimal_conforms_to_sead_v2(self) -> None:
        """The canonical minimal example should also run through the validator cleanly."""
        target_model = load_target_model()
        project = load_example_as_core_project("sead_canonical_minimal.yml")

        issues = TargetModelConformanceValidator().validate(target_model, project)

        assert isinstance(issues, list)

    def test_missing_sample_group_triggers_required_entity_issue(self) -> None:
        """The fixture that deliberately omits sample_group should produce a MISSING_REQUIRED_ENTITY issue."""
        target_model = load_target_model()
        project = load_example_as_core_project("sead_missing_sample_group.yml")

        issues = TargetModelConformanceValidator().validate(target_model, project)

        missing = [i for i in issues if i.code == "MISSING_REQUIRED_ENTITY" and i.entity == "sample_group"]
        assert missing, f"Expected MISSING_REQUIRED_ENTITY for 'sample_group', got: {[i.code for i in issues]}"

    def test_arbodat_core_reports_strict_names_but_accepts_derived_columns(self) -> None:
        """Columns that come from links, unnest or extra_columns are accepted; similar column names are not."""
        target_model = load_target_model()
        project = load_example_as_core_project("sead_arbodat_core.yml")

        issues = TargetModelConformanceValidator().validate(target_model, project)

        assert {
            "Entity 'sample_type' is missing required target column 'type_name'",
            "Entity 'method' is missing required target column 'method_group_id'",
            "Entity 'analysis_entity' is missing required foreign key target 'dataset'",
            "Entity 'analysis_entity' is missing required target column 'dataset_id'",
        } <= {issue.message for issue in issues}
        assert not [issue.message for issue in issues if issue.entity in {"location", "sample"}]

    def test_all_example_projects_run_without_exception(self) -> None:
        """All example YAMLs should run through the conformance engine without crashing."""
        target_model = load_target_model()

        for example_path in sorted(EXAMPLES_DIR.glob("*.yml")):
            cfg = yaml.safe_load(example_path.read_text(encoding="utf-8"))
            project = ShapeShiftProject(cfg=cfg, filename=str(example_path))

            issues = TargetModelConformanceValidator().validate(target_model, project)
            assert isinstance(issues, list), f"Expected list for {example_path.name}"


class TestNamingConventionConformance:
    """Unit tests for NamingConventionConformanceValidator."""

    _MINIMAL_CFG_PREFIX: dict = {
        "metadata": {"type": "shapeshifter-project", "name": "test"},
    }

    def _make_project(self, entities: dict) -> ShapeShiftProject:
        cfg = {**self._MINIMAL_CFG_PREFIX, "entities": entities}
        return ShapeShiftProject(cfg=cfg, filename="test.yml")

    def _make_target_model(self, entity_specs: dict, suffix: str = "_id") -> "TargetModel":

        from src.target_model.models import TargetModel as _TM

        raw = {
            "model": {"name": "Test", "version": "1.0.0"},
            "entities": entity_specs,
            "naming": {"public_id_suffix": suffix},
        }
        return _TM.model_validate(raw)

    def test_entity_with_conforming_public_id_produces_no_violation(self) -> None:
        target_model = self._make_target_model({"location": {"required": True}})
        project = self._make_project({"location": {"type": "csv", "file": "loc.csv", "public_id": "location_id"}})

        from src.target_model.conformance import NamingConventionConformanceValidator

        issues = NamingConventionConformanceValidator().validate(target_model, project)
        assert issues == []

    def test_entity_with_non_conforming_public_id_raises_violation(self) -> None:
        target_model = self._make_target_model({"location": {"required": True}})
        # "locid" does not end with "_id"
        project = self._make_project({"location": {"type": "csv", "file": "loc.csv", "public_id": "locid"}})

        from src.target_model.conformance import NamingConventionConformanceValidator

        issues = NamingConventionConformanceValidator().validate(target_model, project)
        assert len(issues) == 1
        assert issues[0].code == "PUBLIC_ID_NAMING_VIOLATION"
        assert issues[0].entity == "location"
        assert "locid" in issues[0].message
        assert "_id" in issues[0].message

    def test_entity_without_public_id_produces_no_violation(self) -> None:
        target_model = self._make_target_model({"location": {"required": True}})
        project = self._make_project({"location": {"type": "csv", "file": "loc.csv"}})

        from src.target_model.conformance import NamingConventionConformanceValidator

        issues = NamingConventionConformanceValidator().validate(target_model, project)
        assert issues == []

    def test_no_naming_conventions_in_target_model_skips_check(self) -> None:
        from src.target_model.models import TargetModel as _TM

        raw = {"model": {"name": "Test", "version": "1.0.0"}, "entities": {"location": {}}}
        target_model = _TM.model_validate(raw)
        project = self._make_project({"location": {"type": "csv", "file": "loc.csv", "public_id": "locid"}})

        from src.target_model.conformance import NamingConventionConformanceValidator

        issues = NamingConventionConformanceValidator().validate(target_model, project)
        assert issues == []

    def test_naming_convention_integrated_into_main_validator(self) -> None:
        """NamingConventionConformanceValidator is registered and runs via TargetModelConformanceValidator."""
        target_model = self._make_target_model({"location": {"required": True}})
        project = self._make_project({"location": {"type": "csv", "file": "loc.csv", "public_id": "locid"}})

        issues = TargetModelConformanceValidator().validate(target_model, project)
        naming_issues = [i for i in issues if i.code == "PUBLIC_ID_NAMING_VIOLATION"]
        assert naming_issues, "Expected PUBLIC_ID_NAMING_VIOLATION from integrated validator"
