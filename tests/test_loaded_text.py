from datetime import date
from unittest.mock import call, patch

import pandas as pd

from src.loaded_text import trim_loaded_text


def test_trim_loaded_text_normalizes_only_changed_string_values() -> None:
    timestamp = pd.Timestamp("2024-01-02T03:04:05")
    calendar_date = date(2024, 1, 2)
    source = pd.DataFrame(
        {
            "author ": pd.Series(
                [" L.", "L. ", " \t\n", "", None, "\u00a0text\u00a0", " inner  space ", 17, timestamp, calendar_date],
                dtype=object,
            ),
            "unchanged": [0] * 10,
        }
    )
    original = source.copy(deep=True)

    with patch("src.loaded_text.logger.info") as log_info:
        result = trim_loaded_text(source, entity_name="authors")

    assert result is not source
    pd.testing.assert_frame_equal(source, original)
    assert result.columns.tolist() == ["author ", "unchanged"]
    assert result["author "].iloc[0] == "L."
    assert result["author "].iloc[1] == "L."
    assert pd.isna(result["author "].iloc[2])
    assert result["author "].iloc[3] == ""
    assert result["author "].iloc[4] is None
    assert result["author "].iloc[5] == "text"
    assert result["author "].iloc[6] == "inner  space"
    assert result["author "].iloc[7] == 17
    assert result["author "].iloc[8] == timestamp
    assert result["author "].iloc[9] == calendar_date
    assert log_info.call_args_list == [call("authors[trim_strings]: author : trimmed 5 value(s)")]
