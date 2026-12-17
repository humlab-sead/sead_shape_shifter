"""Tests for stable business-key serialization used by SIMS identity work."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pandas as pd
import pytest

from src.business_keys import (
    BUSINESS_ID_FORMAT_VERSION,
    BusinessKeyError,
    business_id_for_row,
    business_key_errors,
    encode_business_key,
    find_missing_key_values,
    is_missing_key_value,
    is_provider_bound,
    normalize_missing_key_values,
    serialize_business_key,
)


class TestEncodeBusinessKey:
    """Tests for one row's normalized key parts."""

    def test_keeps_declared_key_order(self):
        parts = encode_business_key(["second", "first"], {"first": "A", "second": "B"})

        assert [part.column for part in parts] == ["second", "first"]
        assert [(part.type_tag, part.value) for part in parts] == [("string", "B"), ("string", "A")]

    def test_string_keeps_case_and_contents(self):
        parts = encode_business_key(["code"], {"code": "  Mixed Case  "})

        assert parts[0].type_tag == "string"
        assert parts[0].value == "  Mixed Case  "

    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            (5, "5"),
            (Decimal("5.00"), "5"),
            (5.25, "5.25"),
            (100.0, "100"),
        ],
    )
    def test_numbers_normalize_to_decimal_text(self, value, expected):
        parts = encode_business_key(["amount"], {"amount": value})

        assert parts[0].type_tag == "number"
        assert parts[0].value == expected

    def test_booleans_use_lowercase_text(self):
        assert encode_business_key(["flag"], {"flag": True})[0].value == "true"
        assert encode_business_key(["flag"], {"flag": False})[0].value == "false"

    def test_dates_use_iso_text(self):
        parts = encode_business_key(["day"], {"day": date(2026, 10, 18)})

        assert (parts[0].type_tag, parts[0].value) == ("date", "2026-10-18")

    def test_timezone_aware_datetimes_convert_to_utc(self):
        local = datetime(2026, 10, 18, 12, 0, tzinfo=timezone(timedelta(hours=2)))

        parts = encode_business_key(["at"], {"at": local})

        assert parts[0].type_tag == "datetime"
        assert parts[0].value == local.astimezone(timezone.utc).isoformat()

    def test_missing_value_is_rejected(self):
        with pytest.raises(BusinessKeyError, match="value is missing"):
            encode_business_key(["code"], {"code": None})

    def test_blank_string_is_rejected(self):
        with pytest.raises(BusinessKeyError, match="value is blank"):
            encode_business_key(["code"], {"code": "   "})

    def test_nan_is_rejected_as_missing(self):
        with pytest.raises(BusinessKeyError, match="value is missing"):
            encode_business_key(["amount"], {"amount": float("nan")})

    def test_infinity_is_rejected_as_not_finite(self):
        with pytest.raises(BusinessKeyError, match="not a finite number"):
            encode_business_key(["amount"], {"amount": float("inf")})

    def test_naive_datetime_is_rejected(self):
        with pytest.raises(BusinessKeyError, match="naive datetimes"):
            encode_business_key(["at"], {"at": datetime(2026, 10, 18, 12, 0)})

    def test_missing_column_is_rejected(self):
        with pytest.raises(BusinessKeyError, match="does not contain this column"):
            encode_business_key(["code"], {"other": "value"})

    def test_unsupported_type_is_rejected(self):
        with pytest.raises(BusinessKeyError, match="unsupported value type"):
            encode_business_key(["value"], {"value": object()})

    def test_empty_key_list_is_rejected(self):
        with pytest.raises(BusinessKeyError, match="at least one business key"):
            encode_business_key([], {"code": "A"})


class TestSerializeBusinessKey:
    """Tests for the serialized business ID shape."""

    def test_serializes_versioned_ordered_array(self):
        parts = encode_business_key(["code", "amount"], {"code": "A", "amount": 2})

        assert serialize_business_key(parts) == f'[{BUSINESS_ID_FORMAT_VERSION},[["code","string","A"],["amount","number","2"]]]'

    def test_serialization_is_deterministic(self):
        row = {"code": "A", "amount": 2}

        assert business_id_for_row(["code", "amount"], row) == business_id_for_row(["code", "amount"], row)

    def test_key_order_changes_the_business_id(self):
        row = {"first": "A", "second": "B"}

        assert business_id_for_row(["first", "second"], row) != business_id_for_row(["second", "first"], row)

    def test_non_key_fields_do_not_change_the_business_id(self):
        keys = ["code"]

        assert business_id_for_row(keys, {"code": "A", "name": "one"}) == business_id_for_row(keys, {"code": "A", "name": "two"})


