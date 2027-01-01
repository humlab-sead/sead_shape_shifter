# Shape Shifter - Design

## Purpose

This document describes the architecture and design of Shape Shifter: how the system is structured, how its major components interact, which design decisions shape the code, and what constraints and tradeoffs operators and contributors need to understand. It is the primary entry point for anyone working on the codebase.

## Audience and Scope

Written for developers and maintainers who need to understand how the system is organized, how to extend it, and what boundaries must not be crossed. Local setup and contributor workflow belong in [DEVELOPMENT.md](DEVELOPMENT.md). Deployment procedures belong in [OPERATIONS.md](OPERATIONS.md).

---

## System Context and Boundaries

Shape Shifter is a **data transformation system** that harmonizes heterogeneous input data into a target schema through declarative YAML configuration. It is used primarily to prepare archaeological research data for import into the SEAD database.

**In scope:** project configuration management, data extraction, transformation pipeline, validation, output dispatch, and the editor UI.

**Out of scope:** the SEAD Clearinghouse itself, the SIMS identity management service, the SEAD authority system, the OpenRefine reconciliation service, and the source databases. These are external systems that Shape Shifter integrates with but does not own.

**External integrations:**

| System                                  | Direction | Protocol       | Purpose                                  |
|-----------------------------------------|-----------|----------------|------------------------------------------|
| SEAD databases (PostgreSQL / MS Access) | Inbound   | SQL            | Source data for extraction               |
| CSV / Excel files                       | Inbound   | File I/O       | Source data for extraction               |
| SIMS (`sead_authority_service`)         | Outbound  | HTTP           | Identity resolution and change detection |
| SAS (`sead_authority_service`)          | Outbound  | HTTP           | Entity reconciliation                    |
| ~~OpenRefine reconciliation service~~   | Outbound  | HTTP           | FK candidate suggestions                 |
| Output files (Excel, CSV) or DB         | Outbound  | File I/O / SQL | Dispatch results                         |

---

## High-Level Architecture

Shape Shifter is a monorepo with three loosely-coupled layers served as a single container in production:

```
┌────────────────────────────────────────────────┐
│                  Web Browser                   │
│       Frontend (Vue 3 + Vuetify + Pinia)       │
│  Configuration editor • Validation • Preview   │
└─────────────────────┬──────────────────────────┘
                      │ REST/JSON (/api/v1)
┌─────────────────────┴──────────────────────────┐
│              Backend (FastAPI)                 │
│            API Layer • Services                │
├------------------------------------------------┤
│               Mappers layer                    │
├────────────────────────────────────────────────┤
│                Core (src/)                     │
│  Pipeline • Loaders • Validators • Dispatchers │
└─────────────────────┬──────────────────────────┘
                      │
          ┌───────────┴──────────┐
          │      File system     │  YAML projects, logs, output, backups
          │   Source databases   │  PostgreSQL, SQLite, MS Access, Parquet, CSV, ...
          └──────────────────────┘
```

The backend serves the Vue frontend as static files, so the deployed artifact is a single container.

---

## Components and Responsibilities

### Core (`src/`)

Owns the transformation pipeline. Takes a resolved project configuration and produces processed entity DataFrames.

- **Pipeline phases** (in order): Extract → Filter → Link → Unnest → Translate → Store
- **Orchestrator**: `ShapeShifter` in `src/normalizer.py` using `ProcessState`
- **Entity types**: `sql`, `csv`, `xlsx`, `fixed`, `merged`, `internal`
- **Loaders** (`src/loaders/`): pluggable async data source connectors registered via `@DataLoaders.register`. Loaders that need runtime context (e.g., `DuckDbLoader`) override `DataLoader.create(**context)` to receive it; the orchestrator passes a uniform context dict without loader-specific branching. The reserved sentinel `data_source: "@internal"` routes a `type: sql` entity to `DuckDbLoader`, which queries already-processed entities via an in-memory DuckDB workspace.
- **Constraint validators** (`src/specifications/constraints.py`): foreign-key checks during linking (cardinality, null keys, uniqueness, matching), registered via `@Validators.register`
- **Data validators** (`src/validators/`): checks on loaded data that receive DataFrames and do not fetch data
- **Dispatchers** (`src/dispatch.py`): output format handlers registered via `@Dispatchers.register`
- **Specifications** (`src/specifications/`): project-level structural validation (DAG, references, identity)

Core has no dependency on FastAPI or Pydantic API models. It operates entirely on resolved Python data structures.

