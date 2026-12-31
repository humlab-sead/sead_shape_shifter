"""Cache files for the candidates returned by reconciliation candidate search."""

import os
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import pyarrow as pa
from loguru import logger
from pyarrow import feather

from src.reconciliation import model as core

_SCHEMA = pa.schema(
    [
        pa.field("local_key_value", pa.string(), nullable=False),
        pa.field("id", pa.string()),
        pa.field("name", pa.string()),
        pa.field("score", pa.float64()),
        pa.field("match", pa.bool_()),
        pa.field("description", pa.string()),
        pa.field("distance_km", pa.float64()),
        pa.field("matched_term", pa.string()),
        pa.field("source_language", pa.string()),
        pa.field("target_language", pa.string()),
        pa.field("terms", pa.list_(pa.string())),
        pa.field("error", pa.string()),
    ]
)

_LEGACY_COLUMNS = ["local_key_value", "id", "name", "score", "match", "description", "distance_km"]

# "-" is encoded too, so the "--" that separates the two names cannot occur inside an encoded name.
_UNSAFE_CHARACTER = re.compile(r"[^A-Za-z0-9_.]")


def _encode_name(name: str) -> str:
    """Replaces every character that is not a letter, digit, "_" or "." with "%XX" for each of its UTF-8 bytes."""
    if not name:
        raise ValueError("A candidate cache file requires an entity name and a target field")
    return _UNSAFE_CHARACTER.sub(lambda found: "".join(f"%{byte:02X}" for byte in found.group().encode("utf-8")), name)


@dataclass
class CachedSearchResult:
    """Candidates and search details for one business key."""

    candidates: list[core.ResolutionCandidate] = field(default_factory=list)
    translation: core.ResolutionTranslation | None = None
    error: str | None = None


class CandidateCache:
    """
    Stores candidates and search details in one Feather file per entity and target field.

    The files can be deleted at any time; running candidate search again rebuilds them.
    The class does not lock. Callers hold the project lock while they call `replace` or `delete`.
    """

    def __init__(self, folder: Path) -> None:
        """Uses `folder` for the cache files. The folder is created at the first write."""
        self.folder: Path = Path(folder)

    def path(self, entity_name: str, target_field: str) -> Path:
        """
        Returns the cache file path for an entity and target field.

        Raises:
            ValueError: If a name is empty or the path would lie outside the cache folder.
        """
        path = self.folder / f"{_encode_name(entity_name)}--{_encode_name(target_field)}.feather"
        if path.resolve().parent != self.folder.resolve():
            raise ValueError(f"Candidate cache file for {entity_name}.{target_field} is outside the cache folder")
        return path

    def read(self, entity_name: str, target_field: str) -> dict[str, list[core.ResolutionCandidate]]:
        """
        Reads the cached candidates, grouped by `local_key_value` and kept in file row order.

        Returns an empty dict when the file is missing, and also when it cannot be read or lacks a column,
        which is logged as a warning.
        """
        return {key: result.candidates for key, result in self.read_results(entity_name, target_field).items() if result.candidates}

    def read_results(self, entity_name: str, target_field: str) -> dict[str, CachedSearchResult]:
        """Read candidates and search details, including searches without candidates."""
        path = self.path(entity_name, target_field)
        results: dict[str, CachedSearchResult] = {}
        try:
            table = feather.read_table(path)
            table.select(_LEGACY_COLUMNS)
            rows = table.to_pylist()
            for row in rows:
                result = results.setdefault(row["local_key_value"], CachedSearchResult())
                if row["id"] is None and row["name"] is None:
                    source_language = row.get("source_language")
                    target_language = row.get("target_language")
                    terms = row.get("terms")
                    if any(value is not None for value in (source_language, target_language, terms)):
                        if source_language is None or target_language is None or terms is None:
                            raise ValueError("Incomplete translation metadata")
                        result.translation = core.ResolutionTranslation(source_language, target_language, terms)
                    result.error = row.get("error")
                elif row["id"] is not None and row["name"] is not None:
                    result.candidates.append(
                        core.ResolutionCandidate(
                            **{
                                name: row.get(name)
                                for name in ("id", "name", "score", "match", "description", "distance_km", "matched_term")
                            }
                        )
                    )
                else:
                    raise ValueError("Incomplete candidate row")
        except FileNotFoundError:
            return {}
        except (OSError, pa.ArrowException, KeyError, ValueError) as exc:
            logger.warning(f"Ignoring unreadable reconciliation candidate cache {path}: {exc}")
            return {}
        return results

    def replace(self, entity_name: str, target_field: str, searched: dict[str, list[core.ResolutionCandidate]]) -> None:
        """
        Replaces the cached candidates of the keys in `searched` and keeps the candidates of all other keys.

        A key with an empty list loses its cached candidates. The file is written through a temporary file and a
        rename, so a failed write leaves the previous file unchanged.

        Raises:
            OSError: If the file cannot be written.
        """
        self.replace_results(entity_name, target_field, {key: CachedSearchResult(candidates=found) for key, found in searched.items()})

    def replace_results(self, entity_name: str, target_field: str, searched: dict[str, CachedSearchResult]) -> None:
        """Atomically replace searched keys while retaining all other cached results."""
        path = self.path(entity_name, target_field)
        kept = {key: found for key, found in self.read_results(entity_name, target_field).items() if key not in searched}
        rows = []
        for key, result in {**kept, **searched}.items():
            metadata = {"local_key_value": key, "error": result.error}
            if result.translation is not None:
                metadata.update(vars(result.translation))
            rows.append(metadata)
            rows.extend({"local_key_value": key, **vars(candidate)} for candidate in result.candidates)
        table = pa.Table.from_pylist(rows, schema=_SCHEMA)

        self.folder.mkdir(parents=True, exist_ok=True)
        temporary_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(dir=self.folder, prefix=".", suffix=".tmp", delete=False) as output:
                temporary_path = Path(output.name)
                feather.write_feather(table, output)
            os.replace(temporary_path, path)
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)

    def delete(self, entity_name: str, target_field: str) -> bool:
        """Removes the cache file of an entity and target field. Returns whether the file existed."""
        try:
            self.path(entity_name, target_field).unlink()
        except FileNotFoundError:
            return False
        return True
