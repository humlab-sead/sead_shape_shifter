"""Tests for pure domain data validators."""

import numpy as np
import pandas as pd
import pytest

from src.validators.data_validators import (
    BusinessKeyProducedValidator,
    BusinessKeyValuesValidator,
    ColumnExistsValidator,
    DataTypeCompatibilityValidator,
    DataValidationIssue,
    DuplicateKeysValidator,
    ForeignKeyDataValidator,
    ForeignKeyIntegrityValidator,
    NaturalKeyUniquenessValidator,
    NonEmptyResultValidator,
    compare_foreign_key_values,
    to_key_scalar,
)


class TestColumnExistsValidator:
    """Tests for ColumnExistsValidator."""

    def test_validates_all_columns_exist(self):
        """Test passes when all configured columns exist."""
        df = pd.DataFrame({"a": [1, 2], "b": [3, 4], "c": [5, 6]})
        issues = ColumnExistsValidator.validate(df, ["a", "b"], "test_entity")
        assert not issues

    def test_reports_missing_columns(self):
        """Test reports errors for missing columns."""
        df = pd.DataFrame({"a": [1, 2], "b": [3, 4]})
        issues = ColumnExistsValidator.validate(df, ["a", "b", "c", "d"], "test_entity")

        assert len(issues) == 2
        assert all(issue.code == "COLUMN_NOT_FOUND" for issue in issues)
        assert all(issue.severity == "error" for issue in issues)
        assert {issue.message for issue in issues} == {
            "Column 'c' is configured but does not exist in data",
            "Column 'd' is configured but does not exist in data",
        }

    def test_empty_dataframe_no_errors(self):
        """Test empty DataFrame doesn't raise errors."""
        df = pd.DataFrame()
        issues = ColumnExistsValidator.validate(df, ["a", "b"], "test_entity")
        assert not issues

    def test_no_configured_columns_no_errors(self):
        """Test no configured columns doesn't raise errors."""
        df = pd.DataFrame({"a": [1, 2]})
        issues = ColumnExistsValidator.validate(df, [], "test_entity")
        assert not issues

    def test_unnest_value_vars_excluded_from_validation(self):
        """Test that columns in unnest.value_vars are not validated (they get melted)."""
        # After unnest operation, value_vars columns are melted away
        # DataFrame only has id_vars + var_name + value_name columns
        df = pd.DataFrame(
            {
                "site_id": [1, 2],
                "location_type": ["Ort", "Land"],
                "location_value": ["Berlin", "Germany"],
            }
        )

        # Entity config shows that Ort, Land, Staat are value_vars that got melted
        entity_config = {
            "columns": ["site_id", "Ort", "Land", "Staat"],  # Configured columns include value_vars
            "unnest": {
                "id_vars": ["site_id"],
                "value_vars": ["Ort", "Land", "Staat"],  # These got melted
                "var_name": "location_type",
                "value_name": "location_value",
            },
        }

        # Validation should ONLY check id_vars + var_name + value_name, not value_vars
        issues = ColumnExistsValidator.validate(
            df,
            entity_config["columns"],
            "location",
            entity_config,
        )

        # No errors because value_vars (Ort, Land, Staat) are excluded from validation
        assert not issues

    def test_unnest_discards_source_column_used_by_a_value_copy(self) -> None:
        """A source column used to create a melted copy is not expected in the output."""
        source = pd.DataFrame(
            {
                "Projekt": ["19_0013"],
                "Befu": ["1"],
                "property_group": ["feature_property_scope"],
                "Anmerkung": ["A note"],
                "Remarks on the feature": ["A note"],
            }
        )
        entity_config = {
            "columns": ["Projekt", "Befu", "Anmerkung"],
            "unnest": {
                "id_vars": ["Projekt", "Befu", "property_group"],
                "value_vars": ["Remarks on the feature"],
                "var_name": "property_type",
                "value_name": "property_value",
            },
        }
        df = source.melt(**entity_config["unnest"])

        issues = ColumnExistsValidator.validate(df, entity_config["columns"], "feature_property", entity_config)

        assert issues == []
        assert df.loc[0, "property_value"] == "A note"

    @pytest.mark.parametrize("missing", ["property_group", "property_type", "property_value"])
    def test_unnest_reports_missing_identifier_or_output_not_listed_in_columns(self, missing: str) -> None:
        """Check identifiers and melt outputs even when columns does not list them."""
        df = pd.DataFrame(
            {
                "Projekt": ["19_0013"],
                "property_group": ["feature_property_scope"],
                "property_type": ["Remarks on the feature"],
                "property_value": ["A note"],
            }
        ).drop(columns=[missing])
        entity_config = {
            "columns": ["Projekt", "Anmerkung"],
            "unnest": {
                "id_vars": ["Projekt", "property_group"],
                "value_vars": ["property_group", "Remarks on the feature"],
                "var_name": "property_type",
                "value_name": "property_value",
            },
        }

        issues = ColumnExistsValidator.validate(df, entity_config["columns"], "feature_property", entity_config)

        assert [issue.message for issue in issues] == [f"Column '{missing}' is configured but does not exist in data"]

    def test_unnest_reports_missing_non_value_vars(self):
        """Test that missing columns not in value_vars are still reported."""
        df = pd.DataFrame(
            {
                "location_type": ["Ort", "Land"],
                "location_value": ["Berlin", "Germany"],
            }
        )

        entity_config = {
            "columns": ["site_id", "Ort", "Land", "Staat"],
            "unnest": {
                "id_vars": ["site_id"],
                "value_vars": ["Ort", "Land", "Staat"],
                "var_name": "location_type",
                "value_name": "location_value",
            },
        }

        # site_id is NOT in value_vars, so it should be validated and reported missing
        issues = ColumnExistsValidator.validate(
            df,
            entity_config["columns"],
            "location",
            entity_config,
        )

        assert len(issues) == 1
        assert issues[0].code == "COLUMN_NOT_FOUND"
        assert "site_id" in issues[0].message

    def test_no_unnest_config_validates_all_columns(self):
        """Test that without unnest config, all columns are validated normally."""
        df = pd.DataFrame({"a": [1, 2]})
        entity_config = {"columns": ["a", "b", "c"]}

        issues = ColumnExistsValidator.validate(
            df,
            entity_config["columns"],
            "test_entity",
            entity_config,
        )

        assert len(issues) == 2
        assert {issue.message for issue in issues} == {
            "Column 'b' is configured but does not exist in data",
            "Column 'c' is configured but does not exist in data",
        }

    def test_unnest_validates_id_vars_but_not_value_vars(self):
        """Test that id_vars are validated while value_vars are excluded."""
        # DataFrame with only some id_vars and the melt output columns
        df = pd.DataFrame(
            {
                "Befu": [1, 2],
                # "Projekt": MISSING - this is an id_var and SHOULD be reported
                # "arbodat_code": MISSING - this is an id_var and SHOULD be reported
                "feature_property_type": ["FlSchn", "okBefu"],
                "feature_property_value": ["Yes", "Good"],
            }
        )

        entity_config = {
            "columns": ["Befu", "Projekt", "arbodat_code", "FlSchn", "okBefu", "BestJa"],
            "unnest": {
                "id_vars": ["Befu", "Projekt", "arbodat_code"],  # These MUST exist
                "value_vars": ["FlSchn", "okBefu", "BestJa"],  # These should NOT be validated
                "var_name": "feature_property_type",
                "value_name": "feature_property_value",
            },
        }

        issues = ColumnExistsValidator.validate(
            df,
            entity_config["columns"],
            "feature_property",
            entity_config,
        )

        # Should report ONLY missing id_vars (Projekt, arbodat_code)
        # Should NOT report missing value_vars (FlSchn, okBefu, BestJa are excluded)
        assert len(issues) == 2
        assert all(issue.code == "COLUMN_NOT_FOUND" for issue in issues)

        missing_column_names = {issue.message.split("'")[1] for issue in issues}
        assert missing_column_names == {"Projekt", "arbodat_code"}

        # Verify value_vars are NOT in the error messages
        all_messages = " ".join(issue.message for issue in issues)
        assert "FlSchn" not in all_messages
        assert "okBefu" not in all_messages
        assert "BestJa" not in all_messages


