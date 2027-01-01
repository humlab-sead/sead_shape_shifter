"""Tests for CSV file loader."""

import tempfile
from pathlib import Path

import pytest

from src.loaders.file_loaders import CsvLoader
from src.model import DataSourceConfig


class TestCsvLoader:
    """Tests for CSV loader."""

    @pytest.mark.asyncio
    async def test_load_file_ignores_location_metadata(self, tmp_path):
        path = tmp_path / "samples.csv"
        path.write_text("id,name\n1,Alice\n", encoding="utf-8")

        loader = CsvLoader()
        result = await loader.load_file({"filename": str(path), "location": "local"})

        assert result.to_dict(orient="records") == [{"id": 1, "name": "Alice"}]

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("options", "expected_columns"),
        [({}, ["sample_name"]), ({"sanitize_header": True}, ["sample_name"]), ({"sanitize_header": False}, ["Sample Name"])],
    )
    async def test_sanitize_header_controls_column_names(self, tmp_path, options, expected_columns):
        """Column names are cleaned unless sanitize_header is false."""
        path = tmp_path / "samples.csv"
        path.write_text("Sample Name\nA1\n", encoding="utf-8")

        result = await CsvLoader().load_file({"filename": str(path), **options})

        assert list(result.columns) == expected_columns

    @pytest.mark.asyncio
    async def test_connection_ignores_shape_shifter_options(self, tmp_path):
        """Options that only Shape Shifter uses are not passed on to pandas."""
        path = tmp_path / "samples.csv"
        path.write_text("id;name\n1;Alice\n", encoding="utf-8")
        options = {"filename": str(path), "location": "local", "sanitize_header": False, "sep": ";"}

        result = await CsvLoader(data_source=DataSourceConfig(name="samples", cfg={"driver": "csv", "options": options})).test_connection()

        assert result.success, result.message
        assert result.metadata["columns"] == ["id", "name"]

    @pytest.mark.asyncio
    async def test_connection_success(self):
        """Should successfully test connection to existing CSV file."""
        # Create a temporary CSV file
        with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False) as f:
            f.write("id,name,value\n")
            f.write("1,Alice,100\n")
            f.write("2,Bob,200\n")
            temp_path = f.name

        try:
            config = DataSourceConfig(
                name="test_csv",
                cfg={
                    "driver": "csv",
                    "options": {
                        "filename": temp_path,
                    },
                },
            )

            loader = CsvLoader(data_source=config)
            result = await loader.test_connection()

            assert result.success
            assert "accessible" in result.message.lower()
            assert result.connection_time_ms >= 0
            assert result.metadata["column_count"] == 3
            assert result.metadata["columns"] == ["id", "name", "value"]
            assert "file_size_bytes" in result.metadata

        finally:
            # Clean up
            Path(temp_path).unlink()

    @pytest.mark.asyncio
    async def test_connection_file_not_found(self):
        """Should fail when CSV file doesn't exist."""
        config = DataSourceConfig(
            name="test_csv",
            cfg={
                "driver": "csv",
                "options": {
                    "filename": "/nonexistent/path/file.csv",
                },
            },
        )

        loader = CsvLoader(data_source=config)
        result = await loader.test_connection()

        assert not result.success
        assert "not found" in result.message.lower() or "failed" in result.message.lower()
        assert result.connection_time_ms >= 0

    @pytest.mark.asyncio
    async def test_connection_missing_filename(self):
        """Should fail when filename is not provided."""
        config = DataSourceConfig(
            name="test_csv",
            cfg={
                "driver": "csv",
                "options": {},
            },
        )

        loader = CsvLoader(data_source=config)
        result = await loader.test_connection()

        assert not result.success
        assert "filename" in result.message.lower()
        assert result.connection_time_ms >= 0

    @pytest.mark.asyncio
    async def test_connection_with_custom_separator(self):
        """Should test connection with custom CSV separator."""
        # Create a temporary CSV file with semicolon separator
        with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False) as f:
            f.write("id;name;value\n")
            f.write("1;Alice;100\n")
            f.write("2;Bob;200\n")
            temp_path = f.name

        try:
            config = DataSourceConfig(
                name="test_csv",
                cfg={
                    "driver": "csv",
                    "options": {
                        "filename": temp_path,
                        "sep": ";",
                    },
                },
            )

            loader = CsvLoader(data_source=config)
            result = await loader.test_connection()

            assert result.success
            assert result.metadata["column_count"] == 3

        finally:
            Path(temp_path).unlink()

    @pytest.mark.asyncio
    async def test_connection_invalid_csv_format(self):
        """Should handle invalid CSV format gracefully."""
        # Create a file with invalid CSV content
        with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False) as f:
            f.write("This is not a valid CSV\n")
            f.write("Just some random text\n")
            temp_path = f.name

        try:
            config = DataSourceConfig(
                name="test_csv",
                cfg={
                    "driver": "csv",
                    "options": {
                        "filename": temp_path,
                    },
                },
            )

            loader = CsvLoader(data_source=config)
            result = await loader.test_connection()

            # Should still succeed - pandas can read this as a 1-column CSV
            assert result.success

        finally:
            Path(temp_path).unlink()

    @pytest.mark.asyncio
    async def test_connection_empty_file(self):
        """Should handle empty CSV file."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False) as f:
            # Write nothing
            temp_path = f.name

        try:
            config = DataSourceConfig(
                name="test_csv",
                cfg={
                    "driver": "csv",
                    "options": {
                        "filename": temp_path,
                    },
                },
            )

            loader = CsvLoader(data_source=config)
            result = await loader.test_connection()

            # pandas will throw an error for empty file
            assert not result.success

        finally:
            Path(temp_path).unlink()
