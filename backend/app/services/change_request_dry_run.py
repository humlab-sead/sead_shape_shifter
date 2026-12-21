"""Local stand-in for SIMS, SEAD checker wrapper and saved files for Change Request dry runs.

A dry run uses the normal Change Request workflow, the real ``SimsClient`` and the real SIMS
adapter. Only the HTTP transport below the client is replaced, so the saved requests are the
ones a normal run sends. New identities get placeholder IDs that must never reach SEAD.
"""

from __future__ import annotations

import csv
import json
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from itertools import count
from numbers import Integral
from pathlib import Path
from typing import Any, Protocol
from uuid import UUID, uuid4

import httpx
from pydantic import BaseModel

from backend.app.models.sims import (
    BindingSetResponse,
    BindingSetState,
    CapabilitiesResponse,
    EntityCapabilityResponse,
    EntityContractState,
    RegisterScopeContractsRequest,
    ResolutionOutcome,
    ResolutionRequest,
    ResolveRequest,
    ResolveResponse,
    ScopeContractRegistration,
)

FIRST_PLACEHOLDER_ID = -1000000001
"""First placeholder ID; fits a 32-bit integer column and differs from values such as -1 in source data."""

SIMS_CHECKS_NOT_MADE: tuple[str, ...] = (
    "Whether the entity types are enabled in SIMS",
    "Whether SIMS accepts the registered business keys",
    "Whether an identity already exists in SIMS",
    "Whether SIMS accepts the batch",
    "Whether the Binding Set needs confirmation",
)

SIMS_REQUESTS_FILE = "sims-requests.json"
IDENTITIES_FILE = "identities.csv"
IDENTITY_COLUMNS = ("entity", "business_key", "id", "kind")


class UnexpectedSimsRequestError(RuntimeError):
    """Raised when the stand-in has no answer for a SIMS request; stops the dry run."""


class PlaceholderIds:
    """Issues placeholder IDs that count down, and recognizes the ones it has issued."""

    def __init__(self) -> None:
        self._next_id = FIRST_PLACEHOLDER_ID

    def next_id(self) -> int:
        """Return the next unused placeholder ID."""
        placeholder = self._next_id
        self._next_id -= 1
        return placeholder

    def is_placeholder(self, value: object) -> bool:
        """Return whether a value equals an ID this object has issued.

        Accepts whole floats, because pandas stores integers as floats in a column with missing
        values and in a row with only numeric columns. Nulls, booleans and text are never placeholders.
        """
        if isinstance(value, bool) or not isinstance(value, (Integral, float)):
            return False
        if isinstance(value, float) and not value.is_integer():
            return False
        return self._next_id < int(value) <= FIRST_PLACEHOLDER_ID


