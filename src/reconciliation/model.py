"""Domain models for reconciliation system.

These models represent the business domain and are independent of API/persistence concerns.
They mirror the Pydantic DTO models but use dataclasses for flexibility and independence.
"""

import math
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Mapping


@dataclass
class ResolutionSource:
    """Custom data source for reconciliation (alternative to entity preview data)."""

    data_source: str
    type: str = "sql"
    query: str = ""


@dataclass
class ResolutionTarget:
    """Entity resolution specification for reconciliation."""

    service_type: str | None = None
    columns: list[str] = field(default_factory=list)


@dataclass
class ResolutionCandidate:
    """Candidate returned by the matching service for a normalized row."""

    id: str
    name: str
    score: float | None = None
    match: bool | None = None
    distance_km: float | None = None
    description: str | None = None
    matched_term: str | None = None


@dataclass
class ResolutionTranslation:
    """Search terms returned for a translated query."""

    source_language: str
    target_language: str
    terms: list[str]


class DecisionStatus(str, Enum):
    """Review state of a reconciliation decision."""

    PROPOSED = "proposed"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    LOCAL_ONLY = "local-only"


@dataclass
class ResolvedEntityPair:
    """Review decision for one encoded business key."""

    local_key_value: str
    source_value: Any
    status: DecisionStatus = DecisionStatus.PROPOSED
    target_id: int | None = None
    confidence: float | None = None
    notes: str | None = None
    created_at: str | None = None
    created_by: str | None = None
    last_modified: str | None = None
    candidate_id: str | None = None
    curated_values: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        # Reads tolerate legacy version 3.0 entries, including accepted decisions
        # with a missing, blank, or mismatched candidate reference. Write paths run
        # the shared reference validator before saving a decision.
        if not self.local_key_value:
            raise ValueError("A reconciliation decision requires an encoded local_key_value")
        if self.curated_values is not None:
            if self.status != DecisionStatus.LOCAL_ONLY:
                raise ValueError("Only New reconciliation decisions may contain curated values")
            if not self.curated_values:
                self.curated_values = None
            else:
                for column, value in self.curated_values.items():
                    if not isinstance(column, str) or not column.strip():
                        raise ValueError("Curated value columns must be non-empty strings")
                    item = getattr(value, "item", None)
                    if callable(item) and not isinstance(value, (str, bytes, bytearray)):
                        try:
                            value = item()
                        except (TypeError, ValueError):
                            pass
                    if value is not None and not isinstance(value, (str, int, float, bool)):
                        raise ValueError(f"Curated value for column '{column}' must be a scalar")
                    if isinstance(value, float) and not math.isfinite(value):
                        raise ValueError(f"Curated value for column '{column}' must be finite")

    @property
    def is_empty_proposal(self) -> bool:
        """True for a `proposed` entry without notes, which holds nothing the catalog needs to keep."""
        return self.status == DecisionStatus.PROPOSED and not (self.notes or "").strip()


@dataclass
class EntityResolutionMetadata:
    """Metadata for a entity-field resolution set.

    - `source` is the data used for entity resolution (either entity preview or custom query).
    - `property_mappings` define how to map remote (OpenRefine) service properties to columns in source.
    - `remote` specifies the OpenRefine entity type and additional columns.
    - `mapping` contains the individual resolved items.
    """

    remote: ResolutionTarget
    source: str | ResolutionSource | None = None
    property_mappings: dict[str, str] = field(default_factory=dict)
    auto_accept_threshold: float = 0.95
    review_threshold: float = 0.70

    def update_thresholds(self, threshold: float, review_threshold: float | None = None) -> bool:
        """Update auto-accept and review thresholds."""
        updated = False
        if threshold != self.auto_accept_threshold:
            self.auto_accept_threshold = threshold
            updated = True
        if review_threshold is not None and review_threshold != self.review_threshold:
            self.review_threshold = review_threshold
            updated = True
        return updated

    def update(self, **kwargs) -> None:
        for key, value in kwargs.items():
            if not hasattr(self, key):
                raise ValueError(f"Invalid metadata field: {key}")
            setattr(self, key, value)