class TestBusinessKeyProducedValidator:
    """Tests for BusinessKeyProducedValidator."""

    def test_passes_when_all_keys_are_produced(self):
        """No issues when every configured key exists in the DataFrame."""
        df = pd.DataFrame({"a": [1, 2], "b": [3, 4]})

        issues = BusinessKeyProducedValidator.validate(df, ["a", "b"], "test_entity")

        assert issues == []

    def test_reports_missing_key_with_actionable_message(self):
        """A configured key absent from the data is reported with the agreed error content."""
        df = pd.DataFrame({"a": [1, 2], "b": [3, 4]})

        issues = BusinessKeyProducedValidator.validate(df, ["a", "missing_key"], "test_entity")

        assert len(issues) == 1
        issue = issues[0]
        assert issue.code == "BUSINESS_KEY_NOT_PRODUCED"
        assert issue.severity == "error"
        assert issue.entity == "test_entity"
        assert issue.field == "keys"
        assert issue.column == "missing_key"
        assert "missing_key" in issue.message
        assert "'keys' do not create output columns" in issue.message
        assert "'columns'" in (issue.suggestion or "")

    def test_reports_only_the_missing_keys(self):
        """Composite keys report only the keys the data does not contain."""
        df = pd.DataFrame({"a": [1, 2], "b": [3, 4]})

        issues = BusinessKeyProducedValidator.validate(df, ["a", "b", "c", "d"], "test_entity")

        assert {issue.column for issue in issues} == {"c", "d"}

    def test_empty_dataframe_no_errors(self):
        """An empty DataFrame is skipped, matching ColumnExistsValidator behavior."""
        df = pd.DataFrame()

        issues = BusinessKeyProducedValidator.validate(df, ["missing_key"], "test_entity")

        assert issues == []

    def test_no_keys_no_errors(self):
        """No configured keys produce no issues."""
        df = pd.DataFrame({"a": [1, 2]})

        issues = BusinessKeyProducedValidator.validate(df, [], "test_entity")

        assert issues == []