class TestBusinessKeyErrors:
    """Tests for declared-key validation across one entity table."""

    def test_accepts_unique_present_keys(self):
        frame = pd.DataFrame({"site_code": ["A", "B"]})

        assert not business_key_errors("site", ["site_code"], frame)

    def test_rejects_empty_key_declaration(self):
        errors = business_key_errors("site", [], pd.DataFrame({"site_code": ["A"]}))

        assert errors == ["Tracked entity 'site' declares no business keys; declare ordered 'keys' in the project entity configuration"]

    def test_rejects_duplicate_key_declaration(self):
        errors = business_key_errors("site", ["a", "a"], pd.DataFrame({"a": ["1"]}))

        assert any("duplicate business key column(s): a" in error for error in errors)

    def test_rejects_managed_identifier_columns(self):
        errors = business_key_errors("site", ["system_id"], pd.DataFrame({"system_id": [1]}), public_id="site_id")
        errors_with_public_id = business_key_errors("site", ["site_id"], pd.DataFrame({"site_id": [1]}), public_id="site_id")

        assert any("managed identifier column(s) as business keys: system_id" in error for error in errors)
        assert any("managed identifier column(s) as business keys: site_id" in error for error in errors_with_public_id)

    def test_rejects_missing_key_column(self):
        errors = business_key_errors("site", ["site_code"], pd.DataFrame({"other": ["A"]}))

        assert errors == ["Tracked entity 'site' is missing declared business key column(s) 'site_code' in the transformed delivery"]

    def test_rejects_duplicate_values_in_one_delivery(self):
        frame = pd.DataFrame({"site_code": ["A", "A"]})

        errors = business_key_errors("site", ["site_code"], frame)

        assert len(errors) == 1
        assert "rows '0' and '1' share one business key value" in errors[0]

    def test_rejects_missing_value_in_one_row(self):
        frame = pd.DataFrame({"site_code": ["A", None]})

        errors = business_key_errors("site", ["site_code"], frame)

        assert len(errors) == 1
        assert "row '1'" in errors[0]
        assert "value is missing" in errors[0]

    def test_composite_keys_compare_the_whole_tuple(self):
        frame = pd.DataFrame({"site_code": ["A", "A"], "layer": ["1", "2"]})

        assert not business_key_errors("site", ["site_code", "layer"], frame)

    def test_repeated_values_across_tables_are_not_compared(self):
        first = pd.DataFrame({"site_code": ["A"]})
        second = pd.DataFrame({"site_code": ["A"]})

        assert not business_key_errors("site", ["site_code"], first)
        assert not business_key_errors("other_site", ["site_code"], second)


class TestIsMissingKeyValue:
    """One rule decides whether a business key value is present."""

    @pytest.mark.parametrize("value", [None, float("nan"), pd.NA, pd.NaT, "", "   ", "\t\n"])
    def test_missing_values(self, value):
        assert is_missing_key_value(value) is True

    @pytest.mark.parametrize("value", [0, 0.0, False, "0", "x", " x ", Decimal("0"), date(2020, 1, 1)])
    def test_present_values(self, value):
        assert is_missing_key_value(value) is False

    def test_dispatch_encoding_uses_the_same_rule(self):
        """A NaN key is reported as missing, not as an unsupported number."""
        with pytest.raises(BusinessKeyError, match="value is missing"):
            encode_business_key(["code"], {"code": float("nan")})

    def test_dispatch_encoding_reports_blank_text_as_blank(self):
        with pytest.raises(BusinessKeyError, match="value is blank"):
            encode_business_key(["code"], {"code": "  "})


