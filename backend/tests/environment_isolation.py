"""Helper that undoes changes to the process environment made by `Settings`.

Creating a `Settings` object writes the directory variables below to `os.environ`
(`Settings.export_resolver_directory_vars` in `backend/app/core/config.py`). Without this
helper the values of one test stay set for every later test in the same process.
"""

import os
from collections.abc import Iterable, Iterator
from contextlib import contextmanager

RESOLVER_DIRECTORY_VARIABLES: tuple[str, ...] = (
    "APPLICATION_ROOT",
    "GLOBAL_DATA_DIR",
    "GLOBAL_DATA_SOURCE_DIR",
    "GLOBAL_TARGET_MODEL_DIR",
)
"""The variables that `Settings` exports for the directive resolver."""


@contextmanager
def restore_environment_after(names: Iterable[str]) -> Iterator[None]:
    """Restores the named environment variables when the block ends, also after an error.

    A variable that was set before is set back to its old value. A variable that was not set
    before is removed. Other variables are not touched.
    """
    saved: dict[str, str | None] = {name: os.environ.get(name) for name in names}
    try:
        yield
    finally:
        for name, value in saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