class TestBusinessKeyValuesValidator:
    """Tests for BusinessKeyValuesValidator."""

    def test_passes_when_every_key_value_is_present(self):
        df = pd.DataFrame({"a": ["x", "y"], "b": [0, 1]})

        assert not BusinessKeyValuesValidator.validate(df, ["a", "b"], "test_entity", bound=True)

    def test_reports_each_key_column_with_missing_values(self):
        df = pd.DataFrame({"a": ["x", None, ""], "b": [1, 2, None]}, index=[5, 6, 7])

        issues = BusinessKeyValuesValidator.validate(df, ["a", "b"], "test_entity", bound=True)

        assert [(i.code, i.column) for i in issues] == [("MISSING_KEY_VALUE", "a"), ("MISSING_KEY_VALUE", "b")]
        first = issues[0]
        assert first.entity == "test_entity"
        assert first.field == "keys"
        assert first.category == "data"
        assert "2 row(s)" in first.message and "row 6" in first.message
        assert first.suggestion is not None and "source value" in first.suggestion and "always populated" in first.suggestion
        assert first.auto_fixable is False

    def test_is_an_error_for_a_bound_project_and_a_warning_otherwise(self):
        df = pd.DataFrame({"a": ["x", None]})

        assert BusinessKeyValuesValidator.validate(df, ["a"], "e", bound=True)[0].severity == "error"
        assert BusinessKeyValuesValidator.validate(df, ["a"], "e", bound=False)[0].severity == "warning"

    def test_leaves_keys_that_are_not_produced_to_the_produced_check(self):
        df = pd.DataFrame({"a": [None]})

        assert not BusinessKeyValuesValidator.validate(df, ["absent"], "e", bound=True)

    def test_ignores_an_empty_table_and_empty_keys(self):
        assert not BusinessKeyValuesValidator.validate(pd.DataFrame({"a": []}), ["a"], "e", bound=True)
        assert not BusinessKeyValuesValidator.validate(pd.DataFrame({"a": [None]}), [], "e", bound=True)


