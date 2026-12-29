# SEAD Change Request Diagrams

This document gives a high-level view of the core runtime flow in the `sead_change_request` ingester.

The diagrams follow the current implementation in `ingester.py`, `preparation.py`, and `artifact_writer.py`:

- `validate_tables()` and `ingest_tables()` are the public table entry points; they copy and sanitize the supplied frames before reusing the bundle workflow
- the public `validate()` and `ingest()` methods reject the retired file input before any preparation
- the private `_validate_bundle()` and `_ingest_bundle()` methods reuse the same preparation path for an already prepared `SourceTableBundle`
- the preparation path ends after identity resolution, PK/FK target projection, package assembly, and direct-FK and tracked-row diagnostics
- Validate and Dispatch share the post-preparation checks: preconditions, target collision checks, and in-memory deploy rendering
- Project Validate reads live SIMS capabilities but sends other identity operations to a local stand-in; it does not create or reject a Binding Set, call `nextval`, reserve a folder, or write files
- Dispatch uses live SIMS for identity operations, stages the complete bundle, confirms a proposed Binding Set, optionally associates the change request name, and then publishes the bundle

## Public Table Input Flow

This sequence shows how normalized tables reach the shared workflow.

```mermaid
sequenceDiagram
    autonumber
    actor Caller
    participant Ingester as SeadChangeRequestIngester
    participant Adapter as Input resolution adapter
    participant Bundle as _validate_bundle() or _ingest_bundle()

    Caller->>Ingester: validate_tables(tables, source_name) or ingest_tables(tables, source_name, validate_first)
    Ingester->>Adapter: _build_source_bundle(tables, source_name)
    note over Adapter: copy each DataFrame,<br/>sanitize caller-visible column labels,<br/>keep entity names, values, dtypes, and timezones
    alt Invalid mapping
        Adapter-->>Ingester: SourceBundleError
        Ingester-->>Caller: structured ValidationResult or IngestionResult failure
    else Bundle built
        Adapter-->>Ingester: SourceTableBundle
        Ingester->>Bundle: validate or ingest
        Bundle-->>Caller: ValidationResult or IngestionResult
    end
```

## Retired File Input Flow

This sequence shows the only behavior available through the public protocol methods.

```mermaid
sequenceDiagram
    autonumber
    actor Caller
    participant Ingester as SeadChangeRequestIngester
    participant Result as ValidationResult or IngestionResult

    Caller->>Ingester: validate(source) or ingest(source, validate_first)
    note over Ingester: no source read, project load, SIMS call,<br/>target check, or bundle write
    Ingester->>Result: structured input failure
    Result-->>Caller: is_valid=false or success=false
```

A `Path` or `str` also fails inside the source resolver before `config.extra` is read, so a
path-shaped source cannot select `source_bundle` or `tables`.

## Shared Preparation Flow

This sequence shows the common path reused by the table methods and the private bundle methods.

```mermaid
sequenceDiagram
    autonumber
    actor Caller
    participant Ingester as SeadChangeRequestIngester
    participant Inputs as Input resolution
    participant Planning as Table planning
    participant Prep as prepare_change_request()
    participant Known as Known required values
    participant Capabilities as Capability preflight
    participant Orch as Identity orchestration
    participant Resolve as Identity resolution
    participant Staging as Pending deployment
    participant Project as PK/FK target projection
    participant Package as Package builder
    participant Checks as Direct-FK and tracked-row checks

    Caller->>Ingester: validate_tables(tables) or _validate_bundle(bundle) or _ingest_bundle(bundle)
    Ingester->>Inputs: resolve_inputs(config, bundle)
    Inputs-->>Ingester: ResolvedInputs
    Ingester->>Planning: plan_bundle(bundle, target_model.entities)
    Planning-->>Ingester: PlannedBundle
    Ingester->>Prep: prepare_change_request(inputs, planned)
    Prep->>Known: known_required_value_diagnostics(...) and tracked_model_diagnostics(...)
    Known-->>Prep: diagnostics

    alt A required value is known to be missing
        Prep-->>Ingester: PreparationResult (stopped_before_sims, no SIMS call)
    else Required values are present
        Prep->>Capabilities: preflight_capabilities(...)
        Capabilities-->>Prep: CapabilityPreflightResult

        alt Capability preflight has blockers
            Note right of Prep: No identity orchestration run.<br/>The blockers fail the run later.
        else Capability preflight passed
            Prep->>Orch: orchestrate_identity_assignments(...)
            Orch-->>Prep: assignments, Binding Set UUID and state
            Note over Orch: proposed and confirmed sets both supply usable IDs;<br/>other states block the rows they assigned.
        end

        Prep->>Resolve: resolve_planned_tables(...)
        Resolve-->>Prep: IdentityResolutionResult
        opt inline_staging
            Prep->>Staging: collect_pending_deployment(...)
            Staging-->>Prep: PendingDeploymentMap
        end
        Prep->>Project: project_target_ids(...)
        Project-->>Prep: TargetProjectionResult
        Prep->>Package: build_change_request_package(...) or build_staging_package(...)
        Package-->>Prep: ChangeRequestPackage
        Prep->>Checks: validate_direct_foreign_keys(...) and tracked_row_diagnostics(...)
        Checks-->>Prep: diagnostics

        opt An exception occurs after SIMS returned a proposed set
            Prep->>Orch: reject_binding_set(binding_set_uuid) once
            Note right of Prep: Dispatch only, when live SIMS<br/>returned a proposed set.<br/>The reject outcome is added as a note<br/>on the re-raised exception.
        end

        Prep-->>Ingester: PreparationResult
    end
```

## Validate Flow

This sequence shows how the backend project Validate path turns its stand-in-backed preparation result into a `ValidationResult`.