def index_groups(groups: Mapping[str, list[str]], statuses: Mapping[str, str]) -> dict[str, str]:
    """Checks the shape of a specification's groups and returns a child key -> parent key index.

    `groups` maps each parent key to its child keys. `statuses` maps each key with a decision
    entry to its status. Raises ValueError for a blank key, an empty child list, a parent listed
    as its own child, a child listed twice, a child that is also a parent, a child with a decision
    entry, or a rejected parent.
    """
    parents: dict[str, str] = {}
    for parent_key, child_keys in groups.items():
        if not parent_key.strip():
            raise ValueError("A reconciliation group requires a parent business key")
        if not child_keys:
            raise ValueError(f"Reconciliation group {parent_key!r} has no child keys")
        if statuses.get(parent_key) == DecisionStatus.REJECTED.value:
            raise ValueError(f"Rejected business key {parent_key!r} cannot be a group parent")
        for child_key in child_keys:
            if not child_key.strip():
                raise ValueError(f"Reconciliation group {parent_key!r} has a blank child key")
            if child_key == parent_key:
                raise ValueError(f"Business key {parent_key!r} cannot be its own group child")
            if child_key in parents:
                raise ValueError(f"Business key {child_key!r} is listed as a group child more than once")
            if child_key in groups:
                raise ValueError(f"Business key {child_key!r} cannot be both a group parent and a child")
            if child_key in statuses:
                raise ValueError(f"Group child {child_key!r} cannot have its own decision")
            parents[child_key] = parent_key
    return parents