class TestNaturalKeyUniquenessValidator:
    """Tests for NaturalKeyUniquenessValidator."""

    def test_validates_unique_keys(self):
        """Test passes when keys are unique."""
        df = pd.DataFrame({"a": [1, 2, 3], "b": ["x", "y", "z"]})
        issues = NaturalKeyUniquenessValidator.validate(df, ["a"], "test_entity")
        assert not issues

    def test_reports_duplicate_keys(self):
        """Test reports errors for duplicate keys."""
        df = pd.DataFrame(
            {
                "a": [1, 1, 2],
                "b": ["x", "x", "y"],
            }
        )
        issues = NaturalKeyUniquenessValidator.validate(df, ["a"], "test_entity")

        assert len(issues) == 1
        assert issues[0].code == "NON_UNIQUE_KEYS"
        assert issues[0].severity == "error"
        assert "not unique" in issues[0].message.lower()

    def test_composite_keys(self):
        """Test composite key uniqueness."""
        df = pd.DataFrame(
            {
                "a": [1, 1, 2, 2],
                "b": ["x", "y", "x", "x"],  # Composite (a,b) has duplicate (2, x)
            }
        )
        issues = NaturalKeyUniquenessValidator.validate(df, ["a", "b"], "test_entity")

        assert len(issues) == 1
        assert issues[0].code == "NON_UNIQUE_KEYS"

    def test_message_gives_the_number_of_rows_for_each_repeated_key(self):
        """Two repeated keys that differ from each other must not read as duplicates of each other."""
        df = pd.DataFrame(
            {
                "project": ["P1"] * 6,
                "fraction": ["ORG 0,5"] * 6,
                "contact_id": [1, 5, 1, 5, 5, 7],
            }
        )
        issues = NaturalKeyUniquenessValidator.validate(df, ["project", "fraction", "contact_id"], "test_entity")

        assert [i.message for i in issues] == [
            "Natural keys are not unique. 2 keys occur in more than one row: "
            "('P1', 'ORG 0,5', 1) in 2 rows, ('P1', 'ORG 0,5', 5) in 3 rows"
        ]
        assert issues[0].suggestion == "Fix data source to ensure uniqueness."

    def test_message_for_one_repeated_key(self):
        df = pd.DataFrame({"a": ["x", "x", "y"]})
        issues = NaturalKeyUniquenessValidator.validate(df, ["a"], "test_entity")

        assert [i.message for i in issues] == ["Natural keys are not unique. 1 key occurs in more than one row: ('x',) in 2 rows"]

    def test_message_lists_at_most_five_repeated_keys(self):
        df = pd.DataFrame({"a": [1, 2, 3, 4, 5, 6] * 2})
        issues = NaturalKeyUniquenessValidator.validate(df, ["a"], "test_entity")

        assert [i.message for i in issues] == [
            "Natural keys are not unique. 6 keys occur in more than one row, for example: "
            "(1,) in 2 rows, (2,) in 2 rows, (3,) in 2 rows, (4,) in 2 rows, (5,) in 2 rows"
        ]

    def test_message_counts_rows_with_a_missing_key_value(self):
        df = pd.DataFrame({"a": ["x", "x", "x", "y"], "b": [float("nan"), float("nan"), 1.0, float("nan")]})
        issues = NaturalKeyUniquenessValidator.validate(df, ["a", "b"], "test_entity")

        assert [i.message for i in issues] == ["Natural keys are not unique. 1 key occurs in more than one row: ('x', nan) in 2 rows"]

    def test_missing_key_columns_no_error(self):
        """Test missing key columns don't cause errors (ColumnExistsValidator handles this)."""
        df = pd.DataFrame({"a": [1, 2]})
        issues = NaturalKeyUniquenessValidator.validate(df, ["a", "missing"], "test_entity")
        assert not issues

    def test_single_row_no_error(self):
        """Test single row can't have duplicates."""
        df = pd.DataFrame({"a": [1]})
        issues = NaturalKeyUniquenessValidator.validate(df, ["a"], "test_entity")
        assert not issues


class TestNonEmptyResultValidator:
    """Tests for NonEmptyResultValidator."""

    def test_validates_non_empty_dataframe(self):
        """Test passes with data."""
        df = pd.DataFrame({"a": [1, 2, 3]})
        issues = NonEmptyResultValidator.validate(df, "test_entity")
        assert not issues

    def test_reports_empty_dataframe(self):
        """Test reports warning for empty DataFrame."""
        df = pd.DataFrame()
        issues = NonEmptyResultValidator.validate(df, "test_entity")

        assert len(issues) == 1
        assert issues[0].code == "EMPTY_RESULT"
        assert issues[0].severity == "warning"
        assert "no data" in issues[0].message.lower()


class TestDuplicateKeysValidator:
    """Tests for DuplicateKeysValidator (alias for NaturalKeyUniquenessValidator)."""

    def test_is_alias_for_uniqueness_validator(self):
        """Test DuplicateKeysValidator is equivalent to NaturalKeyUniquenessValidator."""
        df = pd.DataFrame({"a": [1, 1, 2]})

        issues_dup = DuplicateKeysValidator.validate(df, ["a"], "test")
        issues_unique = NaturalKeyUniquenessValidator.validate(df, ["a"], "test")

        assert len(issues_dup) == len(issues_unique)
        if issues_dup:
            assert issues_dup[0].code == issues_unique[0].code