class TestFindMissingKeyValues:
    """Counts missing key values per key column, with the first affected row."""

    def test_reports_each_column_with_count_and_first_row(self):
        frame = pd.DataFrame({"a": ["x", None, "z", ""], "b": [1, 2, None, 4]}, index=[10, 11, 12, 13])

        found = find_missing_key_values(frame, ["a", "b"])

        assert [(m.column, m.row_count, m.first_row) for m in found] == [("a", 2, 11), ("b", 1, 12)]

    def test_returns_nothing_when_all_values_are_present(self):
        assert not find_missing_key_values(pd.DataFrame({"a": ["x", "y"]}), ["a"])

    def test_skips_key_columns_that_are_not_in_the_frame(self):
        assert find_missing_key_values(pd.DataFrame({"a": [None]}), ["a", "absent"])[0].column == "a"
        assert not find_missing_key_values(pd.DataFrame({"a": [None]}), ["absent"])

    def test_empty_key_list_and_empty_frame(self):
        assert not find_missing_key_values(pd.DataFrame({"a": [None]}), [])
        assert not find_missing_key_values(pd.DataFrame({"a": []}), ["a"])


class TestIsProviderBound:
    """A project is bound when it names both a data provider code and a provider schema."""

    def test_bound_with_both_values(self):
        assert is_provider_bound({"data_provider_code": "p", "provider_schema": "s"}) is True

    @pytest.mark.parametrize(
        "metadata",
        [None, {}, {"data_provider_code": "p"}, {"provider_schema": "s"}, {"data_provider_code": "p", "provider_schema": "  "}],
    )
    def test_not_bound_when_a_value_is_missing_or_blank(self, metadata):
        assert is_provider_bound(metadata) is False


MISSING_VALUES = [None, float("nan"), pd.NA, pd.NaT, "", "   "]


class TestNullableKeyEncoding:
    """Tests for the `null` part of a column declared in `nullable_keys`."""

    @pytest.mark.parametrize("missing", MISSING_VALUES, ids=repr)
    def test_every_kind_of_missing_value_gives_the_same_id_in_a_declared_column(self, missing):
        business_id = business_id_for_row(["a", "b"], {"a": "A", "b": missing}, nullable_keys=["b"])

        assert business_id == '[1,[["a","string","A"],["b","null",""]]]'

    @pytest.mark.parametrize("missing", MISSING_VALUES, ids=repr)
    def test_missing_value_in_an_undeclared_column_raises(self, missing):
        with pytest.raises(BusinessKeyError) as excinfo:
            business_id_for_row(["a", "b"], {"a": missing, "b": "B"}, nullable_keys=["b"])

        assert excinfo.value.column == "a"

    def test_missing_value_without_a_declaration_still_raises(self):
        with pytest.raises(BusinessKeyError):
            business_id_for_row(["a", "b"], {"a": "A", "b": None})

    def test_row_with_every_key_missing_raises(self):
        with pytest.raises(BusinessKeyError, match="every business key value is missing"):
            business_id_for_row(["a", "b"], {"a": None, "b": ""}, nullable_keys=["a", "b"])

    def test_declared_column_with_a_value_encodes_as_before(self):
        assert business_id_for_row(["a", "b"], {"a": "A", "b": "B"}, nullable_keys=["b"]) == '[1,[["a","string","A"],["b","string","B"]]]'

    @pytest.mark.parametrize(
        ("row", "expected"),
        [
            ({"a": "Site", "b": "x"}, '[1,[["a","string","Site"],["b","string","x"]]]'),
            ({"a": 7, "b": 2.5}, '[1,[["a","number","7"],["b","number","2.5"]]]'),
            ({"a": True, "b": False}, '[1,[["a","boolean","true"],["b","boolean","false"]]]'),
            ({"a": date(2024, 5, 6), "b": "x"}, '[1,[["a","date","2024-05-06"],["b","string","x"]]]'),
            (
                {"a": datetime(2024, 5, 6, 12, 0, tzinfo=timezone(timedelta(hours=2))), "b": "x"},
                '[1,[["a","datetime","2024-05-06T10:00:00+00:00"],["b","string","x"]]]',
            ),
        ],
    )
    def test_ids_of_complete_rows_are_unchanged(self, row, expected):
        assert business_id_for_row(["a", "b"], row) == expected
        assert business_id_for_row(["a", "b"], row, nullable_keys=["b"]) == expected


