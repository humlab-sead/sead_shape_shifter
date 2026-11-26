"""Checks a curated Excel workbook before a Shape Shifter project is created from it."""

from src.excel_bootstrap.checker import check_workbook
from src.excel_bootstrap.models import CheckedSheet, CheckResult, ColumnReference

__all__ = ["CheckResult", "CheckedSheet", "ColumnReference", "check_workbook"]