### Backend (`backend/app/`)

Exposes Core capabilities as a REST API and manages the project editing lifecycle.

- **Routers** (`api/v1/endpoints/`): thin HTTP layer; one module per resource
- **Services** (`services/`): business logic — project CRUD, validation orchestration, preview, schema introspection, task management
- **Mappers** (`mappers/`): translate between API models and Core models; the only layer that resolves environment variables and directives
- **Models** (`models/`): Pydantic v2 schemas for request/response validation; always hold raw `${ENV_VARS}` and `@directives`
- **Clients** (`clients/`): async `httpx` wrappers for SIMS and reconciliation services
- **`ApplicationState`** (`core/state_manager.py`): lifespan-scoped singleton managing active editing sessions (project objects in memory)

### Frontend (`frontend/src/`)

A Vue 3 SPA built with Vuetify and Pinia.

- **Stores** (`stores/`): Pinia state for projects, entities, validation, sessions
- **Composables** (`composables/`): reusable logic for validation, entity preview, debouncing
- **API layer** (`api/`): Axios client modules per resource; no API calls in components
- **Key UI components**: Monaco-based YAML editor, entity form editor, dependency graph, validation panel, schema explorer

---

## Key Flows and Interactions

See [DIAGRAMS.md](DIAGRAMS.md) for detailed sequence and state diagrams for each flow.

### Project load  →  [sequence diagram](DIAGRAMS.md#15-project-load--sequence)

```
User selects project
  ↓
Frontend: GET /api/v1/projects/{name}
  ↓
Backend: ProjectMapper.to_api_config()
  ├─ Read YAML from disk
  ├─ Preserve ${ENV_VARS} and @directives unchanged
  └─ Return API model (unresolved)
  ↓
Frontend: Store in Pinia (projectStore)
  ↓
Frontend: Render entity list and editor
```

### Entity preview  →  [sequence diagram](DIAGRAMS.md#16-entity-preview--sequence)

```
User edits entity in Monaco
  ↓
Frontend: Debounced 300 ms
  ↓
Backend: POST /api/v1/preview
  ├─ Check 3-tier cache (TTL / project version / entity xxhash)
  ├─ [MISS] ProjectMapper.to_core()  ←  resolve env vars + directives
  ├─ [MISS] Core: ShapeShifter.preview(entity, limit)
  └─ Return preview rows
  ↓
Frontend: Update split-view grid
```

### Validation  →  [sequence diagram](DIAGRAMS.md#17-validation--sequence)

```
User clicks "Check Project"
  ↓
Backend: POST /api/v1/validate → ValidationService
  ├─ Structural validation
  │   ├─ YAML schema, required fields
  │   ├─ Entity references (no missing deps)
  │   └─ DAG cycle detection
  ├─ Constraint validation
  │   ├─ FK definitions and cardinality
  │   └─ Functional dependencies
  └─ Data validation (optional)
      ├─ complete (default): one full normalization, aborts when any entity cannot be produced
      ├─ sample: preview fetch per entity (up to sample_size rows, default 1000); link troubleshooting is turned
      │            off for these results because a truncated frame cannot confirm a match
      └─ single_pass: one full normalization, reports each entity that cannot be
          produced and skips only its dependents
          └─ used by task status (GET /projects/{name}/tasks)
  ↓
Frontend: ValidationResult grouped by severity (error / warning / info)
```

### Execution  →  [sequence diagram](DIAGRAMS.md#18-execution--sequence)

```
User clicks "Execute"
  ↓
Backend: POST /api/v1/execute
  ↓
ProjectMapper.to_core()  ←  full env var + directive resolution
  ↓
Core: ShapeShifter.normalize()
  ├─ ProcessState: Topological sort (DAG → ordered list)
  └─ For each entity (dependency order):
      ├─ If type == "merged":
      │   ├─ Collect branch DataFrames (already processed)
      │   ├─ Inject {entity}_branch discriminator column
      │   ├─ Propagate sparse FK columns ({source}_id → system_id, pd.NA for others)
      │   ├─ Concatenate (union of columns, null-fill branch-only columns)
      │   └─ Apply post-merge: extra_columns, foreign_keys, drop_duplicates, columns
      └─ Otherwise (standard entity):
          Extract → Filter → Link → Unnest → Translate
  ↓
Store via Dispatcher (Excel / CSV / database)
  ↓
Frontend: Show completion status
```

### Project save

There is no endpoint that saves a whole project from the forms. Each editor saves its own part, so an open page cannot overwrite the other parts with an older copy.