class TestForeignKeyDataValidator:
    """Tests for ForeignKeyDataValidator."""

    def test_validates_fk_columns_exist(self):
        """Test passes when FK columns exist."""
        df = pd.DataFrame({"a": [1, 2], "b": [3, 4]})
        fk_config = {"local_keys": ["a", "b"], "remote_keys": ["x", "y"]}
        issues = ForeignKeyDataValidator.validate(df, fk_config, "test_entity")
        assert not issues

    def test_reports_missing_fk_columns(self):
        """Test reports errors for missing FK columns."""
        df = pd.DataFrame({"a": [1, 2]})
        fk_config = {"local_keys": ["a", "missing"], "remote_keys": ["x", "y"]}
        issues = ForeignKeyDataValidator.validate(df, fk_config, "test_entity")

        assert len(issues) == 1
        assert issues[0].code == "FK_LOCAL_COLUMN_MISSING"
        assert issues[0].severity == "error"
        assert "missing" in issues[0].message.lower()

    def test_no_local_keys_no_error(self):
        """Test no local_keys doesn't cause errors."""
        df = pd.DataFrame({"a": [1, 2]})
        fk_config = {"remote_keys": ["x"]}
        issues = ForeignKeyDataValidator.validate(df, fk_config, "test_entity")
        assert not issues


class TestForeignKeyIntegrityValidator:
    """Tests for ForeignKeyIntegrityValidator."""

    def test_validates_fk_integrity(self):
        """Test passes when all FK values exist in remote."""
        local_df = pd.DataFrame({"fk": [1, 2, 3]})
        remote_df = pd.DataFrame({"pk": [1, 2, 3, 4]})
        fk_config = {"local_keys": ["fk"], "remote_keys": ["pk"], "entity": "remote"}

        issues = ForeignKeyIntegrityValidator.validate(local_df, remote_df, fk_config, "local")
        assert not issues

    def test_reports_orphaned_fk_values(self):
        """Test reports warnings for orphaned FK values."""
        local_df = pd.DataFrame({"fk": [1, 2, 99]})
        remote_df = pd.DataFrame({"pk": [1, 2]})
        fk_config = {"local_keys": ["fk"], "remote_keys": ["pk"], "entity": "remote"}

        issues = ForeignKeyIntegrityValidator.validate(local_df, remote_df, fk_config, "local")

        assert len(issues) == 1
        assert issues[0].code == "FK_DATA_INTEGRITY"
        assert issues[0].severity == "warning"
        assert "not found" in issues[0].message.lower()
        assert issues[0].metadata == {"orphan_count": 1}

    def test_orphan_count_counts_distinct_missing_values(self):
        """Repeated local values count once per distinct missing key."""
        local_df = pd.DataFrame({"fk": [99, 99, 98, 1]})
        remote_df = pd.DataFrame({"pk": [1, 2]})
        fk_config = {"local_keys": ["fk"], "remote_keys": ["pk"], "entity": "remote"}

        issues = ForeignKeyIntegrityValidator.validate(local_df, remote_df, fk_config, "local")

        assert len(issues) == 1
        assert issues[0].metadata["orphan_count"] == 2
        assert "2 foreign key value(s) not found" in issues[0].message

    def test_composite_foreign_keys(self):
        """Test composite FK validation."""
        local_df = pd.DataFrame({"fk1": [1, 2], "fk2": ["a", "z"]})  # (2, z) missing
        remote_df = pd.DataFrame({"pk1": [1, 2], "pk2": ["a", "b"]})
        fk_config = {
            "local_keys": ["fk1", "fk2"],
            "remote_keys": ["pk1", "pk2"],
            "entity": "remote",
        }

        issues = ForeignKeyIntegrityValidator.validate(local_df, remote_df, fk_config, "local")

        assert len(issues) == 1
        assert issues[0].code == "FK_DATA_INTEGRITY"
        assert issues[0].metadata["orphan_count"] == 1

    def test_empty_remote_warning(self):
        """Test warning when remote entity is empty."""
        local_df = pd.DataFrame({"fk": [1, 2]})
        remote_df = pd.DataFrame({"pk": []})
        fk_config = {"local_keys": ["fk"], "remote_keys": ["pk"], "entity": "remote"}

        issues = ForeignKeyIntegrityValidator.validate(local_df, remote_df, fk_config, "local")

        assert len(issues) == 1
        assert issues[0].code == "FK_REMOTE_EMPTY"
        assert "no rows" in issues[0].message
        assert "'pk'" in issues[0].message
        assert issues[0].field == "foreign_keys[].entity"
        assert "orphan_count" not in issues[0].metadata

    def test_all_null_remote_key_names_the_column(self):
        """A remote key that is entirely null should not be reported as an empty entity."""
        local_df = pd.DataFrame({"fk": [1, 2]})
        remote_df = pd.DataFrame({"pk": [None, None], "other": ["a", "b"]})
        fk_config = {"local_keys": ["fk"], "remote_keys": ["pk"], "entity": "remote"}

        issues = ForeignKeyIntegrityValidator.validate(local_df, remote_df, fk_config, "local")

        assert len(issues) == 1
        issue = issues[0]
        assert issue.code == "FK_REMOTE_EMPTY"
        assert issue.severity == "warning"
        assert issue.field == "foreign_keys[].remote_keys"
        assert "orphan_count" not in issue.metadata
        # The remote entity has rows, so the message must not claim it is empty.
        assert "no rows" not in issue.message
        assert "'pk'" in issue.message
        assert "2 row(s)" in issue.message
        # The suggestion must point at the system_id convention.
        assert "system_id" in (issue.suggestion or "")
        assert "public_id" in (issue.suggestion or "")

    def test_partially_null_remote_key_is_not_remote_empty(self):
        """A remote key with at least one value should proceed to normal integrity checks."""
        local_df = pd.DataFrame({"fk": [1]})
        remote_df = pd.DataFrame({"pk": [None, 1]})
        fk_config = {"local_keys": ["fk"], "remote_keys": ["pk"], "entity": "remote"}

        issues = ForeignKeyIntegrityValidator.validate(local_df, remote_df, fk_config, "local")

        assert not issues

    def test_null_values_ignored(self):
        """Test null FK values are ignored."""
        local_df = pd.DataFrame({"fk": [1, None, 2]})
        remote_df = pd.DataFrame({"pk": [1, 2]})
        fk_config = {"local_keys": ["fk"], "remote_keys": ["pk"], "entity": "remote"}

        issues = ForeignKeyIntegrityValidator.validate(local_df, remote_df, fk_config, "local")
        assert not issues

    def test_null_key_components_match_only_when_null_keys_equal_is_enabled(self):
        """Null key components are compared when the FK opts into null equality."""
        local_df = pd.DataFrame({"site_name": ["Kville 1502", "Other site"], "event_number": [None, None]})
        remote_df = pd.DataFrame({"site_name": ["Kville 1502"], "event_number": [None]})
        fk_config = {
            "local_keys": ["site_name", "event_number"],
            "remote_keys": ["site_name", "event_number"],
            "entity": "site",
            "constraints": {"null_keys_equal": True},
        }

        issues = ForeignKeyIntegrityValidator.validate(local_df, remote_df, fk_config, "site_location")

        assert len(issues) == 1
        assert issues[0].code == "FK_DATA_INTEGRITY"
        assert "1 foreign key value(s) not found" in issues[0].message
        assert "Other site" in issues[0].message
        assert issues[0].metadata["orphan_count"] == 1


