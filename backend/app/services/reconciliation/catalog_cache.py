"""Keeps parsed reconciliation catalogs in memory between requests."""

import hashlib
import pickle
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from src.reconciliation import model as core


@dataclass
class _Entry:
    lock: threading.Lock = field(default_factory=threading.Lock)
    digest: bytes = b""
    snapshot: bytes = b""


class CatalogCache:
    """Stores one parsed catalog per file, valid only while the file content is unchanged.

    Parsing a catalog with many saved decisions takes seconds. Each entry holds a hash of the
    file content and a serialized snapshot of the parsed catalog. Every call returns a new copy
    restored from the snapshot, so changes that a caller makes to its catalog are never seen by
    later calls. Because the hash covers the content, any change to the file is noticed.

    Safe to call from several threads. Callers that ask for the same file at the same time wait
    for one parse.
    """

    def __init__(self) -> None:
        self._entries: dict[Path, _Entry] = {}

    def get(self, path: Path, content: bytes, parse: Callable[[bytes], core.EntityResolutionCatalog]) -> core.EntityResolutionCatalog:
        """Returns the catalog for `content`, calling `parse` only when the content has changed.

        Errors raised by `parse` are passed on and nothing is stored for that content.
        """
        digest: bytes = hashlib.sha256(content).digest()
        entry: _Entry = self._entries.setdefault(path, _Entry())
        with entry.lock:
            if entry.digest != digest:
                catalog: core.EntityResolutionCatalog = parse(content)
                entry.snapshot = pickle.dumps(catalog, protocol=pickle.HIGHEST_PROTOCOL)
                entry.digest = digest
                return catalog
            snapshot: bytes = entry.snapshot
        # The snapshot was made above from this process's own objects; it is never read from disk.
        return pickle.loads(snapshot)
