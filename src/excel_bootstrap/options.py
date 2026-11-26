"""Loads the optional YAML file that maps sheet names and supplies public ID names."""

from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from src.excel_bootstrap.models import blocking_error
from src.issues import CoreIssue


class BootstrapOptions(BaseModel):
    """The content of the options file."""

    model_config = ConfigDict(extra="forbid", strict=True)

    sheets: dict[str, str] = Field(default_factory=dict)  # sheet name: SEAD table name
    public_ids: dict[str, str] = Field(default_factory=dict)  # sheet name: public ID name


def load_options(options_path: Path | None) -> BootstrapOptions | CoreIssue:
    """Reads the options file. No file and an empty file both mean no mappings.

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

    return blocking_error("OPTIONS_INVALID", f"Cannot use the options file '{options_path}': {details}")