class SimsDryRunTransport(httpx.AsyncBaseTransport):
    """Answers SIMS requests inside the process and records them in ``exchanges``.

    Each exchange has the method, path, body and answer. Headers are never recorded, because they
    can hold the SIMS token. A request without an answer is recorded with a null answer and raises
    ``UnexpectedSimsRequestError``. Use one object per dry run.
    """

    def __init__(self, entity_names: Iterable[str], placeholder_ids: PlaceholderIds) -> None:
        self.exchanges: list[dict[str, Any]] = []
        self._entity_names = list(entity_names)
        self._placeholder_ids = placeholder_ids
        self._identities: dict[tuple[str, str], tuple[int, UUID]] = {}
        self._scope_uuid = uuid4()
        self._binding_set: BindingSetResponse | None = None

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        """Record one request and return the stand-in's answer."""
        content = await request.aread()
        body = json.loads(content) if content else None
        exchange: dict[str, Any] = {"method": request.method, "path": request.url.path, "body": body, "answer": None}
        self.exchanges.append(exchange)
        exchange["answer"] = self._answer(request.method, request.url.path, body).model_dump(mode="json")
        return httpx.Response(200, json=exchange["answer"], request=request)

    def _answer(self, method: str, path: str, body: Any) -> BaseModel:
        # The service URL may have its own path before "/identity/".
        endpoint = path.rpartition("/identity/")[2]
        match method, endpoint.split("/"):
            case "GET", ["capabilities"]:
                return self._capabilities()
            case "POST", ["scope-contracts"]:
                return self._register_contracts(RegisterScopeContractsRequest.model_validate(body))
            case "POST", ["resolve"]:
                return self._resolve(ResolveRequest.model_validate(body))
            case "GET", ["binding-sets", binding_set_uuid] if self._is_current_binding_set(binding_set_uuid):
                return self._current_binding_set()
            case "POST", ["binding-sets", binding_set_uuid, "change-request"] if self._is_current_binding_set(binding_set_uuid):
                self._binding_set = self._current_binding_set().model_copy(update={"change_request_name": body["change_request_name"]})
                return self._binding_set
        raise UnexpectedSimsRequestError(f"The dry run has no answer for the SIMS request {method} {path}")

    def _capabilities(self) -> CapabilitiesResponse:
        return CapabilitiesResponse(
            version="dry-run",
            entities=[
                EntityCapabilityResponse(
                    entity_type=entity_name,
                    entity_subtype=entity_name,
                    bind_existing=True,
                    allocate_new=True,
                    auto_confirm=True,
                    accept_uuid=False,
                )
                for entity_name in self._entity_names
            ],
            shared_identity_requests=True,
        )

    def _register_contracts(self, request: RegisterScopeContractsRequest) -> ScopeContractRegistration:
        return ScopeContractRegistration(
            scope_name=request.scope_name,
            scope_uuid=self._scope_uuid,
            entities=[
                EntityContractState(entity_type=entity.entity_type, business_keys=entity.business_keys, state="created")
                for entity in request.entities
            ],
        )

    def _resolve(self, request: ResolveRequest) -> ResolveResponse:
        outcomes: list[ResolutionOutcome] = []
        for item in request.requests:
            outcomes.append(self._outcome(item, outcomes))

        now = datetime.now(UTC)
        submission_uuid = uuid4()
        self._binding_set = BindingSetResponse(
            binding_set_uuid=uuid4(),
            submission_uuid=submission_uuid,
            lifecycle_state=BindingSetState.CONFIRMED,
            binding_count=len(outcomes),
            created_at=now,
            confirmed_at=now,
        )
        return ResolveResponse(
            submission_uuid=submission_uuid,
            scope_uuid=self._scope_uuid,
            binding_set=self._binding_set,
            outcomes=outcomes,
        )

    def _outcome(self, item: ResolutionRequest, earlier_outcomes: Sequence[ResolutionOutcome]) -> ResolutionOutcome:
        """Return the outcome for one requested identity; a shared row may refer only to an earlier row."""
        position = item.shares_identity_with
        if position is not None:
            if position >= len(earlier_outcomes):
                raise UnexpectedSimsRequestError(
                    f"A row of '{item.entity_type}' shares the identity at position {position}, which is not an earlier row"
                )
            return earlier_outcomes[position].model_copy(update={"source_identity_uuid": uuid4(), "entity_type": item.entity_type})

        if item.approved_aggregate_id is not None:
            outcome, target_id, tracked_uuid = "matched", item.approved_aggregate_id, uuid4()
        else:
            key = (item.entity_type, item.primary_signal.identity_value)
            if key not in self._identities:
                self._identities[key] = (self._placeholder_ids.next_id(), uuid4())
            outcome, (target_id, tracked_uuid) = "new", self._identities[key]
        return ResolutionOutcome(
            source_identity_uuid=uuid4(),
            entity_type=item.entity_type,
            outcome=outcome,
            tracked_identity_uuid=tracked_uuid,
            target_id=target_id,
        )

    def _is_current_binding_set(self, binding_set_uuid: str) -> bool:
        return self._binding_set is not None and str(self._binding_set.binding_set_uuid) == binding_set_uuid

    def _current_binding_set(self) -> BindingSetResponse:
        assert self._binding_set is not None  # checked by _is_current_binding_set
        return self._binding_set


class TargetChecker(Protocol):
    """The SEAD operations that the Change Request ingester uses."""

    async def target_id_exists(self, table_name: str, public_id_column: str, target_id: int) -> bool: ...

    async def target_id_column_type(self, table_name: str, public_id_column: str) -> str | None: ...

    async def row_exists(self, table_name: str, filters: dict[str, object]) -> bool: ...

    async def reserve_database_id(self, table_name: str, public_id_column: str) -> int: ...