class TestNormalizeMissingKeyValues:
    """Tests for turning every kind of missing value into `pd.NA`."""

    def test_blanks_become_na_in_listed_columns_only(self):
        frame = pd.DataFrame({"a": ["", "x", None], "b": ["", " ", "y"]})

        result = normalize_missing_key_values(frame, ["a"])

        assert result["a"].isna().tolist() == [True, False, True]
        assert result["b"].tolist() == ["", " ", "y"]

    def test_every_kind_of_missing_value_becomes_na(self):
        frame = pd.DataFrame({"a": pd.Series(["", "  ", None, float("nan"), "x"], dtype=object)})

        result = normalize_missing_key_values(frame, ["a"])

        assert result["a"].isna().tolist() == [True, True, True, True, False]
        assert result.loc[4, "a"] == "x"

    def test_input_frame_is_not_changed(self):
        frame = pd.DataFrame({"a": ["", "x"]})

        normalize_missing_key_values(frame, ["a"])

        assert frame["a"].tolist() == ["", "x"]

    def test_returns_the_same_frame_when_nothing_is_missing(self):
        frame = pd.DataFrame({"a": ["x", "y"]})

        assert normalize_missing_key_values(frame, ["a", "not_a_column"]) is frame

    def test_column_without_a_missing_value_keeps_its_dtype(self):
        frame = pd.DataFrame({"a": ["", "x"], "n": [1, 2]})

        result = normalize_missing_key_values(frame, ["a", "n"])

        assert result["n"].dtype == frame["n"].dtype

    @pytest.mark.parametrize(
        "values",
        [
            pd.Series([1.5, None, 2.0]),
            pd.Series([1, None, 3], dtype="Int64"),
            pd.Series([True, None, False], dtype="boolean"),
            pd.Series([pd.Timestamp("2026-01-01"), pd.NaT, pd.Timestamp("2026-01-03")]),
        ],
        ids=["float", "nullable-int", "nullable-boolean", "datetime"],
    )
    def test_column_that_cannot_hold_text_keeps_its_dtype_and_values(self, values):
        frame = pd.DataFrame({"a": values})

        result = normalize_missing_key_values(frame, ["a"])

        assert result["a"].dtype == values.dtype
        assert result["a"].isna().tolist() == [False, True, False]

    @pytest.mark.parametrize("dtype", ["string", "category"])
    def test_string_and_categorical_columns_keep_their_dtype(self, dtype):
        frame = pd.DataFrame({"a": pd.Series(["", "x", "  "], dtype=dtype)})

        result = normalize_missing_key_values(frame, ["a"])

        assert result["a"].dtype == frame["a"].dtype
        assert result["a"].isna().tolist() == [True, False, True]


class TestBusinessKeyErrorsWithNullableKeys:
    """Tests for `business_key_errors` with declared nullable columns."""

    def test_missing_value_in_a_declared_column_passes(self):
        frame = pd.DataFrame({"a": ["A", "B"], "b": [None, "x"]})

        assert not business_key_errors("site", ["a", "b"], frame, nullable_keys=["b"])

    @pytest.mark.parametrize("second", ["", "   ", None, float("nan")], ids=repr)
    def test_kinds_of_missing_value_in_a_declared_column_are_repeated_rows(self, second):
        frame = pd.DataFrame({"a": ["A", "A"], "b": pd.Series(["", second], dtype=object)})

        errors = business_key_errors("site", ["a", "b"], frame, nullable_keys=["b"])

        assert len(errors) == 1
        assert "share one business key value" in errors[0]

    def test_missing_value_in_an_undeclared_column_fails(self):
        frame = pd.DataFrame({"a": [None], "b": ["x"]})

        errors = business_key_errors("site", ["a", "b"], frame, nullable_keys=["b"])

        assert len(errors) == 1
        assert "Business key column 'a'" in errors[0]

    def test_row_with_every_key_missing_fails(self):
        frame = pd.DataFrame({"a": ["A", None], "b": ["x", None]})

        errors = business_key_errors("site", ["a", "b"], frame, nullable_keys=["b"])

        assert len(errors) == 1
        assert "Business key column 'a'" in errors[0]

    def test_declared_column_that_is_not_a_key_is_reported(self):
        errors = business_key_errors("site", ["a"], pd.DataFrame({"a": ["A"]}), nullable_keys=["other"])

        assert errors == ["Tracked entity 'site' declares nullable business key column(s) not in its keys: other"]

    def test_declaring_every_key_column_is_reported(self):
        errors = business_key_errors("site", ["a", "b"], pd.DataFrame({"a": ["A"], "b": ["B"]}), nullable_keys=["b", "a"])

        assert errors == ["Tracked entity 'site' declares every business key column nullable; at least one key column must have a value"]