class TestForeignKeyComparison:
    """Tests for the shared local-versus-remote key comparison."""

    def test_agrees_with_the_validator_for_repeated_local_values(self):
        """Repeated local values count once and match the validator's orphan count."""
        local_df = pd.DataFrame({"fk": [99, 99, 98, 1]})
        remote_df = pd.DataFrame({"pk": [1, 2]})
        fk_config = {"local_keys": ["fk"], "remote_keys": ["pk"], "entity": "remote"}

        comparison = compare_foreign_key_values(local_df, remote_df, fk_config)
        issues = ForeignKeyIntegrityValidator.validate(local_df, remote_df, fk_config, "local")

        assert comparison.status == "unmatched"
        assert comparison.orphan_count == 2
        assert set(comparison.unmatched_keys) == {(98,), (99,)}
        assert issues[0].metadata["orphan_count"] == comparison.orphan_count

    def test_clean_input_is_matched(self):
        """A fully matched link reports matched with no unmatched keys."""
        local_df = pd.DataFrame({"fk": [1, 2, 3]})
        remote_df = pd.DataFrame({"pk": [1, 2, 3, 4]})
        fk_config = {"local_keys": ["fk"], "remote_keys": ["pk"], "entity": "remote"}

        comparison = compare_foreign_key_values(local_df, remote_df, fk_config)

        assert comparison.status == "matched"
        assert not comparison.unmatched_keys
        assert comparison.orphan_count == 0

    def test_missing_column_is_invalid_input(self):
        """A configured key column missing from the data is not an empty result."""
        local_df = pd.DataFrame({"fk": [1, 2]})
        remote_df = pd.DataFrame({"pk": [1, 2]})

        comparison = compare_foreign_key_values(local_df, remote_df, {"local_keys": ["missing"], "remote_keys": ["pk"]})

        assert comparison.status == "invalid_input"
        assert not comparison.unmatched_keys

    def test_empty_remote_frame_is_remote_empty(self):
        """An empty remote frame reports remote_empty rather than an empty unmatched set."""
        local_df = pd.DataFrame({"fk": [1, 2]})
        remote_df = pd.DataFrame({"pk": []})
        fk_config = {"local_keys": ["fk"], "remote_keys": ["pk"], "entity": "remote"}

        comparison = compare_foreign_key_values(local_df, remote_df, fk_config)

        assert comparison.status == "remote_empty"

    def test_all_null_remote_key_is_remote_empty(self):
        """A remote key that is entirely null leaves nothing to match against."""
        local_df = pd.DataFrame({"fk": [1, 2]})
        remote_df = pd.DataFrame({"pk": [None, None], "other": ["a", "b"]})
        fk_config = {"local_keys": ["fk"], "remote_keys": ["pk"], "entity": "remote"}

        comparison = compare_foreign_key_values(local_df, remote_df, fk_config)

        assert comparison.status == "remote_empty"

    def test_null_components_are_dropped_unless_null_keys_equal(self):
        """Without null equality, rows with a null key part are excluded from the comparison."""
        local_df = pd.DataFrame({"site_name": ["Kville 1502", "Other site"], "event_number": [None, None]})
        remote_df = pd.DataFrame({"site_name": ["Kville 1502"], "event_number": [None]})
        fk_config = {"local_keys": ["site_name", "event_number"], "remote_keys": ["site_name", "event_number"]}

        comparison = compare_foreign_key_values(local_df, remote_df, fk_config)

        assert comparison.status == "matched"

    def test_null_keys_equal_matches_the_validator_distinct_set(self):
        """With null equality, null key tuples are compared and agree with the validator."""
        local_df = pd.DataFrame({"site_name": ["Kville 1502", "Other site"], "event_number": [None, None]})
        remote_df = pd.DataFrame({"site_name": ["Kville 1502"], "event_number": [None]})
        fk_config = {
            "local_keys": ["site_name", "event_number"],
            "remote_keys": ["site_name", "event_number"],
            "entity": "site",
            "constraints": {"null_keys_equal": True},
        }

        comparison = compare_foreign_key_values(local_df, remote_df, fk_config)
        issues = ForeignKeyIntegrityValidator.validate(local_df, remote_df, fk_config, "site_location")

        assert comparison.status == "unmatched"
        assert comparison.unmatched_keys == (("Other site", None),)
        assert issues[0].metadata["orphan_count"] == comparison.orphan_count

    @pytest.mark.parametrize(
        "value, expected",
        [
            (np.int64(3), 3),
            (np.float64(2.5), 2.5),
            (np.bool_(True), True),
            (np.str_("abc"), "abc"),
            (float("nan"), None),
            (None, None),
        ],
    )
    def test_key_scalars_become_json_friendly(self, value, expected):
        """NumPy scalars normalize to Python scalars and null-like values become None."""
        assert to_key_scalar(value) == expected


