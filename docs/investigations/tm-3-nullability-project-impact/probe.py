"""Compare current and hypothetical nullability behavior with synthetic rows."""

import argparse
import asyncio
from pathlib import Path

import pandas as pd
import yaml

from ingesters.sead_change_request.contracts import (
    ChangeRequestPackage,
    ChangeRequestTable,
    ChangeRowState,
    DirectForeignKey,
    PlannedRowAction,
    PlannedTable,
)
from ingesters.sead_change_request.direct_fk_validation import validate_direct_foreign_keys
from ingesters.sead_change_request.target_projection import known_required_value_diagnostics
from src.reconciliation.curation import validate_curated_row
from src.target_model.data_validators import NullabilityConformanceValidator
from src.target_model.models import TargetModel

ROOT = Path(__file__).resolve().parents[3]


def data_codes(model: TargetModel, entity: str, column: str) -> list[str | None]:
    frame = pd.DataFrame({column: [None]})
    return [
        issue.code for issue in NullabilityConformanceValidator.validate(frame, model.entities[entity], entity) if issue.field == column
    ]


def curation_codes(model: TargetModel, entity: str, column: str) -> list[str]:
    return [
        issue.code for issue in validate_curated_row(entity, model.entities[entity], model, {column: None}, None) if issue.field == column
    ]


def projected_diagnostics(model: TargetModel, entity: str, column: str) -> list[str]:
    table = PlannedTable(
        entity_name=entity,
        frame=pd.DataFrame({column: [None]}),
        planned_actions=pd.Series([PlannedRowAction.ALLOCATE]),
    )
    return [message for message in known_required_value_diagnostics([table], model) if f"'{column}'" in message]


async def direct_diagnostics(model: TargetModel) -> list[str]:
    table = ChangeRequestTable(
        name="analysis_dating_range",
        frame=pd.DataFrame({"age_type_id": [None]}),
        row_states=pd.Series([ChangeRowState.NEWLY_ALLOCATED_ENTITY]),
    )
    package = ChangeRequestPackage(
        tables={"analysis_dating_range": table},
        direct_foreign_keys=[DirectForeignKey("analysis_dating_range", "age_type", "age_type_id")],
    )
    return await validate_direct_foreign_keys(package, model, checker=None)


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-path", type=Path, default=ROOT / "resources/target_models/sead_standard_model.yml")
    args = parser.parse_args()
    current = TargetModel.model_validate(yaml.safe_load(args.model_path.read_text(encoding="utf-8")))
    aligned = current.model_copy(deep=True)
    aligned.entities["site"].columns["site_name"].nullable = True
    aligned.entities["sample_group"].columns["site_id"].nullable = True
    aligned.entities["sample_group_sampling_context"].columns["sort_order"].nullable = False
    aligned.entities["analysis_dating_range"].columns["age_type_id"].nullable = False

    results = {
        "site_data": (data_codes(current, "site", "site_name"), data_codes(aligned, "site", "site_name")),
        "site_curation": (curation_codes(current, "site", "site_name"), curation_codes(aligned, "site", "site_name")),
        "site_projection": (projected_diagnostics(current, "site", "site_name"), projected_diagnostics(aligned, "site", "site_name")),
        "sort_data": (
            data_codes(current, "sample_group_sampling_context", "sort_order"),
            data_codes(aligned, "sample_group_sampling_context", "sort_order"),
        ),
        "sort_curation": (
            curation_codes(current, "sample_group_sampling_context", "sort_order"),
            curation_codes(aligned, "sample_group_sampling_context", "sort_order"),
        ),
        "sample_group_fk": (
            projected_diagnostics(current, "sample_group", "site_id"),
            projected_diagnostics(aligned, "sample_group", "site_id"),
        ),
        "age_direct_fk": (await direct_diagnostics(current), await direct_diagnostics(aligned)),
    }
    assert results["site_data"] == (["NULL_IN_REQUIRED_COLUMN"], [])
    assert results["site_curation"] == (["null_not_allowed"], [])
    assert len(results["site_projection"][0]) == 1 and not results["site_projection"][1]
    assert results["sort_data"] == ([], [])
    assert results["sort_curation"] == ([], ["null_not_allowed"])
    assert len(results["sample_group_fk"][0]) == len(results["sample_group_fk"][1]) == 1
    assert not results["age_direct_fk"][0] and len(results["age_direct_fk"][1]) == 1
    for name, (before, after) in results.items():
        print(f"{name}: before={before}; after={after}")


if __name__ == "__main__":
    asyncio.run(main())
