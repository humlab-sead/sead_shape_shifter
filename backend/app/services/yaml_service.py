"""YAML Service for loading and saving configuration files with format preservation.

Features:
- Preserves comments and formatting when loading/saving YAML files
- Applies flow style to short lists for compact formatting (e.g., [item1, item2])
- Special handling for 'values' key: formats as list of rows (each row flow-style)
- Orders entity configuration keys for better readability
- Atomic writes with backup support
- Converts ruamel.yaml types to POPO at I/O boundary

Entity Key Ordering:
    Entity configurations are saved with consistent key ordering:
    1. Core identity: type, source, system_id, public_id
    2. Business keys: keys
    3. Schema: columns
    4. Data: values
    5. Relationships: foreign_keys, depends_on
    6. Operations: drop_duplicates, drop_empty_rows, check_functional_dependency
    7. Transformations: filters, unnest, append, extra_columns
    8. Custom keys (alphabetically sorted at end)
"""

import json
import shutil
from collections.abc import Hashable, Mapping, Sequence
from datetime import datetime
from io import StringIO
from pathlib import Path
from typing import Any

from loguru import logger
from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.scalarstring import LiteralScalarString, SingleQuotedScalarString

from src.path_resolution import resolve_contained_path

YamlPath = tuple[str | int, ...]
CommentRegistry = dict[YamlPath, str]

# Discovery reads many YAML files to use only a few top-level fields. A C-based
# parser is roughly an order of magnitude faster than the pure-Python ruamel
# parser, but it does not preserve comments or formatting, so it is used only for
# discovery and only when the file parses. Any file it cannot handle falls back to
# the full loader.
try:
    import yaml as _pyyaml
    from yaml import CSafeLoader as _YamlCSafeLoader
    from yaml.constructor import ConstructorError as _YamlConstructorError
except ImportError:  # pragma: no cover - the C build of pyyaml is optional
    _pyyaml = None  # type: ignore[assignment]
    _YamlCSafeLoader = None  # type: ignore[assignment]
    _YamlConstructorError = None  # type: ignore[assignment]

_YAML_MERGE_TAG = "tag:yaml.org,2002:merge"


def _build_listing_yaml_loader() -> type | None:
    """Return a C-based YAML loader, or None when the C parser is unavailable.

    The loader rejects duplicate mapping keys so discovery matches
    ``YamlService.load``, which uses a loader that rejects duplicates.
    """
    if _YamlCSafeLoader is None:
        return None

    # The imports succeed or fail together, so the constructor error is available
    # whenever the C loader is. Bind it locally so the nested class sees a
    # non-None type instead of the optional module-level name.
    constructor_error = _YamlConstructorError
    assert constructor_error is not None  # nosec B101

    class _ListingYamlLoader(_YamlCSafeLoader):  # type: ignore[misc, valid-type]
        """C-based YAML loader that rejects duplicate mapping keys."""

        def construct_mapping(self, node: Any, deep: bool = False) -> dict:
            seen: set = set()
            for key_node, _value_node in node.value:
                if key_node.tag == _YAML_MERGE_TAG:
                    continue
                key: Any = self.construct_object(key_node, deep=deep)
                if isinstance(key, Hashable):
                    if key in seen:
                        raise constructor_error(
                            "while constructing a mapping",
                            node.start_mark,
                            f"found duplicate key {key!r}",
                            key_node.start_mark,
                        )
                    seen.add(key)
            return super().construct_mapping(node, deep=deep)

    return _ListingYamlLoader


_LISTING_YAML_LOADER = _build_listing_yaml_loader()


class YamlServiceError(Exception):
    """Base exception for YAML service errors."""


class YamlLoadError(YamlServiceError):
    """Raised when YAML file cannot be loaded."""


class YamlSaveError(YamlServiceError):
    """Raised when YAML file cannot be saved."""


