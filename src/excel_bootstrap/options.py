"""Loads the optional YAML file that maps sheets and ignores columns."""

from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from src.excel_bootstrap.models import workbook_issue
from src.issues import CoreIssue


class IgnoreOptions(BaseModel):
    """Column names to ignore for specific sheets or every sheet."""

    model_config = ConfigDict(extra="forbid", strict=True)

    columns: dict[str, list[str]] = Field(default_factory=dict)  # sheet name or "wildcard": exact column names


class BootstrapOptions(BaseModel):
    """The content of the options file."""

    model_config = ConfigDict(extra="forbid", strict=True)

    sheets: dict[str, str] = Field(default_factory=dict)  # sheet name: target model table or entity name
    ignore: IgnoreOptions = Field(default_factory=IgnoreOptions)


def load_options(options_path: Path | None) -> BootstrapOptions | CoreIssue:
    """Reads the options file. No file and an empty file both mean no mappings or ignored columns.

    Returns an `OPTIONS_INVALID` issue if the file cannot be read, is not valid YAML, or has an unknown key
    or a wrong type. Values are used as written: directives and environment variables are not resolved.
    """
    if options_path is None:
        return BootstrapOptions()

    try:
        content = yaml.safe_load(options_path.read_text(encoding="utf-8"))
        return BootstrapOptions.model_validate({} if content is None else content)
    except ValidationError as ex:
        details: str = "; ".join(f"{'.'.join(str(part) for part in error['loc']) or 'file'}: {error['msg']}" for error in ex.errors())
    except (OSError, ValueError, yaml.YAMLError) as ex:
        details = str(ex)

    return workbook_issue("OPTIONS_INVALID", f"Cannot use the options file '{options_path}': {details}")