class DryRunTargetChecker:
    """Passes SEAD lookups with real values to the real checker and skips those with a placeholder.

    A skipped lookup answers "not found" and is counted per table in ``skipped_checks``. Database
    sequence IDs come from the placeholder counter, so ``nextval`` is never called.
    """

    def __init__(self, checker: TargetChecker, placeholder_ids: PlaceholderIds) -> None:
        self.skipped_checks: dict[str, int] = {}
        self._checker = checker
        self._placeholder_ids = placeholder_ids

    async def target_id_exists(self, table_name: str, public_id_column: str, target_id: int) -> bool:
        """Return whether the ID exists in SEAD, or False without a lookup for a placeholder."""
        if self._skip(table_name, [target_id]):
            return False
        return await self._checker.target_id_exists(table_name, public_id_column, target_id)

    async def target_id_column_type(self, table_name: str, public_id_column: str) -> str | None:
        """Return the column type from SEAD."""
        return await self._checker.target_id_column_type(table_name, public_id_column)

    async def row_exists(self, table_name: str, filters: dict[str, object]) -> bool:
        """Return whether a matching SEAD row exists, or False without a lookup when a filter holds a placeholder."""
        if self._skip(table_name, filters.values()):
            return False
        return await self._checker.row_exists(table_name, filters)

    async def reserve_database_id(self, table_name: str, public_id_column: str) -> int:  # pylint: disable=unused-argument
        """Return the next placeholder ID instead of using the SEAD sequence."""
        return self._placeholder_ids.next_id()

    def _skip(self, table_name: str, values: Iterable[object]) -> bool:
        """Count the lookup as skipped and return True when a value is a placeholder."""
        if not any(self._placeholder_ids.is_placeholder(value) for value in values):
            return False
        self.skipped_checks[table_name] = self.skipped_checks.get(table_name, 0) + 1
        return True


def utc_now() -> datetime:
    """Return the current UTC time; separated for deterministic tests."""
    return datetime.now(UTC)


def reserve_dry_run_folder(project_folder: Path) -> Path:
    """Create and return a new folder under ``output/dry-runs`` in the project folder.

    The folder name is the current UTC time. A number is added when the name is taken.
    """
    root = project_folder / "output" / "dry-runs"
    root.mkdir(parents=True, exist_ok=True)
    name = utc_now().strftime("%Y%m%dT%H%M%SZ")
    for attempt in count(1):
        folder = root / (name if attempt == 1 else f"{name}-{attempt}")
        try:
            folder.mkdir()
        except FileExistsError:
            continue
        return folder
    raise AssertionError("unreachable")


def write_request_files(folder: Path, exchanges: Sequence[dict[str, Any]]) -> None:
    """Write ``sims-requests.json`` and ``identities.csv`` from the recorded exchanges."""
    (folder / SIMS_REQUESTS_FILE).write_text(json.dumps(exchanges, indent=2, ensure_ascii=False), encoding="utf-8")
    with (folder / IDENTITIES_FILE).open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=IDENTITY_COLUMNS)
        writer.writeheader()
        writer.writerows(_identity_rows(exchanges))


def count_new_identities(exchanges: Sequence[dict[str, Any]]) -> dict[str, int]:
    """Return the number of distinct new SIMS identities per entity; leaves out database sequence IDs."""
    new_ids: dict[str, set[int]] = {}
    for row in _identity_rows(exchanges):
        if row["kind"] == "new":
            new_ids.setdefault(row["entity"], set()).add(row["id"])
    return {entity_name: len(ids) for entity_name, ids in new_ids.items()}


def _identity_rows(exchanges: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return one row per identity in the answered resolve requests."""
    rows: list[dict[str, Any]] = []
    for exchange in exchanges:
        if not exchange["path"].endswith("/identity/resolve") or exchange["answer"] is None:
            continue
        for request, outcome in zip(exchange["body"]["requests"], exchange["answer"]["outcomes"], strict=True):
            if request.get("shares_identity_with") is not None:
                kind = "shared"
            elif request.get("approved_aggregate_id") is not None:
                kind = "existing"
            else:
                kind = "new"
            rows.append(
                {
                    "entity": request["entity_type"],
                    "business_key": request["primary_signal"]["identity_value"],
                    "id": outcome["target_id"],
                    "kind": kind,
                }
            )
    return rows