```mermaid
sequenceDiagram
    autonumber
    actor Caller
    participant Ingester as SeadChangeRequestIngester
    participant Prep as Shared preparation flow
    participant Checks as Shared package checks
    participant SIMS as Live SIMS capabilities
    participant StandIn as Local SIMS stand-in
    participant Result as ValidationResult

    Caller->>Ingester: validate_tables(tables) or _validate_bundle(bundle)
    Ingester->>Prep: _prepare_change_request(bundle)
    opt Planned identity work requires SIMS operations
        Prep->>SIMS: Read /identity/capabilities
        SIMS-->>Prep: Entity capabilities
        opt Capability preflight passes
            Prep->>StandIn: Register contracts and resolve rows locally
            StandIn-->>Prep: Placeholder IDs and simulated Binding Set
        end
    end
    Prep-->>Ingester: PreparationResult

    alt Input resolution fails
        Ingester-->>Caller: invalid result from InputResolutionError
    else Preparation raises an unexpected exception
        Ingester-->>Caller: invalid result from exception diagnostics and notes
    else Preparation returns
        Ingester->>Result: build_validation_result(preparation)
        opt Validation is still valid
            Ingester->>Checks: _run_package_checks(preparation)
            Checks-->>Ingester: PackageCheckOutcome
            alt Preconditions, collision checks, or deploy rendering fail or raise
                Ingester->>Result: add check diagnostics and mark invalid
            end
        end
        Note right of Ingester: is_valid is true only when errors is empty.<br/>Validate sends no identity-changing request to SIMS,<br/>calls no nextval, and writes no files.
        Result-->>Caller: ValidationResult
    end
```

## Ingest Flow

This sequence shows the Dispatch path from input resolution through bundle publication.

```mermaid
sequenceDiagram
    autonumber
    actor Caller
    participant Ingester as SeadChangeRequestIngester
    participant Prep as Shared preparation flow
    participant Checks as Shared package checks
    participant Files as Bundle writer
    participant SIMS as SIMS client

    Caller->>Ingester: ingest_tables(tables, validate_first) or _ingest_bundle(bundle, validate_first)
    Ingester->>Ingester: resolve inputs
    alt Input resolution fails
        Ingester-->>Caller: Failed IngestionResult
    else Inputs resolved
        Ingester->>Files: reserve_run_folder(output_folder, run_id)
        alt Run folder collision
            Ingester-->>Caller: Failed IngestionResult
        else Folder reserved
            Ingester->>Prep: _prepare_resolved_inputs(inputs)
            Prep-->>Ingester: PreparationResult
            alt validate_first is true and validation failed
                Ingester->>Ingester: _fail_before_confirmation(preparation)
                Ingester-->>Caller: Failed IngestionResult
            else Validation passed or was skipped
                Ingester->>Checks: _run_package_checks(preparation)
                Checks-->>Ingester: PackageCheckOutcome
                alt Preconditions, collision checks, or deploy rendering fail
                    Ingester->>Ingester: _fail_before_confirmation(preparation)
                    Ingester-->>Caller: Failed IngestionResult
                else Package checks pass
                    Ingester->>Files: write_artifact_bundle(run_folder, ...)
                    Files-->>Ingester: StagedArtifactBundle in a temporary directory
                    opt Binding Set is proposed and this is not a dry run
                        Ingester->>SIMS: confirm_binding_set(binding_set_uuid)
                        alt Confirmation failed or returned another state
                            Ingester->>Ingester: _fail_before_confirmation(preparation)
                            Ingester-->>Caller: Failed IngestionResult
                        else Confirmed
                            SIMS-->>Ingester: confirmed
                        end
                    end
                    opt Binding Set is confirmed and change_request_name is set
                        Ingester->>SIMS: associate_change_request(binding_set_uuid, change_request_name)
                        alt Association failed
                            Ingester->>Ingester: _fail_after_confirmation(preparation)
                            Ingester-->>Caller: Failed IngestionResult
                        else Associated
                            SIMS-->>Ingester: association recorded
                        end
                    end
                    Ingester->>Files: staged.publish()
                    alt Publication failed
                        Ingester->>Ingester: _fail_after_confirmation(preparation)
                        Ingester-->>Caller: Failed IngestionResult
                    else Published
                        Files-->>Ingester: published bundle directory
                        Ingester-->>Caller: Successful IngestionResult
                    end
                end
            end
        end
    end

    Note over Ingester,SIMS: _fail_before_confirmation rejects a proposed Binding Set once<br/>(except in a dry run) and reports the reject outcome.<br/>_fail_after_confirmation never rejects the set.<br/>Every failed run removes its reserved run folder and reports cleanup errors in error_details.<br/>In a dry run, unexpected exceptions remove the reserved run folder and are re-raised.
```

## Deploy Rendering Rules

`inline_insert`, `copy_csv`, and `inline_staging` render the same prepared values:

- a `date` target renders the normalized calendar date only
- a timezone-naive timestamp target keeps the normalized calendar and clock fields and drops timezone metadata without conversion
- an explicitly timezone-aware target type fails with `ValueError` before the bundle writer runs

A deploy file runs in one transaction. The checks and records come after the writes they cover:

```mermaid
flowchart TD
    Begin[BEGIN] --> Writes["Inserts, and updates of existing rows<br/>(each update fails if it matches no row)"]
    Writes --> References[Check written references]
    References --> Records[Record tracked rows]
    Records --> Commit[COMMIT]
    Writes -. error .-> Rollback[Nothing is written]
    References -. missing row .-> Rollback
    Records -. row not recorded .-> Rollback
```

`inline_staging` refuses runs that update existing rows. It checks references against the staged rows after inserting them into the target tables.
