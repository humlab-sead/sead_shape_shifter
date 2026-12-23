# Add A Dry Run For Change Request Creation

## Status

- **Implemented** (approved and implemented 2026-12-20; deployed).
- Scope: the SEAD change request ingester, its project service and route, and the ingester form
- Goal: create a complete Change Request for inspection, and see what Shape Shifter would have asked SIMS, without contacting SIMS
- Implementation: [task plan](CHANGE_REQUEST_DRY_RUN_TASK_PLAN.md)
- Validation: `make lint` passed at deployment and again on 2026-12-21.

## Summary

Add a **Dry run** button that runs the normal Change Request workflow with a local stand-in for SIMS. The stand-in records every request and answers with placeholder IDs. The requests and the generated files are saved in the project folder under `output/dry-runs/<timestamp>/`. The change is limited to Shape Shifter.

## Problem

There is no way to see the Change Request a project would produce without creating identities in SIMS.

- **Dispatch** asks SIMS to resolve and bind the rows. This allocates IDs, creates a Binding Set, and registers the business keys for the provider scope.
- **Validate** uses the same preparation step, so it sends the same requests once the project passes the earlier checks.
- A project cannot get past the capability check until its entity types are enabled in SIMS. Until then, its Change Request cannot be inspected at all.

## Scope

- A stand-in for the SIMS service, used only for dry runs.
- A dry-run route and button.
- Saved request files and Change Request files for each dry run.

## Non-Goals