```
User saves in an editor
  ↓
Backend: one endpoint for each part
  ├─ Entity        → compares the entity's ETag; [CONFLICT] returns 409 → user must refresh
  ├─ Metadata      → replaces the metadata section
  ├─ Data sources  → replaces the options section
  └─ YAML tab      → replaces the project file or the local target model file; the request also has
                     the text that was loaded, and [CONFLICT] returns 409 if the file differs from it
  ↓
Backend: Write a timestamped backup, then the project YAML
  (@directives and ${ENV_VARS} are kept as written)
  ↓
Frontend: Show that the part is saved
```

---

## Data and Persistence Design

**Project files**: all project state is stored as YAML files in the configured `PROJECTS_DIR`. There is no database for project metadata. The file system is the source of truth.

**Editing state**: `ApplicationState` holds active `Project` objects (API-layer models) in memory during editing. On save the mapper serializes back to YAML, preserving directives. A timestamped backup is written to `BACKUPS_DIR` before every save.

**Shared reference data**: `GLOBAL_DATA_DIR` and `GLOBAL_DATA_SOURCE_DIR` hold shared files that multiple projects can reference via `@include:` or `@load:` directives.

**No cross-request database**: there is no Redis, no relational store for sessions, and no persistent cache. Cache state is per-process and lost on restart.

**Output**: execution results are written to `OUTPUT_DIR`. These are ephemeral; no retention policy is applied automatically.

**Mapping sidecar**: entity ID mappings (business-key → target-ID links) are stored in a separate `shapeshifter.mapping.yml` sidecar file alongside `shapeshifter.yml`. This keeps large mapping datasets out of the main project YAML and supports provenance tracking per link. The sidecar is loaded on project open, cached in memory, and invalidated on save.

### Mapping Sidecar Design

The mapping sidecar consolidates all ID mapping persistence into a single file with explicit provenance and commit semantics. It replaces the legacy `options.mappings` section in `shapeshifter.yml` (which is ignored for new projects).

**File structure** (`shapeshifter.mapping.yml`):

```yaml
version: "2.0"
metadata:
  created_at: "2026-06-14T10:00:00Z"
  updated_at: "2026-06-14T12:00:00Z"
  project: "my_project"
entities:
  taxon:
    local_key: "PCODE"          # Business key column(s)
    public_id: "taxon_id"       # Must match entity public_id in shapeshifter.yml
    entity_type: "primary"
    links:
      "PLANT001":
        target_id: 101
        source: "manual"        # "manual" | "reconciliation" | "import"
        confidence: 1.0
        committed_at: "2026-06-14T10:00:00Z"
        created_by: "user@example.com"
```

The application refuses to load a sidecar whose `version` it does not support, and leaves the file unchanged. The same applies to the reconciliation catalog.

**Precedence during normalization** (first match wins):

1. Manual overrides (`source: "manual"`, committed) — highest priority
2. Reconciliation exports (`source: "reconciliation"`, committed)
3. Imported links (`source: "import"`, committed)
4. Draft links (`committed_at: null`) — skipped

**Write paths**:
- **Reconciliation export**: currently blocked. Candidate search and operator decisions are stored separately; owned, verified export to the sidecar is not yet implemented
- **Fixed-row save**: ID and row-key changes affect only their keys, and a saved non-blank ID with no link gets one; untouched links and their metadata remain as stored
- **Administrative materialized rebuild**: the default adds links only at absent keys; an explicit replacement request rebuilds manual links from saved non-blank IDs and removes stale manual links. A generated manual link can replace another source at the same key because the sidecar stores one link per key
- **Direct API**: `PUT /projects/{project}/mapping/{entity}/{key}` for manual link creation
- **CSV import/export**: bulk operations via `POST .../mapping/import` and `GET .../mapping/export`

**Validation at load time**:
- Each entity mapping's `public_id` must match the entity's `public_id` in `shapeshifter.yml`
- `local_key` must be a business key, not `system_id` or `public_id`

**Python models**: `src/reconciliation/mapping_model.py` (Pydantic v2: `MappingCatalog`, `EntityMapping`, `Link`, `LinkSource`)

### Reconciliation Decision Catalog