@dataclass
class EntityResolutionSet:
    """Container for entity resolution data for an entity and field.

    `groups` maps a parent business key to the ordered keys of its children. A child has no
    decision entry and follows its parent's decision. A parent needs no entry. Change groups
    only through `group` and `ungroup`, which keep the child -> parent index current.
    """

    metadata: EntityResolutionMetadata
    links: list[ResolvedEntityPair] = field(default_factory=list)
    groups: dict[str, list[str]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        keys = [link.local_key_value for link in self.links]
        if len(keys) != len(set(keys)):
            raise ValueError("Duplicate reconciliation decision local_key_value")
        self._parents: dict[str, str] = index_groups(self.groups, {link.local_key_value: link.status.value for link in self.links})

    def parent_of(self, local_key_value: str) -> str | None:
        """Returns the parent key of a group child, or None for any other key."""
        return self._parents.get(local_key_value)

    def group(self, parent_key: str, child_key: str) -> ResolvedEntityPair | None:
        """Places a key under a parent and removes the child's decision entry.

        Returns the removed entry, if any. Raises ValueError when the change would break the
        grouping rules.
        """
        if not parent_key.strip() or not child_key.strip():
            raise ValueError("Grouping requires a parent key and a child key")
        if parent_key == child_key:
            raise ValueError(f"Business key {parent_key!r} cannot be its own group child")
        current_parent = self.parent_of(child_key)
        if current_parent is not None:
            raise ValueError(f"Business key {child_key!r} is already grouped under {current_parent!r}; ungroup it first")
        if child_key in self.groups:
            raise ValueError(f"Business key {child_key!r} has children and cannot become a child; ungroup its children first")
        if self.parent_of(parent_key) is not None:
            raise ValueError(f"Business key {parent_key!r} is a group child and cannot be a parent")
        parent = self.get(parent_key)
        if parent is not None and parent.status == DecisionStatus.REJECTED:
            raise ValueError(f"Rejected business key {parent_key!r} cannot be a group parent")
        removed = self.get(child_key)
        self.remove(child_key)
        self.groups.setdefault(parent_key, []).append(child_key)
        self._parents[child_key] = parent_key
        return removed

    def ungroup(self, parent_key: str, child_key: str) -> None:
        """Removes a child from its parent's group. The child is then undecided.

        Raises ValueError when the key is not a child of that parent.
        """
        if self.parent_of(child_key) != parent_key:
            raise ValueError(f"Business key {child_key!r} is not grouped under {parent_key!r}")
        self.groups[parent_key].remove(child_key)
        if not self.groups[parent_key]:
            del self.groups[parent_key]
        del self._parents[child_key]

    def add(self, item: ResolvedEntityPair) -> None:
        """Add or update a mapping item.

        If a mapping for the same business key exists, it will be replaced. Raises ValueError
        for a decision on a group child and for rejecting a group parent.
        """
        parent_key = self.parent_of(item.local_key_value)
        if parent_key is not None:
            raise ValueError(f"Business key {item.local_key_value!r} is grouped under {parent_key!r}; ungroup this row first")
        if item.status == DecisionStatus.REJECTED and item.local_key_value in self.groups:
            raise ValueError(f"Business key {item.local_key_value!r} has grouped rows; ungroup them before rejecting it")
        self.links = [m for m in self.links if m.local_key_value != item.local_key_value]
        self.links.append(item)

    def remove(self, local_key_value: str) -> bool:
        """Remove a mapping item by source value.

        Returns:
            True if item was found and removed, False otherwise
        """
        original_length: int = len(self.links)
        self.links = [m for m in self.links if m.local_key_value != local_key_value]
        return len(self.links) < original_length

    def remove_empty_proposals(self) -> None:
        """Removes `proposed` entries without notes."""
        self.links = [m for m in self.links if not m.is_empty_proposal]

    def get(self, local_key_value: str) -> ResolvedEntityPair | None:
        """Get a decision by encoded business key."""
        for item in self.links:
            if item.local_key_value == local_key_value:
                return item
        return None

    def is_empty(self) -> bool:
        """Returns True when the specification has no decision entries and no groups."""
        return not self.links and not self.groups

    def count(self) -> int:
        """Returns the number of decision entries plus the number of grouped rows."""
        return len(self.links) + len(self._parents)


@dataclass
class EntityResolutionCatalog:
    """Complete entity mapping registry for all entities.

    Top-level domain model for managing entity mappings across a project.
    """

    version: str
    service_url: str
    entities: dict[str, dict[str, EntityResolutionSet]] = field(default_factory=dict)

    def get(self, entity_name: str, target_field: str) -> EntityResolutionSet | None:
        """Get mapping for an entity and target field."""
        if entity_name not in self.entities:
            return None
        return self.entities[entity_name].get(target_field)

    def exists(self, entity_name: str, target_field: str) -> bool:
        """Check if mapping exists for entity and target field."""
        return self.get(entity_name, target_field) is not None

    def add(self, entity_name: str, target_field: str, mapping: EntityResolutionSet) -> None:
        """Add or update an entity mapping."""
        if entity_name not in self.entities:
            self.entities[entity_name] = {}
        self.entities[entity_name][target_field] = mapping

    def remove(self, entity_name: str, target_field: str) -> bool:
        """Remove an entity mapping.

        Returns:
            True if mapping was found and removed, False otherwise
        """
        if entity_name not in self.entities:
            return False
        if target_field not in self.entities[entity_name]:
            return False

        del self.entities[entity_name][target_field]

        # Clean up empty entity dict
        if not self.entities[entity_name]:
            del self.entities[entity_name]

        return True

    def list(self) -> list[tuple[str, str, EntityResolutionSet]]:
        """List all mappings as (entity_name, target_field, mapping) tuples."""
        result: list[tuple[str, str, EntityResolutionSet]] = []
        for entity_name, fields in self.entities.items():
            for target_field, mapping in fields.items():
                result.append((entity_name, target_field, mapping))
        return result

    def update_metadata(self, entity_name: str, target_field: str, metadata: EntityResolutionMetadata) -> bool:
        """Update metadata of an existing mapping.

        Returns:
            True if mapping was found and updated, False otherwise
        """
        mapping: EntityResolutionSet | None = self.get(entity_name, target_field)
        if not mapping:
            # raise KeyError(f"Entity mapping for entity '{entity_name}' and target field '{target_field}' not found")
            return False

        mapping.metadata = metadata

        return True