class YamlService:
    """Service for loading and saving YAML files with format preservation."""

    def __init__(self) -> None:
        """Initialize YAML service with ruamel.yaml."""
        self.yaml = YAML()
        self.yaml.preserve_quotes = True
        self.yaml.default_flow_style = False  # Use block style by default
        self.yaml.width = 4096  # Prevent line wrapping
        self.yaml.indent(mapping=2, sequence=2, offset=0)

    def load(self, filename: str | Path) -> dict[str, Any]:
        """
        Load YAML file preserving format and comments.

        Converts ruamel.yaml wrapper types to POPO (Plain Old Python Objects) at the I/O boundary
        to prevent pollution of service layer code with framework-specific type wrappers.

        Args:
            filename: Path to YAML file

        Returns:
            Parsed YAML data as dictionary with POPO types (no ruamel wrappers)

        Raises:
            YamlLoadError: If file cannot be loaded or parsed
        """

        path = Path(filename)

        if not path.exists():
            raise YamlLoadError(f"File not found: {path}")

        if not path.is_file():
            raise YamlLoadError(f"Not a file: {path}")

        try:
            logger.debug(f"Loading YAML file: {path}")
            with path.open("r", encoding="utf-8") as f:
                data = self.yaml.load(f)

            if data is None:
                logger.warning(f"Empty YAML file: {path}")
                return {}

            if not isinstance(data, dict):
                raise YamlLoadError(f"YAML root must be a dictionary, got {type(data).__name__}")

            # Convert ruamel.yaml wrapper types to POPO at I/O boundary
            # This prevents ruamel type pollution in service layer code
            data = json.loads(json.dumps(data))

            logger.info(f"Successfully loaded YAML file: {path} ({len(str(data))} bytes)")
            return data

        except Exception as e:
            logger.error(f"Failed to load YAML file {path}: {e}")
            raise YamlLoadError(f"Failed to parse YAML file {path}: {e}") from e

    def load_for_listing(self, filename: str | Path) -> dict[str, Any]:
        """Load a YAML file as plain objects for read-only discovery.

        Uses a C-based parser when available, which is roughly an order of
        magnitude faster than ``load()``, and falls back to ``load()`` when that
        parser cannot handle a file. It skips the JSON round-trip and the size log
        that ``load()`` performs, so it is only suitable for callers that read a
        few fields and never write the parsed data back. The result contains plain
        Python objects.

        Note:
            Because the JSON round-trip is skipped, values keep their native YAML
            types here: dates and timestamps come back as ``datetime.date`` or
            ``datetime.datetime`` objects and non-string mapping keys stay as they
            are, whereas ``load()`` returns them as strings. Callers that compare
            or serialize these fields must handle both shapes.

        Args:
            filename: Path to YAML file

        Returns:
            Parsed YAML data as a dictionary with plain Python objects

        Raises:
            YamlLoadError: If the file is missing, is not a file, has a
                non-mapping root, or cannot be parsed by either loader
        """

        if _LISTING_YAML_LOADER is None:
            return self.load(filename)

        # The loader is only built when the pyyaml import succeeded.
        assert _pyyaml is not None  # nosec B101

        path = Path(filename)

        if not path.exists():
            raise YamlLoadError(f"File not found: {path}")

        if not path.is_file():
            raise YamlLoadError(f"Not a file: {path}")

        try:
            logger.debug(f"Fast-loading YAML file for listing: {path}")
            with path.open("r", encoding="utf-8") as f:
                data = _pyyaml.load(f, Loader=_LISTING_YAML_LOADER)
        except Exception as e:  # pylint: disable=broad-except
            # A file the C parser cannot handle is retried with the full loader,
            # which is the authoritative parse for the rest of the service. The
            # fallback is correct but slow, so it is logged at info level: seeing
            # it for every file means the fast path is broken, not just the file.
            logger.info(f"Falling back to full YAML load for {path}: {e}")
            return self.load(filename)

        if data is None:
            logger.warning(f"Empty YAML file: {path}")
            return {}

        if not isinstance(data, dict):
            raise YamlLoadError(f"YAML root must be a dictionary, got {type(data).__name__}")

        return data

    def save(
        self,
        data: dict[str, Any],
        filename: str | Path,
        create_backup: bool = True,
        flow_style_max_items: int = 5,
    ) -> Path:
        """
        Save data to YAML file with atomic write and optional backup.

        Uses atomic write pattern: write to temp file, then rename.
        This ensures the original file is never corrupted.

        Short lists (≤ flow_style_max_items) will be saved in compact flow style:
        keys: [item1, item2] instead of multi-line block style.

        Entity keys are ordered for better readability (type, source, system_id, etc.).

        Args:
            data: Data to save
            file_path: Target file path
            create_backup: Whether to create backup before saving
            flow_style_max_items: Maximum list length for flow style (default 5, 0 to disable)

        Returns:
            Path to saved file

        Raises:
            YamlSaveError: If file cannot be saved
        """
        path = Path(filename)
        temp_path: Path = path.with_suffix(path.suffix + ".tmp")

        try:
            if create_backup and path.exists():
                backup_path = self.create_backup(path)
                logger.info(f"Created backup: {backup_path}")

            path.parent.mkdir(parents=True, exist_ok=True)

            logger.debug(f"Writing to temporary file: {temp_path}")

            with temp_path.open("w", encoding="utf-8") as f:
                f.write(self.dumps(data, flow_style_max_items=flow_style_max_items))

            temp_path.replace(path)
            logger.info(f"Successfully saved YAML file: {path}")

            return path

        except Exception as e:
            logger.error(f"Failed to save YAML file {path}: {e}")
            if temp_path.exists():
                temp_path.unlink()
            raise YamlSaveError(f"Failed to save YAML file {path}: {e}") from e

    def dumps(self, data: dict[str, Any], flow_style_max_items: int = 5) -> str:
        """
        Render data as YAML text without writing a file.

        Applies the same entity key ordering and flow-style formatting as ``save()``,
        so the returned text matches what ``save()`` would write for the same data.

        Args:
            data: Data to render
            flow_style_max_items: Maximum list length for flow style (default 5, 0 to disable)

        Returns:
            YAML document text
        """
        ordered: dict[str, Any] = self._order_entity_keys(data)

        if flow_style_max_items > 0:
            self._apply_flow_style(ordered, flow_style_max_items)

        stream = StringIO()
        self.yaml.dump(ordered, stream)
        return stream.getvalue()

    # ------------------------------------------------------------------
    # Comment-preserving boundary API
    # ------------------------------------------------------------------

    def load_commented(self, filename: str | Path) -> CommentedMap:
        """
        Load YAML file and return the raw ruamel.yaml CommentedMap.

        Unlike ``load()``, this method does NOT convert to plain Python objects.
        Comment metadata and node identity are preserved for use with
        ``save_commented()`` and ``merge_boundary()``.

        Args:
            filename: Path to YAML file

        Returns:
            CommentedMap with ruamel comment metadata intact

        Raises:
            YamlLoadError: If file cannot be loaded or parsed
        """
        path = Path(filename)

        if not path.exists():
            raise YamlLoadError(f"File not found: {path}")
        if not path.is_file():
            raise YamlLoadError(f"Not a file: {path}")

        try:
            logger.debug(f"Loading YAML (commented) file: {path}")
            with path.open("r", encoding="utf-8") as f:
                data = self.yaml.load(f)

            if data is None:
                logger.warning(f"Empty YAML file (commented load): {path}")
                return CommentedMap()

            if not isinstance(data, dict):
                raise YamlLoadError(f"YAML root must be a dictionary, got {type(data).__name__}")

            return data  # type: ignore[return-value]

        except YamlLoadError:
            raise
        except Exception as e:
            logger.error(f"Failed to load YAML file (commented) {path}: {e}")
            raise YamlLoadError(f"Failed to parse YAML file {path}: {e}") from e

    def save_commented(
        self,
        data: CommentedMap,
        filename: str | Path,
        create_backup: bool = True,
        flow_style_max_items: int = 5,
    ) -> Path:
        """
        Save a CommentedMap to file with atomic write, preserving comment metadata.

        Applies flow-style and entity-key ordering before writing, same as
        ``save()``, but the source data keeps its ruamel comment annotations.

        Args:
            data: CommentedMap to save (ruamel types preserved)
            filename: Target file path
            create_backup: Whether to create backup before saving
            flow_style_max_items: Maximum list length for flow style

        Returns:
            Path to saved file

        Raises:
            YamlSaveError: If file cannot be saved
        """
        path = Path(filename)
        temp_path: Path = path.with_suffix(path.suffix + ".tmp")

        try:
            if create_backup and path.exists():
                backup_path = self.create_backup(path)
                logger.info(f"Created backup: {backup_path}")

            path.parent.mkdir(parents=True, exist_ok=True)

            if flow_style_max_items > 0:
                self._apply_flow_style(data, flow_style_max_items)

            logger.debug(f"Writing commented YAML to temporary file: {temp_path}")

            with temp_path.open("w", encoding="utf-8") as f:
                self.yaml.dump(data, f)

            temp_path.replace(path)
            logger.info(f"Successfully saved commented YAML file: {path}")
            return path

        except Exception as e:
            logger.error(f"Failed to save commented YAML file {path}: {e}")
            if temp_path.exists():
                temp_path.unlink()
            raise YamlSaveError(f"Failed to save commented YAML file {path}: {e}") from e

    def merge_boundary(
        self,
        filename: str | Path,
        boundary: str | tuple[str, str],
        new_value: Any,
        create_backup: bool = True,
        flow_style_max_items: int = 5,
    ) -> Path:
        """
        Load the current YAML document, replace exactly one boundary, write back atomically.

        This is the core primitive for boundary-based persistence: only the
        named boundary is modified; all other keys (and their comments /
        formatting) are preserved.

        ``boundary`` may be:
            - ``"metadata"``                 → replaces ``doc["metadata"]``
            - ``"options"``                  → replaces ``doc["options"]``
            - ``("entities", entity_name)``  → replaces ``doc["entities"][entity_name]``
                                               (pass ``new_value=None`` to delete the entity)

        Args:
            filename: YAML file to update
            boundary: Top-level key string, or (parent_key, child_key) for nested maps.
            new_value: Replacement value (plain Python dict or None to delete).
            create_backup: Whether to create backup before saving.
            flow_style_max_items: Maximum list length for flow style.

        Returns:
            Path to saved file

        Raises:
            YamlLoadError: If file cannot be loaded
            YamlSaveError: If file cannot be saved
        """
        doc: CommentedMap = self.load_commented(filename)

        if isinstance(boundary, str):
            if new_value is None:
                doc.pop(boundary, None)
            else:
                doc[boundary] = new_value
        else:
            section_key, child_key = boundary
            if section_key not in doc or not isinstance(doc[section_key], dict):
                doc[section_key] = CommentedMap()
            if new_value is None:
                doc[section_key].pop(child_key, None)
            else:
                doc[section_key][child_key] = new_value

        logger.debug(f"merge_boundary: boundary={boundary!r} file={filename}")
        return self.save_commented(doc, filename, create_backup=create_backup, flow_style_max_items=flow_style_max_items)

    ##################################################################################################
    # Comment preserving save of entire document
    ###################################################################################################

    def save_project_commented(
        self,
        path: str | Path,
        plain_dict: dict[str, Any],
        comments: CommentRegistry | None = None,
        *,
        create_backup: bool = True,
        flow_style_max_items: int = 5,
    ) -> Path:
        """
        Save a plain project dict to YAML while preserving existing comments.

        Loads the existing file as a ruamel CommentedMap, deep-merges the incoming
        plain dict into it (preserving comment metadata on keys that still exist),
        optionally injects app-owned full-line comments, then delegates to
        ``save_commented()`` for backup, flow-style, key-ordering, and atomic write.

        Args:
            path:               Target YAML file path.
            plain_dict:         Plain dict produced by the core/mapper layer.
            comments:           Optional app-owned comments keyed by YAML path tuple.
                                Example: ``{("entities",): "Entities section."}``
            create_backup:      Whether to create a timestamped backup before writing.
            flow_style_max_items: Maximum list length for compact flow style.

        Returns:
            Path to the saved file.
        """
        existing: CommentedMap = self._load_existing_commented(Path(path))
        merged: Any = self._merge_plain_into_commented(existing, plain_dict)

        if comments:
            self.apply_comments(merged, comments)

        return self.save_commented(merged, path, create_backup=create_backup, flow_style_max_items=flow_style_max_items)

    def apply_comments(
        self,
        node: Any,
        comments: CommentRegistry,
        *,
        path: YamlPath = (),
    ) -> None:
        """
        Apply app-owned full-line comments before mapping keys.

        Comments are keyed by YAML path tuple, e.g.::

            {
                ("metadata",): "Project metadata.",
                ("entities", "site"): "Site entity.",
            }

        Each comment is written as a full-line comment immediately before the key.
        """
        if isinstance(node, CommentedMap):
            for key, value in node.items():
                key_path = path + (key,)
                comment = comments.get(key_path)
                if comment:
                    node.yaml_set_comment_before_after_key(key, before=self._normalize_comment(comment))
                self.apply_comments(value, comments, path=key_path)
        elif isinstance(node, CommentedSeq):
            for index, item in enumerate(node):
                self.apply_comments(item, comments, path=path + (index,))

    ###################################################################################################
    # Deep-merge helpers (plain dict → CommentedMap)
    ###################################################################################################

    def _load_existing_commented(self, path: Path) -> CommentedMap:
        """Return the existing ruamel tree, or an empty CommentedMap for new files."""
        if not path.exists() or path.stat().st_size == 0:
            return CommentedMap()
        return self.load_commented(path)

    def _merge_plain_into_commented(self, old: Any, new: Any) -> Any:
        """
        Recursively merge plain ``new`` into ruamel ``old``, preserving comment metadata.

        - Mapping keys that still exist in ``new`` keep their comments.
        - Removed keys and their comments are dropped.
        - Sequences are replaced wholesale (item-level comments are not preserved).
        - Scalars and type-changed nodes are converted to ruamel containers so that
          ``apply_comments()`` can attach comments afterwards.
        """
        if isinstance(old, CommentedMap) and isinstance(new, Mapping):
            return self._merge_commented_mapping(old, new)
        if isinstance(old, CommentedSeq) and self._is_plain_sequence(new):
            return self._replace_commented_sequence(old, new)
        return self._to_commented_tree(new)

    def _merge_commented_mapping(self, old: CommentedMap, new: Mapping[str, Any]) -> CommentedMap:
        """Merge plain mapping ``new`` into CommentedMap ``old`` in-place."""
        for key in list(old.keys()):
            if key not in new:
                del old[key]
        for key, new_value in new.items():
            if key in old:
                old[key] = self._merge_plain_into_commented(old[key], new_value)
            else:
                old[key] = self._to_commented_tree(new_value)
        return old

    def _replace_commented_sequence(self, old: CommentedSeq, new: Sequence[Any]) -> CommentedSeq:
        """Replace list contents wholesale (item comments are not preserved)."""
        old.clear()
        old.extend(self._to_commented_tree(item) for item in new)
        return old

    def _to_commented_tree(self, value: Any) -> Any:
        """Convert a plain dict/list into ruamel CommentedMap/CommentedSeq; scalars pass through."""
        if isinstance(value, Mapping):
            result = CommentedMap()
            for k, v in value.items():
                result[k] = self._to_commented_tree(v)
            return result
        if self._is_plain_sequence(value):
            result = CommentedSeq()
            result.extend(self._to_commented_tree(item) for item in value)
            return result
        return value

    @staticmethod
    def _is_plain_sequence(value: Any) -> bool:
        """True for list/tuple-like values, but not str/bytes."""
        return isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray))

    @staticmethod
    def _normalize_comment(comment: str) -> str:
        """Strip leading '#' from comment text; ruamel adds it on serialization."""
        lines = []
        for line in comment.splitlines():
            stripped = line.strip()
            if stripped.startswith("#"):
                stripped = stripped[1:].lstrip()
            lines.append(stripped)
        return "\n".join(lines)

    ##################################################################################################
    # End comment preserving save of entire document
    ###################################################################################################

    def _order_entity_keys(self, data: dict[str, Any]) -> dict[str, Any]:
        """
        Order entity configuration keys for better readability.

        Canonical order for entity keys:
        1. Core identity: type, source, system_id, public_id
        2. Business keys: keys
        3. Schema: columns
        4. Data: values
        5. Materialization: materialized
        6. Relationships: foreign_keys, depends_on
        7. Operations: drop_duplicates, drop_empty_rows, check_functional_dependency
        8. Transformations: filters, unnest, append, extra_columns
        9. All other keys (preserved in alphabetical order)

        **Defensive Programming:**
        Keys not in ENTITY_KEY_ORDER are ALWAYS preserved and appended at the end
        in alphabetical order. This prevents data loss when new entity configuration
        keys are added in the future.

        Args:
            data: Configuration dictionary (may contain 'entities')

        Returns:
            New dictionary with ordered keys (ALL keys preserved)
        """
        # Canonical order for entity configuration keys
        ENTITY_KEY_ORDER: list[str] = [  # pylint: disable=invalid-name
            # Core identity
            "type",
            "source",
            "data_source",
            "system_id",
            "public_id",
            # Business keys
            "keys",
            "nullable_keys",
            # Schema
            "columns",
            "column_types",
            # Data
            "values",
            "query",
            # Materialization metadata
            "materialized",
            # Relationships
            "foreign_keys",
            "depends_on",
            # Operations
            "drop_duplicates",
            "drop_empty_rows",
            "check_functional_dependency",
            # Transformations
            "filters",
            "unnest",
            "append",
            "extra_columns",
        ]

        def order_dict_keys(d: dict[str, Any], key_order: list[str] | None = None) -> dict[str, Any]:
            """
            Reorder dictionary keys according to specified order.

            **Defensive Programming:**
            ALL keys from the input dictionary are ALWAYS preserved, even if not in key_order.
            Unknown keys are appended at the end in alphabetical order.
            This prevents data loss when new entity keys are added in the future.

            Args:
                d: Dictionary to reorder
                key_order: Preferred key order (None = preserve original order)

            Returns:
                New dictionary with ALL input keys preserved and ordered
            """
            if key_order is None:
                return d

            # Start with ordered keys that exist in dict
            ordered = {k: d[k] for k in key_order if k in d}

            # CRITICAL: Preserve ALL remaining keys (defensive programming)
            # Append keys not in key_order list in alphabetical order
            # This ensures no data loss when new entity keys are added
            remaining = {k: d[k] for k in sorted(d.keys()) if k not in ordered}

            # Merge: ordered keys first, then remaining keys
            return {**ordered, **remaining}

        # If root level has 'entities', order each entity config
        if "entities" in data and isinstance(data["entities"], dict):
            result = dict(data)  # Shallow copy root
            result["entities"] = {
                entity_name: order_dict_keys(entity_config, ENTITY_KEY_ORDER) for entity_name, entity_config in data["entities"].items()
            }
            return result

        return data

    def _apply_flow_style(self, obj: Any, max_items: int, *, in_append_item: bool = False) -> None:
        """
        Recursively mark short lists to use flow style for compact formatting.

        Lists with ≤ max_items will be formatted as [item1, item2] instead of:
        - item1
        - item2

        Special handling:
                - 'values' key: Always formatted as list of rows where each row is a
                    flow-style list on its own line, regardless of max_items.
                - 'foreign_keys', 'filters', and 'append' keys: Always use block style for readability
                    since they contain complex nested structures.
                - 'append[*].columns': Always use flow style so appended payload columns stay compact.

        Args:
            obj: Object to process (dict, list, or other)
            max_items: Maximum list length for flow style
        """

        def needs_flow_quote(value: str) -> bool:
            special_chars: list[str] = [":", "?", ",", "[", "]", "{", "}"]
            if any(ch in value for ch in special_chars):
                return True
            if value.startswith(("-", "?", ":")):
                return True
            if value.endswith(":"):
                return True
            if value.strip() != value:
                return True
            return False

        if isinstance(obj, dict):
            for key, value in obj.items():
                if key == "notes" and isinstance(value, dict):
                    for note_key, note_value in value.items():
                        if isinstance(note_value, str) and "\n" in note_value:
                            value[note_key] = LiteralScalarString(note_value.rstrip("\n"))
                elif key == "query" and isinstance(value, str) and ("\n" in value or "\r" in value):
                    normalized_query = value.replace("\r\n", "\n").replace("\r", "\n")
                    obj[key] = LiteralScalarString(normalized_query.rstrip("\n"))
                # Special case: 'values' should always be formatted as list of rows
                if key == "values" and isinstance(value, list) and value and isinstance(value[0], list):
                    # Outer list: block style (each row on its own line)
                    if not isinstance(value, CommentedSeq):
                        block_seq = CommentedSeq(value)
                        obj[key] = block_seq
                    else:
                        block_seq = value
                    # Inner lists: flow style (columns compact on one line)
                    for i, row in enumerate(block_seq):
                        if isinstance(row, list):
                            # Quote scalars that are unsafe in flow style
                            for j, cell in enumerate(row):
                                if isinstance(cell, str) and needs_flow_quote(cell):
                                    row[j] = SingleQuotedScalarString(cell)
                            if not isinstance(row, CommentedSeq):
                                flow_seq = CommentedSeq(row)
                                block_seq[i] = flow_seq
                            else:
                                flow_seq = row
                            flow_seq.fa.set_flow_style()
                # Exclude complex nested structures from flow style
                elif key in ("foreign_keys", "filters"):
                    # Always use block style for better readability
                    if isinstance(value, (dict, list)):
                        self._apply_flow_style(value, max_items, in_append_item=in_append_item)
                elif key == "append":
                    # Keep append entries in block style, but still compact nested payload columns.
                    if isinstance(value, (dict, list)):
                        self._apply_flow_style(value, max_items, in_append_item=True)
                # Regular handling for other keys
                elif isinstance(value, list) and (0 < len(value) <= max_items or (in_append_item and key == "columns")):
                    # Convert to CommentedSeq and mark for flow style
                    if not isinstance(value, CommentedSeq):
                        flow_seq = CommentedSeq(value)
                        obj[key] = flow_seq
                    else:
                        flow_seq = value
                    flow_seq.fa.set_flow_style()
                elif isinstance(value, (dict, list)):
                    self._apply_flow_style(value, max_items, in_append_item=in_append_item)
        elif isinstance(obj, list):
            for item in obj:
                if isinstance(item, (dict, list)):
                    self._apply_flow_style(item, max_items, in_append_item=in_append_item)

    def create_backup(self, file_path: str | Path) -> Path:
        """
        Create timestamped backup of file in project's backups directory.

        Args:
            file_path: File to backup (e.g., /path/to/projects/project_name/shapeshifter.yml)

        Returns:
            Path to backup file

        Raises:
            YamlServiceError: If backup cannot be created
        """
        path = Path(file_path)

        if not path.exists():
            raise YamlServiceError(f"Cannot backup non-existent file: {path}")

        # Create backup directory in project folder: project_dir/backups/
        project_dir: Path = path.parent
        backup_dir = resolve_contained_path("backups", project_dir)
        backup_dir.mkdir(parents=True, exist_ok=True)

        # Generate timestamp with microseconds to avoid collisions
        timestamp: str = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        backup_name: str = f"{path.stem}.backup.{timestamp}{path.suffix}"
        backup_path = resolve_contained_path(backup_name, backup_dir)

        try:
            logger.debug(f"Creating backup: {path} -> {backup_path}")
            shutil.copy2(path, backup_path)
            logger.info(f"Backup created: {backup_path}")
            return backup_path

        except Exception as e:
            logger.error(f"Failed to create backup of {path}: {e}")
            raise YamlServiceError(f"Failed to create backup: {e}") from e

    def validate_yaml(self, content: str) -> tuple[bool, str | None]:
        """
        Validate YAML content without loading.

        Args:
            content: YAML content as string

        Returns:
            Tuple of (is_valid, error_message)
        """
        try:

            self.yaml.load(StringIO(content))
            return True, None
        except Exception as e:  # pylint: disable=broad-except
            return False, str(e)

    def list_backups(self, *, project_dir: str | Path | None = None) -> list[Path]:
        """
        List all backup files for a project.

        Args:
            project_dir: Project directory containing backups/ subdirectory

        Returns:
            List of backup file paths, sorted by modification time (newest first)
        """
        if not project_dir:
            logger.warning("list_backups called without project_dir, returning empty list")
            return []

        backup_dir = resolve_contained_path("backups", project_dir)

        if not backup_dir.exists():
            return []

        pattern: str = "*.backup.*"
        backups = []
        for backup in backup_dir.glob(pattern):
            try:
                managed_backup = resolve_contained_path(backup, backup_dir, allow_absolute=True)
            except ValueError:
                continue
            if managed_backup.is_file():
                backups.append(managed_backup)
        backups.sort(key=lambda p: p.stat().st_mtime, reverse=True)

        logger.debug(f"Found {len(backups)} backup(s) for pattern '{pattern}' in {backup_dir}")
        return list(backups)

    def restore_backup(self, backup_path: str | Path, target_path: str | Path, create_backup: bool = True) -> Path:
        """
        Restore a backup file to target location.

        Args:
            backup_path: Path to backup file
            target_path: Target path for restoration
            create_backup: Whether to backup current file before restoring

        Returns:
            Path to restored file

        Raises:
            YamlServiceError: If restoration fails
        """
        backup = Path(backup_path)
        target = Path(target_path)

        try:
            backup = resolve_contained_path(backup, target.parent / "backups", allow_absolute=True)
            target = resolve_contained_path(target.name, target.parent, allow_absolute=False)
        except ValueError as exc:
            raise YamlServiceError("Backup path is outside the managed project directory") from exc

        if not backup.exists():
            raise YamlServiceError(f"Backup file not found: {backup}")

        try:
            # Create backup of current file before restoring
            if create_backup and target.exists():
                self.create_backup(target)

            # Copy backup to target
            shutil.copy2(backup, target)
            logger.info(f"Restored backup: {backup} -> {target}")
            return target

        except Exception as e:
            logger.error(f"Failed to restore backup {backup}: {e}")
            raise YamlServiceError(f"Failed to restore backup: {e}") from e


# Singleton instance
_yaml_service: YamlService | None = None  # pylint: disable=invalid-name


def get_yaml_service() -> YamlService:
    """Get singleton YamlService instance."""
    global _yaml_service  # pylint: disable=global-statement
    if _yaml_service is None:
        _yaml_service = YamlService()
    return _yaml_service