The separate `shapeshifter.reconciliation.yml` catalog uses version `3.0`. Matching considers all normalized target rows, identifies each by the ordered business key (`keys` or the sidecar's `local_key`), and does not automatically accept a candidate. The catalog holds specifications, decisions, and notes: it keeps an entry for a row only when the row has a decision or notes, and a row with cached candidates and no entry is shown as `proposed`. Candidates are cached as one Feather file per specification in `<project>/.cache/candidates/`; if a file is missing or unreadable, running matching again restores candidates for rows without a decision; accepted, rejected, and local-only rows stay without candidates until their decision is removed and matching is run again. Equal search labels remain distinct; missing or duplicate keys and unjoinable search-source rows produce errors rather than guessed links. Accepted, rejected, and local-only operator decisions survive matching reruns. Loading an old-format catalog ignores its decisions with a warning and leaves the file unchanged; malformed and unknown future versions fail explicitly. The mapping sidecar retains its independent version `2.0` and is not modified by matching or decision edits.

**Related proposal**: `docs/proposals/done/RECONCILIATION_PERSISTENCE_CONSOLIDATION.md`

---

## Cross-Cutting Concerns

### Layer boundary and environment variable resolution

The three-layer boundary (API → Mapper → Core) is the central architectural constraint. API models always carry raw `${ENV_VARS}` and `@directives`. Mappers are the only code that calls `resolve_config_env_vars()`. Core models always receive fully resolved values. Violating this boundary causes silent credential leaks in API responses or unresolved placeholders reaching the pipeline.

### Three-tier identity system

All FK relationships use local `system_id` values (sequential integers assigned during pipeline processing), not external IDs. `keys` are business keys for deduplication. `public_id` is the target schema column name and also carries mapped external IDs after reconciliation. Child FK column name = parent's `public_id`; FK values = parent's `system_id` values.

### Provider-scope business-key contract

A SEAD Change Request run resolves the authorized saved project's provider-schema pair to a provider scope (`provider://<provider-code>/<provider-schema>`). Before any identity work, the backend adapter registers the project's ordered `keys` list for the entity types in that run's resolve request with SIMS (`POST /identity/scope-contracts`). SIMS stores one contract per scope and entity type, returns `existing` for an exact ordered match, and returns HTTP 409 for a different key list or order without writing. A rejected registration stops the batch before any resolve request, and every planned row is blocked with the registration error. Entity types the run does not resolve, such as the fixed `data_provider` row or derived child entities, are not declared, so their keys cannot block identity work.

Project saves do not lock `keys` or compare them with other projects on disk. SIMS is the single enforcement point for a provider scope's ordered key contract, so a project edit no longer depends on unrelated local files. Delivery-key value validation still runs on the transformed tables before any SIMS call.

### Caching

The backend uses a three-tier in-process cache for entity previews: TTL (300 s), project file modification time, and xxhash of entity configuration. Cache is invalidated on entity edit, project save, or TTL expiry. Because the cache is in-process, the backend must run with a single Uvicorn worker.

### Logging

Loguru is used throughout. All modules import `from loguru import logger`. The backend configures log file rotation (10 MB), retention (30 days), and compression at startup via `Settings`. Correlation IDs (set by `CorrelationMiddleware` from the `X-Correlation-ID` request header or generated as a UUID prefix) are propagated via a `ContextVar` so all log messages for a single request share the same ID.

### Error handling

Domain exceptions in `backend/app/exceptions.py` carry a human-readable message, contextual tips (`error_tips.py`), and a `recoverable` flag. The exception hierarchy (`DomainException → DataIntegrityError / DependencyError / ValidationError / ResourceError`) is mapped to HTTP status codes at the API boundary. Core exceptions flow upward and are caught at the service or router level. The frontend receives structured JSON error responses for consistent display.

### Authentication and authorization

Nginx authenticates users and forwards a verified identity in `X-Authenticated-User` when trusted-proxy authentication is enabled. FastAPI rejects protected requests without that identity and binds sessions to it. Resource-level authorization is implemented for project and project-child resources, shared data sources, sessions, and operations through resource records, grants, and deployment roles; each route's requirement is recorded in [AUTHORIZATION_ROUTE_INVENTORY.md](AUTHORIZATION_ROUTE_INVENTORY.md) and the implemented policy is described in [AUTHORIZATION.md](AUTHORIZATION.md). Ingester capability authorization remains proposed work. Direct backend access must be restricted to the nginx host.

### Security

- YAML is parsed with safe loaders (no arbitrary code execution).
- Database credentials are resolved from environment variables at the mapper boundary; they are never logged or included in API responses.
- PostgreSQL passwords use `.pgpass` rather than environment variables where possible.
- CORS uses an explicit origin allowlist (`ALLOWED_ORIGINS`); the default does not trust remote wildcard domains. Configure deployed frontend origins explicitly and leave `ALLOWED_ORIGIN_REGEX` unset unless a controlled wildcard is required.
- File uploads are accepted up to 100 MB (multipart limit).

### Asynchronous execution

Data loaders are async (database I/O). Backend services mix sync and async; check signatures before adding `await`. Tests use `@pytest.mark.asyncio`. The JVM (for UCanAccess MS Access support) is initialized once at startup; JPype does not allow JVM restart.

---

## Constraints and Assumptions

- **Single Uvicorn worker**: mandatory while ApplicationState, the preview cache, and link-experiment dialog contexts are in-process singletons. Multiple workers require shared external state (Redis or database) first.
- **No built-in TLS**: TLS termination is expected upstream.
- **No real-time collaboration**: projects are not locked on open; concurrent edits by multiple users on the same project will produce last-write-wins behavior.
- **Memory-bound processing**: all entity DataFrames are loaded into memory. Very large source datasets may exhaust available RAM.
- **Java required at runtime**: MS Access support requires `default-jre-headless` (included in the production Docker image).
- **File system access**: the backend requires read/write access to `PROJECTS_DIR`, `BACKUPS_DIR`, `OUTPUT_DIR`, and `LOG_DIR`.

---

## Design Decisions and Tradeoffs

### Mapper-only resolution of directives and environment variables

**Rationale:** Prevents environment variables from leaking into API responses or persisted YAML.

**Tradeoff:** All API-to-Core paths must go through the mapper; skipping it is a silent bug.

### In-memory `ApplicationState`

**Rationale:** Simple, with no external dependencies.

**Tradeoff:** Imposes a single-worker constraint; state is lost on restart.

### YAML as sole project store

**Rationale:** Human-readable, version-control-friendly, and requires no database.

**Tradeoff:** No concurrent write safety; large projects can be slow to parse.

### Registry pattern for loaders, validators, and dispatchers

**Rationale:** Enables runtime extensibility without modifying the orchestrator.

**Tradeoff:** Registration must happen at import time; missed imports cause silent omissions.

### `system_id` as the universal FK value

**Rationale:** Provides a stable local key unaffected by source-system IDs.

**Tradeoff:** External IDs must be mapped separately via `public_id` and reconciliation.

### Single container for frontend and backend

**Rationale:** Simplifies deployment and avoids a separate static asset server.

**Tradeoff:** Frontend rebuild is required to change any Vite build-time variable.

### Merged entity sparse FK columns

**Rationale:** Gives downstream consumers typed paths to each branch without synthetic keys.

**Tradeoff:** Sparse `pd.NA` columns appear in all merged rows for branches that do not apply.


---

## Known Limitations and Technical Debt

- **Concurrent write protection is only partial**: entity saves and the YAML tab refuse to overwrite a newer change. Metadata and data source saves do not check, so the last of two saves wins.
- **No streaming or incremental processing**: the full entity DataFrame is materialized in memory before any downstream step runs.
- **Sample data validation reads a limited number of rows**: run the complete mode, which is the default, when you need full-data checks.
- **No automated cleanup of output and backup directories**: these grow until operators prune them manually.
- **Remote CORS origins require deployment configuration**: set `SHAPE_SHIFTER_ALLOWED_ORIGINS` for a deployed frontend and do not enable broad wildcard patterns.
- **FK suggestions are disabled by default** (`SHAPE_SHIFTER_ENABLE_FK_SUGGESTIONS=false`): enable this only when you want the suggestion service to run.

---

## Related Documents

- [CONFIGURATION_GUIDE.md](CONFIGURATION_GUIDE.md) — complete YAML project configuration reference
- [DEVELOPMENT.md](DEVELOPMENT.md) — local setup, contributor workflow, and common commands
- [TESTING.md](TESTING.md) — test strategy, levels, and repository-specific testing guidance
- [OPERATIONS.md](OPERATIONS.md) — environments, deployment, CI/CD, rollback, and observability
- [DIAGRAMS.md](DIAGRAMS.md) — component architecture, sequence diagrams (project load, preview, validation, execution, save), state diagrams (entity editing, cache, validation result), and other visual design artifacts
- [USER_GUIDE.md](USER_GUIDE.md) — end-user documentation for the editor UI
- API reference: `http://localhost:8012/api/v1/docs` (Swagger) or `/api/v1/redoc` when running locally