class TestDataTypeCompatibilityValidator:
    """Tests for DataTypeCompatibilityValidator."""

    def test_validates_compatible_types(self):
        """Test passes for compatible types."""
        local_df = pd.DataFrame({"fk": [1, 2, 3]})
        remote_df = pd.DataFrame({"pk": [1, 2, 3]})
        fk_config = {"local_keys": ["fk"], "remote_keys": ["pk"], "entity": "remote"}

        issues = DataTypeCompatibilityValidator.validate(local_df, remote_df, fk_config, "local")
        assert not issues

    def test_warns_on_type_mismatch(self):
        """Test warns when types don't match."""
        local_df = pd.DataFrame({"fk": [1, 2, 3]})  # int
        remote_df = pd.DataFrame({"pk": ["a", "b", "c"]})  # object
        fk_config = {"local_keys": ["fk"], "remote_keys": ["pk"], "entity": "remote"}

        issues = DataTypeCompatibilityValidator.validate(local_df, remote_df, fk_config, "local")

        assert len(issues) == 1
        assert issues[0].code == "FK_TYPE_MISMATCH"
        assert issues[0].severity == "warning"

    def test_numeric_types_compatible(self):
        """Test numeric types are considered compatible."""
        local_df = pd.DataFrame({"fk": [1, 2, 3]})  # int64
        remote_df = pd.DataFrame({"pk": [1.0, 2.0, 3.0]})  # float64
        fk_config = {"local_keys": ["fk"], "remote_keys": ["pk"], "entity": "remote"}

        issues = DataTypeCompatibilityValidator.validate(local_df, remote_df, fk_config, "local")
        assert not issues

    def test_missing_columns_no_error(self):
        """Test missing columns don't cause errors (other validators handle this)."""
        local_df = pd.DataFrame({"a": [1]})
        remote_df = pd.DataFrame({"b": [2]})
        fk_config = {"local_keys": ["missing"], "remote_keys": ["b"], "entity": "remote"}

        issues = DataTypeCompatibilityValidator.validate(local_df, remote_df, fk_config, "local")
        assert not issues