- Changes to SIMS or the Authority Service.
- Predicting what SIMS would answer.
- Changing Dispatch.
- Changing Validate. It will use the stand-in in a separate change afterwards; see [issue #1029](https://github.com/humlab-sead/sead_shape_shifter/issues/1029).
- Browsing, downloading or cleaning up dry runs in the application.

## Proposed Design

### Stand-in for SIMS

The dry run keeps the real `SeadChangeRequestSimsAdapter` and `SimsClient`. It replaces only the HTTP transport, the part of `httpx` that sends a request over the network, with one that answers inside the process. `SimsClient` gets an optional transport argument for this. The log therefore holds the actual request bodies, including how the client leaves out optional fields.

The stand-in records the method, path, body and answer of each request. It does not record headers, because they can hold the SIMS token. Each dry run has its own stand-in. A request it does not know stops the run with an error.

| Request | Answer |
|---|---|
| Read capabilities | Every entity type in the target model allows `allocate_new` and `bind_existing`, and `shared_identity_requests` is true |
| Register business keys | Accepted |
| Resolve a new row | Outcome `new`, with the next placeholder ID and a placeholder UUID |
| Resolve a row with an approved existing ID | That same ID |
| Resolve a row that shares another row's identity | The other row's placeholders |
| Binding Set state | `confirmed`, so the workflow continues to the end |
| Link the Change Request name to the Binding Set | Accepted |

### Placeholder IDs

Placeholders count down from `-1000000001`. They fit a 32-bit integer column and cannot be confused with values such as `-1` in source data. Nulls would not work: child rows need a parent ID to refer to, and required columns must have a value.

### SEAD checks

The dry run reads SEAD for the same checks as a real run, through a small wrapper around the existing checker:

- A lookup with only real values goes to SEAD.
- A lookup that contains a placeholder is not sent. The wrapper answers "not found" so the run continues, and the result reports the check as skipped. Sending it would look like a passed check on an ID that SIMS has not assigned.
- If an entity takes its ID from a SEAD database sequence, the wrapper returns the next placeholder from the same counter and does not call `nextval`. No current target model has such an entity.

### Saved files

```text
<project folder>/output/dry-runs/<timestamp>/
  sims-requests.json     every request in order, with the stand-in's answer
  identities.csv         one row per requested identity
  <run folder>/          the normal Change Request files
```

`identities.csv` has the entity, business key, returned ID and kind: `new`, `existing` or `shared`. It is the readable version of what a real run would have put in the Binding Set.

The project service finds the project folder from the authorized project, not from request data. It creates a new timestamp folder for each attempt and adds a number if the name is taken. A dry run does not need or use `INGEST_OUTPUT_DIR`.

The ingester gets this folder as its output folder, and creates and cleans up its own run folder inside it as it does today. If a dry run fails after a request was recorded, the two request files are kept and the failure response includes the folder path. If it fails earlier, the empty folder is removed.

### Protection against deployment

Placeholder IDs must never reach SEAD. In a dry run:

- The deploy SQL raises an error as the first statement after `BEGIN`. PostgreSQL then rejects the rest of the transaction, including sequence changes.
- The response does not contain the deploy artifact. Its `statements` list could otherwise be run one by one, without the error at the start.
- `manifest.json` contains `"dry_run": true`.

### Route and button

- Add `POST /ingesters/sead_change_request/from-project/dry-run`. It takes the same request and needs the same permission as ingest.
- Add a **Dry run** button beside Validate and Dispatch.
- The result shows the folder path and **Simulated new identities** per entity. It does not show the deployment instructions.
- The result states that SIMS was not contacted and lists what was not checked: whether the entity types are enabled, whether SIMS accepts the registered business keys, whether an identity already exists, whether the batch is accepted, and whether the Binding Set needs confirmation. It also gives the number of skipped SEAD checks per SEAD table.

Opening the files needs access to the project folder on the server. A download button can follow later.

## Alternatives Considered

| Alternative | Why not |
|---|---|
| Replace the adapter or `SimsClient` instead of the HTTP transport | The saved requests would be a reconstruction, not what is sent |
| Add a dry-run mode to SIMS | Could predict reused IDs and conflicts, but needs changes in two services |
| Save only the requests | Simpler, but does not show the Change Request |
| Put the SQL in a separate preview file and make the deploy file only raise an error | Adds a second file layout, and the preview would need the same error at its start to be safe |

## Risks And Tradeoffs

- **A successful dry run does not guarantee a successful real run.** SIMS may reuse an earlier ID, reject the keys or the batch, have the entity type turned off, or wait for confirmation.
- **Every row without an approved ID appears as new,** including rows that SIMS already knows from an earlier delivery.
- **Dry runs accumulate** until someone deletes them. Copying a project also copies its `output` folder.

## Testing And Validation

- Run a project with new, existing, shared and child rows, with network access to SIMS blocked.
- Compare request bodies from a dry run and a normal run when both get the same scripted answers. Test the stand-in's own answers separately.
- Add a test-only entity that takes its ID from a database sequence, so the path that would call `nextval` is exercised.
- Run the deploy file from each of the three deploy strategies against a test database. Confirm that no rows and no sequence values change.

## Acceptance Criteria

- `P-AC-1` A dry run makes no network request to SIMS, writes nothing to SEAD and does not call `nextval`.
- `P-AC-2` Given the same input, run ID and SIMS answers, the paths and bodies in `sims-requests.json` equal those a normal run sends. The file contains no headers. An unknown request stops the dry run.
- `P-AC-3` New rows and sequence-backed rows get unique placeholder IDs from one counter, and child rows refer to their parent's placeholder. Rows with an approved existing ID keep it.
- `P-AC-4` `identities.csv` has one row for each identity in the resolve request, with entity, business key, returned ID and kind.
- `P-AC-5` Each dry run saves its files in its own folder under `output/dry-runs/` in the authorized project's folder, also when two start in the same second and when `INGEST_OUTPUT_DIR` is not set. A failed run that recorded a request keeps the request files and returns the folder path.
- `P-AC-6` For every deploy strategy, running the deploy file from a dry run fails without changing rows or sequences, and the response contains no SQL statements.
- `P-AC-7` A project whose entity types are not enabled in SIMS, including one with grouped rows, can complete a dry run if its other checks pass.
- `P-AC-8` The result shows the folder path and the simulated new identities per entity, states that SIMS was not contacted, and lists the SIMS checks that were not made.
- `P-AC-9` Validate and Dispatch behave as before.
- `P-AC-10` No SEAD lookup contains a placeholder ID. Lookups with only real values still run, and the result reports the skipped ones.

## Final Recommendation

Build the dry run with a stand-in at the HTTP transport level. It reuses the existing workflow, needs no SIMS change, and shows both the requests and the resulting Change Request.