class TestDataValidationIssue:
    """Tests for DataValidationIssue dataclass."""

    def test_creates_issue_with_defaults(self):
        """Test creating DataValidationIssue with default values."""
        issue = DataValidationIssue(
            severity="error",
            entity="test",
            field="col",
            message="test message",
            code="TEST_CODE",
        )

        assert issue.severity == "error"
        assert issue.entity == "test"
        assert issue.field == "col"
        assert issue.message == "test message"
        assert issue.code == "TEST_CODE"
        assert issue.suggestion is None
        assert issue.category == "data"
        assert issue.priority == "medium"
        assert issue.auto_fixable is False

    def test_creates_issue_with_all_fields(self):
        """Test creating DataValidationIssue with all fields specified."""
        issue = DataValidationIssue(
            severity="warning",
            entity="entity1",
            field="field1",
            message="Custom message",
            code="CUSTOM_CODE",
            suggestion="Fix it like this",
            category="config",
            priority="high",
            auto_fixable=True,
        )

        assert issue.severity == "warning"
        assert issue.suggestion == "Fix it like this"
        assert issue.category == "config"
        assert issue.priority == "high"
        assert issue.auto_fixable is True

    def test_exposes_core_issue_compatibility_aliases(self):
        """Test that DataValidationIssue also exposes the shared CoreIssue aliases."""
        issue = DataValidationIssue(severity="error", entity="entity1", field="field1", message="Custom message", code="CUSTOM_CODE")

        assert issue.entity_name == "entity1"
        assert issue.entity_field == "field1"
        assert issue.column_name is None
        assert not issue.kwargs

    def test_requires_non_empty_code(self):
        """Test that DataValidationIssue enforces the code invariant in __post_init__."""
        with pytest.raises(ValueError, match="requires a non-empty code"):
            DataValidationIssue(severity="error", entity="entity1", field="field1", message="Custom message", code=None)


class TestNullableKeyValidators:
    """Tests for the validators when `nullable_keys` declares columns."""

    def test_declared_column_gives_one_warning_with_its_count_in_a_bound_project(self):
        df = pd.DataFrame({"a": ["A", "B", "C"], "b": [None, "", "x"]})

        issues = BusinessKeyValuesValidator.validate(df, ["a", "b"], "abundance", bound=True, nullable_keys=["b"])

        assert [(i.code, i.severity, i.column) for i in issues] == [("MISSING_KEY_VALUE", "warning", "b")]
        assert "has a missing value in 2 row(s)" in issues[0].message
        assert "not dispatched" in (issues[0].suggestion or "")

    def test_undeclared_column_keeps_the_error_in_a_bound_project(self):
        df = pd.DataFrame({"a": [None, "B"], "b": [None, "x"]})

        issues = BusinessKeyValuesValidator.validate(df, ["a", "b"], "abundance", bound=True, nullable_keys=["b"])

        assert [(i.column, i.severity) for i in issues] == [("a", "error"), ("b", "warning")]

    def test_declared_column_without_missing_values_gives_no_issue(self):
        df = pd.DataFrame({"a": ["A", "B"], "b": ["x", "y"]})

        assert not BusinessKeyValuesValidator.validate(df, ["a", "b"], "abundance", bound=True, nullable_keys=["b"])

    def test_uniqueness_treats_every_kind_of_missing_value_as_one_value(self):
        df = pd.DataFrame({"a": ["A", "A"], "b": pd.Series(["", float("nan")], dtype=object)})

        issues = NaturalKeyUniquenessValidator.validate(df, ["a", "b"], "abundance", nullable_keys=["b"])

        assert [i.code for i in issues] == ["NON_UNIQUE_KEYS"]

    def test_uniqueness_keeps_the_kinds_apart_when_the_column_is_not_declared(self):
        df = pd.DataFrame({"a": ["A", "A"], "b": pd.Series(["", float("nan")], dtype=object)})

        assert not NaturalKeyUniquenessValidator.validate(df, ["a", "b"], "abundance")
