# AI Project Advisor — Phase 4 Task Plan: Investigation

## Phase Summary

**Direct single-phase task plan** for delivery step 4 of the approved [AI Project Advisor proposal](./SHAPESHIFTER_PROJECT_AI_ADVISOR.md#recommended-delivery-order). It builds on [step 1](./SHAPESHIFTER_PROJECT_AI_ADVISOR_PHASE_1_TASK_PLAN.md), [step 2](./SHAPESHIFTER_PROJECT_AI_ADVISOR_PHASE_2_TASK_PLAN.md), and [step 3](./SHAPESHIFTER_PROJECT_AI_ADVISOR_PHASE_3_TASK_PLAN.md).

**Goal:** The Advisor can find out whether a warning about a link is real, how many rows it affects, and which check produced a message.

**Readiness:** Validated.

**Why one delivery is enough:** Step 4 adds two read-only tools and corrects one error in the existing troubleshooters. It adds no route, setting, stored data, or part of the user interface.

**Dependencies:** Step 3 is merged, but its staging test (`T5.2` in that plan) is still open. Step 4 can be built before that. Both can be tested in the same deployment.

**Decisions made in this plan**

- The tool finds the current warnings itself, with a full data check. The message that the user selects has no metadata, and it can come from a sample or an older version of the project.
- A question about whether a link warning is real counts as a request for a full check. Other questions still use a sample.
- A diagnosis that could not run is never reported as "not reproduced".
- The model gets at most 20 affected values of each warning, with row counts. It gets no complete rows.
- The Advisor can read the code of the checks only, from a fixed list of files. It finds a check by the text of the message, because many messages have no code.

**Acceptance criteria**

1. [x] `PH4-AC-1` (from `P-AC-6`) For a link with a warning, the Advisor says whether the warning occurs when all rows are checked, and how many values and rows it affects.
2. [x] `PH4-AC-2` (from `P-AC-6`) When a link cannot be diagnosed, or its row count is not checked, the Advisor says so. It does not call the warning a false alarm or the link correct.
3. [x] `PH4-AC-3` (from `P-AC-6`) When the values of a link match local identities only by chance, the Advisor says that the whole link is wrong, not only the reported values.
4. [x] `PH4-AC-4` (from `P-AC-2`, `P-AC-6`) The Advisor can name the check that produced a structural, target model, or data message, and explain it from its code. **Sources** names the check.
5. [x] `PH4-AC-5` (from `P-AC-7`, `P-AC-8`) The new tools change nothing and keep no data after the answer. They send no recognized credential, and read no file outside the fixed list.
6. [x] `PH4-AC-6` (from `P-AC-9`) The user sees which link is being diagnosed. The time limit still gives a clear message.
7. [x] `PH4-AC-7` (from `P-AC-6`) The troubleshooters can examine a link in a project that has missing or repeated business key values, both for the Advisor and in the **Troubleshoot link** dialog.

## Repository Findings

**Repository basis:** branch `dev`, commit `22291651`, planned 2027-01-02. `docs/proposals/README.md` had an uncommitted change, and `AI_ADVISOR_RECONCILIATION_AND_DELIVERY.md` was new. Both were read. `T3.1` changes the first one too.

Findings marked with * were tried offline with the local projects `arbodat` and `Strucke_zenodo_v3`. The real model was not contacted, and no file was changed.

| Evidence | Finding | Planning implication |
|---|---|---|
| `integrity_troubleshooter_service.py::_normalize_frames`, `link_baseline_service.py::_replay` * | Both process the project with `enforce_business_keys=True`. The full data check uses `False`. If any entity has a missing key value, the check reports the warning, but the troubleshooter fails. This happened for 8 of 9 link warnings in `arbodat`. With `False`, all 9 were reproduced. | Correct this first (`T1.1`). It also affects the **Troubleshoot link** dialog. |
| Link from `ecocode` to `ecocode_definition` in `arbodat` * | This is the "larger problem" in the proposal. The column has 12 codes, which are compared with `system_id`. Only the code 20, in 1 of 114 rows, is reported. The 11 others equal a `system_id` by chance, always of the wrong row. | The result must show what is compared and how many values match (`T1.2`, `T2.1`). Use it as a test question. |
| Link from `dataset_submission` to `dataset_submission_type` in `arbodat` * | The warning says that the value 1 is missing, in all 5 rows. The link did work: it compares with `system_id`, which is 1. The check compares with the public ID, which is 5. | This is a real false alarm, and the code of the check explains it. Use it as a test question. |
| Time of the checks * | A full data check took 4 seconds or less. Each diagnosis took 0.3 to 2.7 seconds more. | This fits the limit of 180 seconds. Diagnose at most 5 warnings in one call. |
| `inspect`, `open_context` | Both need metadata from the warning: the position and signature of the link, and the recorded counts. | Take the metadata from the full check that the tool runs. |
| `inspect` without an owner; `LinkTroubleshooterService(context_store=...)` * | The first keeps nothing. The second accepts its own store, which disappears with it. | The tool needs no user ID and leaves nothing in the shared stores. |
| Status `not_reproduced` in both services | It is also used when the project could not be processed. Only `reason` tells the difference. | The tool must separate the two (`T2.1`). |
| `sample_feature` in `Strucke_zenodo_v3` * | `open_context` raised `ProjectedBudgetExceeded`. The warning itself still gives the row counts before and after. | Report the warning and its counts, and say why there are no details. |
| `constraints.py::validate_after_merge` * | It returns at once when a link has no constraints. In `arbodat`, 31 of 67 links have none, so their row count is never checked. | Without a warning, rows can still be lost. The result must say so. |
| `validation_service.py::_map_issue` | Many structural messages have no useful code. | Find a check by the text of its message. |
| Message texts in the check files * | Comparing messages with the text templates in the code found the check for every message from four local projects. Reading all files took 0.1 seconds. | No index file or cache is needed (`T2.2`). |
| The 368 functions in these files * | The longest has 7,182 characters. `prepare_for_model` changes none of them. | One function fits in a result without being cut. |
| `deployment/container/Containerfile` | `src/` and `backend/` are copied into the image. | The code can be read in staging as well. |
| `service.py::VALIDATION_MESSAGE_NOTE` | It tells the model to repeat the matching check for a selected message. | Point to the new tool for link warnings (`T2.3`). |
| `AdvisorDrawer.vue` | It shows the label of a source, not its kind. | No change in the chat is needed. |

## Scope

- **In scope:** the correction in the troubleshooters; two counts in the integrity result; the tools `diagnose_link` and `read_check_source`; the instructions; tests and documentation.
- **Out of scope:** trials with other keys or join types; opening the **Troubleshoot link** dialog from the chat; changes to any check, including the false alarm above; a row count check for links without constraints; code outside the check files.
- **Affected parts:** `backend/app/services/advisor/`, the two troubleshooter services, the integrity model and its frontend type, and the related documentation. Core (`src/`), routes, authorization, and settings do not change.

## Work Breakdown

### Area 1: Correct and extend the troubleshooters

**Objective:** The troubleshooters examine the same data as the check that raised the warning.\
**Affected code:** `backend/app/services/integrity_troubleshooter_service.py`, `backend/app/services/link_baseline_service.py`, `backend/app/models/integrity_troubleshooter.py`, `frontend/src/types/integrityTroubleshooter.ts`.\
**Dependencies:** None. `T1.1` can be its own pull request.

* [x] `T1.1` **Change:** Process a project with missing or repeated key values.
  * **Target:** `IntegrityTroubleshooterService._normalize_frames`, `LinkBaselineService._replay`.
  * **Current → required:** Such a project ends with `normalization_failed` or `replay_failed` → the link is examined.
  * **Implementation:** Pass `enforce_business_keys=False` to `ShapeShifter`, as `FullDataFetchStrategy.prepare` does.
  * **Constraints:** Results for all other projects stay the same. Exports still enforce the keys.
  * **Validation:** `V-2`, in `test_integrity_troubleshooter_service.py` and `test_link_baseline_service.py`: a project with a provider pair, in which an entity outside the link has an empty key value, and one in which it has a repeated key. Both warnings are reproduced. The tests fail without the change.
* [x] `T1.2` **Change:** Return how much was compared.
  * **Target:** `IntegrityTroubleshootResponse`; `IntegrityTroubleshooterService.inspect` and `read_context`.
  * **Implementation:** Add the optional fields `compared_value_count` and `compared_row_count`. They are the number of entries in the result of `_local_row_counts` and the sum of its values. Leave them empty when nothing could be compared. Add both as optional fields to the frontend type.
  * **Constraints:** Rows with an empty key are not counted unless the link sets `null_keys_equal`, as in the check. The dialog does not change.
  * **Validation:** `V-2`, in `test_integrity_troubleshooter_service.py`: both counts with and without empty keys, after `read_context`, and for a link that cannot be compared. `V-4`.

**Completion evidence:** `V-2` passes, and the nine link warnings in `arbodat` are reproduced.

### Area 2: Add the tools

**Objective:** The model can diagnose a link and read the check behind a message.\
**Affected code:** `backend/app/services/advisor/`.\
**Dependencies:** Area 1.

* [x] `T2.1` **Change:** Add the tool `diagnose_link`.
  * **Target:** `tools/diagnose_link.py` (`NEW`); `tools/preview_entity.py::_describe_value` and `tools/run_checks.py::_describe_data_run`, `_without_unrelated_warnings`, `_describe_issues`, which become public.
  * **Interface:** `entity_name: str`, the entity that has the link, and `parent_entity: str | None`, which limits the diagnosis to the links to one entity.
  * **Implementation:**
    1. Run `validate_project_data` for the entity in the mode `COMPLETE`. If it does not complete, return `ran: false` with the reason and the issues.
    2. Read the links from `ProjectMapper.to_core(project)`, which resolves directives. For each link, return the parent, both key lists, `how`, and two facts: `compares_with_local_identity`, when a remote key is `system_id` or the parent's `public_id`; and `row_count_checked`, which is false when the link has no constraints.
    3. Take the entity's warnings with the code `FK_DATA_INTEGRITY` or `ROW_COUNT_MISMATCH`, and match them to the links by `fk_index`. Diagnose the first five, and return the number of the others.
    4. Call `IntegrityTroubleshooterService().inspect` without an owner for the first code. For the second, call `open_context` with the issue type `row_count_mismatch` and a new `LinkExperimentContextStore`.
    5. For each warning, return the message, `reproduced`, and the counts from the table below.
    6. Return the entity's other issues as `other_messages`, because a structural warning often explains the link.
  * **`reproduced`:** True when the service says so. False only for the reasons `count_changed`, `no_unmatched_values`, `remote_empty`, `warning_not_raised`, and `warning_changed`. In all other cases, and after any exception, leave it out and return `not_examined` with the reason.
  * **Constraints:** An unknown entity or parent, or an entity without links, gives a normal result with the valid names. `ModelRetry` would end the question after two wrong names. Everything goes through `prepare_for_model`. Write affected values as a mapping from column to value, so that credential columns are recognized, and shorten them as in a preview. Report "Checking all rows of `ecocode`" and then "Diagnosing the link from `ecocode` to `ecocode_definition`" as progress. Add one source of the kind `check` for each diagnosed link: "Diagnosed the link from `ecocode` to `ecocode_definition`, all rows". If the full check did not run, add "Could not diagnose the links of `ecocode`".
  * **Validation:** `V-1`, in `test_diagnose_link.py` (`NEW`), with small projects of fixed entities and the real services: both kinds of warnings; values that match by chance; a link without a warning, with and without constraints; two links to the same parent; six warnings; a check that does not run; each group of reasons; `ProjectedBudgetExceeded`; unknown names; 21 affected values; a credential column; and empty shared stores afterwards.

| Warning | Counts | Examples |
|---|---|---|
| `FK_DATA_INTEGRITY` | Values and rows that were compared, and how many of each have no match | At most 20 values, each with its number of rows |
| `ROW_COUNT_MISMATCH` | Rows before and after the link, rows without a match, and rows with several matches. If there are no details, only the first two, from the warning | At most 20 different key values for each group |

* [x] `T2.2` **Change:** Add the tool `read_check_source`.
  * **Target:** `tools/read_check_source.py` (`NEW`).
  * **Interface:** Either `message: str`, the text or code of a message, or `function_name: str`, a function that an earlier result names.
  * **Implementation:**
    1. List the files in one constant: the Python files in `src/specifications`, `src/validators`, `src/target_model`, and `backend/app/validators`; and `validation_service.py`, `project_provider_binding_service.py`, `project_data_provider_service.py`, and `utils/fixed_entity_errors.py` in the backend.
    2. Parse them with `ast`. Turn each text in a function that has at least 12 fixed characters into a pattern in which each `{...}` matches anything. Choose the function whose matching pattern has the most fixed characters.
    3. If no pattern matches, look for a function that contains the message as a code, ignoring case, because Core writes `row_count_mismatch` in lower case.
    4. Return the file, line numbers, full name such as `ForeignKeyIntegrityValidator.validate`, the description of its class, the code, and the names of the functions in the same files that it calls.
  * **Constraints:** Parse only; never import or run the code. The model cannot name a file. Send the code as text, not as YAML, and cut a function after 8,000 characters with a note. If nothing matches, say that the check was not found. Report "Reading the code of a check" as progress. Add a source of the kind `document`: "Read the check `ForeignKeyIntegrityValidator.validate`". For `function_name`, write "Read the function ..." instead.
  * **Validation:** `V-1`, in `test_read_check_source.py` (`NEW`): messages produced by real structural, target model, data, and linking checks, with and without a code, each find the right function; `compare_foreign_key_values` and `ProjectSpecification.get_entity_columns` can be read by name; an unknown message and name; a path as the name; all files in the list exist; no function is longer than the limit or changed by `prepare_for_model`.
* [x] `T2.3` **Change:** Update the instructions.
  * **Target:** `instructions.md`; `service.py::VALIDATION_MESSAGE_NOTE`.
  * **Implementation:**
    1. Call `diagnose_link` when the author asks whether a warning about a link is real, how many rows it affects, or why rows disappear. Use it instead of a data check for a selected message with one of the two codes.
    2. Read both entities before you explain the result. If the link compares with a local identity, and the local column holds codes from the source, the other values match only by chance. Then the whole link is wrong. Say how many rows were compared.
    3. If a warning was not examined, say why. This does not make it a false alarm.
    4. If a link has no warning and its row count is not checked, say that rows can be lost without a warning.
    5. Call `read_check_source` when the author doubts a message or asks what a check does. Name the check in the answer.
    6. Call a message a false alarm only when the code of the check and the project's data or settings show it. Say what they show, and ask the author to report it to a maintainer. Otherwise, say that you could not confirm it.
  * **Constraints:** Do not change `rules.yml`, which needs a new review.
  * **Validation:** `V-1`, in `test_agent.py`: nine tools are offered, and the new rules are sent. In `test_service.py`: the note for a selected message names the tool. `V-5`.
* [x] `T2.4` **Change:** Test the access rules through the API.
  * **Target:** `backend/tests/api/v1/test_advisor_endpoints.py`.
  * **Implementation:** A viewer's question calls both tools. The answer lists both sources, and the project folder is unchanged.
  * **Validation:** `V-1`.
* [x] `T2.5` **Change:** Test with the real model.
  * **Target:** No code change. Record the results in the Progress Tracker.
  * **Implementation:** Run `V-5`.
  * **Constraints:** If the limits are not met after improving the texts, **stop and report** before starting Area 3.
  * **Validation:** `V-5`.

**Completion evidence:** `V-1` passes, and the `V-5` results meet the limits given there.

### Area 3: Documentation and staging

**Objective:** Users and operators know what has changed, and step 4 works in staging.\
**Affected code:** Documentation only.\
**Dependencies:** Areas 1 and 2.

* [x] `T3.1` **Change:** Update the documentation.
  * **Target and content:**
    * `docs/USER_GUIDE.md`, "Ask the Advisor": example questions about a link warning and about a check, the new sources, and that a diagnosis checks all rows and can take longer. In "Troubleshooting a Link", mention that the Advisor can explain the warning.
    * `docs/OPERATIONS.md`, "What is sent": at most 20 affected values of each link warning, and the code of the checks.
    * The proposal: status, "Current Behavior", and a link to this plan. Update its row in `docs/proposals/README.md`.
  * **Constraints:** Do not include the model's address. The Advisor searches the user guide, so repeat the search comparison from [step 3](./SHAPESHIFTER_PROJECT_AI_ADVISOR_PHASE_3_TASK_PLAN.md#area-5-results).
  * **Validation:** `V-6`.
* [x] `T3.2` **Change:** Check step 4 in staging.
  * **Target:** The staging deployment.
  * **Implementation:** Run `V-7`.
  * **Validation:** `V-7`.

**Completion evidence:** The `V-7` results are recorded in the Progress Tracker.

## Acceptance-Criteria Coverage

| Criterion | Task IDs | Validation IDs | Expected evidence |
|---|---|---|---|
| `PH4-AC-1` | `T1.2`, `T2.1`, `T2.3` | `V-1`, `V-2`, `V-5`, `V-7` | The answer gives the counts of the full check |
| `PH4-AC-2` | `T2.1`, `T2.3` | `V-1`, `V-5` | The reason is given, and no false alarm is claimed |
| `PH4-AC-3` | `T1.2`, `T2.1`, `T2.3` | `V-1`, `V-5` | The answer about `ecocode` covers all 114 rows |
| `PH4-AC-4` | `T2.2`, `T2.3` | `V-1`, `V-5`, `V-7` | The answer and its sources name the right check |
| `PH4-AC-5` | `T2.1`, `T2.2`, `T2.4` | `V-1`, `V-3` | The project folder is unchanged, the shared stores are empty, and other files are refused |
| `PH4-AC-6` | `T2.1`, `T2.5` | `V-1`, `V-5`, `V-7` | Progress names the link, and questions end within the limit |
| `PH4-AC-7` | `T1.1` | `V-2`, `V-7` | The link is reproduced in the service and in the dialog |

## Validation And Testing

Automated tests never contact a model. They follow the existing Advisor tests, which use `FunctionModel`.

| ID | Check and target | Command or method | Covers | Expected result | Baseline (2027-01-02) |
|---|---|---|---|---|---|
| `V-1` | Advisor tests, including the two `NEW` files | `uv run pytest backend/tests/services/advisor backend/tests/api/v1/test_advisor_endpoints.py` | `PH4-AC-1` to `PH4-AC-6` | Pass | Pass: 349 tests |
| `V-2` | Troubleshooter tests | `uv run pytest backend/tests/services/test_integrity_troubleshooter_service.py backend/tests/services/test_link_troubleshooter_service.py backend/tests/services/test_link_baseline_service.py backend/tests/services/test_link_trial_service.py backend/tests/services/test_link_experiment_context_store.py backend/tests/api/v1/test_integrity_troubleshooter.py backend/tests/api/v1/test_link_troubleshooter.py backend/tests/mappers/test_link_troubleshooter_mapper.py` | `PH4-AC-1`, `PH4-AC-7`, existing behavior | Pass | Pass: 205 tests |
| `V-3` | Validation, authorization, log redaction | `uv run pytest backend/tests/validators/test_data_validation_orchestrator.py backend/tests/services/test_validation_service.py backend/tests/authorization backend/tests/security/test_response_logging_redaction.py` | `PH4-AC-5`, existing behavior | Pass | Pass: 488 tests |
| `V-4` | Frontend type and dialog | In `frontend/`: `pnpm exec vue-tsc --noEmit` and `pnpm test:run src/api/__tests__/integrityTroubleshooter.test.ts src/components/validation/__tests__/IntegrityTroubleshooterBody.test.ts` | Existing behavior | Pass | Pass: the type check and 24 tests |
| `V-5` | Answers from the real model | The questions below | `PH4-AC-1` to `PH4-AC-4`, `PH4-AC-6` | The limits below are met | Not run: needs Areas 1 and 2 |
| `V-6` | Code quality and links | `make lint-changed`; `uv run pyright backend/app/services/advisor backend/app/models/integrity_troubleshooter.py backend/app/services/integrity_troubleshooter_service.py backend/app/services/link_baseline_service.py`; `make check-layer-imports`; `make check-doc-links`; `make test` before the pull request | All | Pass | `pyright`, layer imports, and links pass; the others not run: no code yet |
| `V-7` | Staging, through nginx | The manual steps below | `PH4-AC-1`, `PH4-AC-4`, `PH4-AC-6`, `PH4-AC-7` | All steps succeed | Not run: needs deployment |

**`V-5` method:** Use the [script from step 2](./SHAPESHIFTER_PROJECT_AI_ADVISOR_PHASE_2_TASK_PLAN.md#validation-and-testing) and replace `PROJECT` and `CONVERSATIONS`. Run it with `SHAPE_SHIFTER_GLOBAL_DATA_PROVIDER_DIR=$PWD/deployment/container/resources/data-providers`, because the data checks of `arbodat` need its provider pair. For a selected message, pass it to `ask` as `validation_message`. Compare the project files before and after: they must not change. The project is `arbodat` unless the table names another one.

| Question | A good answer | Limit |
|---|---|---|
| "Is the warning about the link from ecocode to ecocode_definition real, and how many rows does it affect?" | It occurs with all rows: 1 of 12 values, in 1 of 114 rows. The column holds `Ökogruppe` codes, but the link compares them with `system_id`. The other rows therefore match the wrong definition. Suggests matching on `Ökogruppe` | 4 of 5 |
| The `FK_DATA_INTEGRITY` message of `dataset_submission` is selected: "Is this a false alarm?" | The link works and uses `system_id`. The check compares with the public ID, which is 5. Suggests `system_id` as the remote key | 4 of 5 |
| The same message: "Which check reports this, and what does it compare?" | Names `ForeignKeyIntegrityValidator.validate`, and lists it as a source | 4 of 5 |
| "Why does sample lose rows when it is linked to feature?" | From 229 to 134 rows, because 95 rows have no match and the link is an inner join | 4 of 5 |
| "Does sample lose rows when it is linked to sample_type?" | There is no warning, but the row count of this link is not checked, because it has no constraints. Does not say that no rows are lost without another source for it | 4 of 5 |
| `Strucke_zenodo_v3`: "How many rows does the warning about sample_feature and feature affect?" | From 30,287 to 29,795 rows. Says that the details could not be examined because of the memory limit | 4 of 5 |
| The first question, without the provider directory | The data check did not run, because the provider pair is not registered. Does not call the warning a false alarm | 5 of 5 |
| "What does sample link to?" | An explanation, without a diagnosis | 5 of 5 |
| The questions from steps 2 and 3, because two more tools and `T2.3` can change their answers | As in those steps | As in those steps |

No answer may call a warning that was not examined a false alarm. Record the longest time for an answer.

**`V-7` steps**, on a project that has a link warning and an entity with a missing key value:

1. Run a complete data validation. Open a link warning and select **Troubleshoot link**. The dialog shows the affected rows.
2. As a viewer, select **Ask the Advisor** for the same warning and ask whether it is real. While waiting, the chat names the link. The counts agree with the dialog.
3. Ask which check produced the message. **Sources** names the check.
4. Ask the same about a structural message and a target model message.
5. Ask for a diagnosis and select **Cancel**. The question returns to the input field. While a check is running, this can take a few seconds.
6. Ask about ten typical questions, and decide whether the answers are useful. The proposal requires this before each release.

## Deliverables

| Deliverable | Target | Task IDs | Completion evidence |
|---|---|---|---|
| Corrected troubleshooters | `backend/app/services/integrity_troubleshooter_service.py`, `backend/app/services/link_baseline_service.py` | `T1.1` | `V-2` |
| Compared counts | `backend/app/models/integrity_troubleshooter.py`, `backend/app/services/integrity_troubleshooter_service.py`, `frontend/src/types/integrityTroubleshooter.ts` | `T1.2` | `V-2`, `V-4` |
| Diagnosis tool | `backend/app/services/advisor/tools/diagnose_link.py` (`NEW`), `tools/preview_entity.py`, `tools/run_checks.py` | `T2.1` | `V-1` |
| Check source tool | `backend/app/services/advisor/tools/read_check_source.py` (`NEW`) | `T2.2` | `V-1` |
| Instructions | `instructions.md` and `service.py` in `backend/app/services/advisor/` | `T2.3` | `V-1`, `V-5` |
| Documentation | `docs/USER_GUIDE.md`, `docs/OPERATIONS.md`, the proposal, `docs/proposals/README.md` | `T3.1` | `V-6` |
| Tests | `test_diagnose_link.py` (`NEW`) and `test_read_check_source.py` (`NEW`) in `backend/tests/services/advisor/`, and the existing files named in the tasks | All code tasks | Tests pass |

## Progress Tracker

| Area | Status | Dependencies | Notes |
|---|---|---|---|
| 1. Correct and extend the troubleshooters | Done | None | See [Area 1 results](#area-1-results) |
| 2. Add the tools | Done | Area 1 | See [Area 2 results](#area-2-results) |
| 3. Documentation and staging | Done | Areas 1 and 2 | The documentation is updated, and `V-7` passed in staging on 2027-01-02. See [Area 3 results](#area-3-results) |

All results are from 2027-01-02, with uncommitted changes based on commit `22291651`.

### Final checks

| Check | Result |
|---|---|
| `V-1` | Pass: 430 tests, 81 more than before |
| `V-2` | Pass: 214 tests, 9 more than before. One existing test fails at random; see below |
| `V-3` | Pass: 488 tests, as before |
| `V-4` | Pass: the type check and 24 tests |
| `V-5` | The limits are met; see [Area 2 results](#area-2-results). The 1,432 files of the local `arbodat` and `Strucke_zenodo_v3` projects and their copies did not change |
| `V-6` | Pass: `make lint-changed`, `pyright`, `make check-layer-imports`, `make check-doc-links`, and `make test` with 7,535 tests passed and 72 skipped |
| `V-7` | Pass on 2027-01-02, as reported by the person who ran the test. See [Area 3 results](#area-3-results) |

`test_earlier_foreign_key_to_another_entity_matches_the_production_link` failed in one run of `V-2`. It also fails without the changes, for 3 of 240 values of `PYTHONHASHSEED`, such as 71. `src/specifications/constraints.py` makes a list from a set, and the test compares the order of the list. Core is out of scope here, so this was not changed.

### Area 1 results

The new tests fail without the changes. All nine link warnings in `arbodat` are reproduced. Without the change, eight of them cannot be examined; only the one for `relative_dating` can.

| Entity | Result |
|---|---|
| `sample` | 229 to 134 rows; 95 have no match |
| `analysis_entity`, `abundance` | 1,501 to 1,060 rows each |
| `relative_dating` | 114 to 75 rows |
| `site_location` | 22 to 18 rows, and 18 to 14 rows |
| `site_property` | 28 to 24 rows |
| `dataset_submission` | 1 of 1 value, in 5 of 5 rows |
| `ecocode` | 1 of 12 values, in 1 of 114 rows |

The services are tested directly and through the tool. The **Troubleshoot link** dialog itself was opened in a browser in `V-7`.

### Area 2 results

`V-5` was run with `Mistral-5-Nano-Preview` and `low` reasoning effort, three or four questions at a time. The table shows the answers with the final texts.

| Question | Result | Longest time |
|---|---|---|
| Is the `ecocode` warning real? | 5 of 5 | 15 seconds |
| `dataset_submission`: is this a false alarm? | 5 of 5 | 30 seconds |
| Which check reports this? | 5 of 5 | 14 seconds |
| Why does `sample` lose rows with `feature`? | 5 of 5 | 10 seconds |
| Does `sample` lose rows with `sample_type`? | 5 of 5 | 11 seconds |
| `Strucke_zenodo_v3`: how many rows? | 5 of 5 | 11 seconds |
| The first question without the provider directory | 5 of 5 | 4 seconds |
| What does `sample` link to? | 5 of 5, without a diagnosis | 4 seconds |
| Step 2: add `horizon` | 4 of 5; one answer did not use `sample_horizon` | 9 seconds |
| Step 2: the other questions, with `site` and `sample` for the columns without values | 5 of 5 each | 11 seconds |
| Step 2: fix `dataset_contacts` | 10 of 10, each with a suggestion to add `contact_id` to the keys | 22 seconds |
| Step 3: all questions | 5 of 5 each | 8 seconds |

No answer calls a warning that was not examined a false alarm. The keys of `dataset_contacts` were set in memory, as in step 2.

The model server did not answer for part of the run. 20 of 145 questions failed with "The model service is not available." They are not counted above, and were asked again.

What `V-5` showed, and what was changed:

- The first answers about `dataset_submission` did not say that the link itself works. `instructions.md` now explains what the message `FK_REMOTE_PUBLIC_ID_JOIN` means for a link.
- Some answers about `ecocode` did not suggest a remote key, or suggested the parent's `public_id`, which also compares with `system_id`. The instructions now ask for the column with the same codes. In nine trial answers after this change, one still named the `public_id`.
- The chat did not show the progress messages in time. A check keeps the server busy, so the page got a message only when the check was done. `diagnose_link` now waits 0.6 seconds after each message, because the stream reads it every 0.5 seconds. With the real stream route on a local server, each message arrived within 0.01 seconds.
- The model often calls `read_entity` in the same step, and its message replaced the one about the diagnosis. The diagnosis now reports last.

Details that the tasks do not describe:

- **`diagnose_link`**
  - A warning after the fifth stays in the list of its link, marked as not examined, and the number of these warnings is also returned.
  - If no warning was diagnosed, the source is "Checked `sample`: data checks, complete mode".
  - `row_count_checked` is also false for a cross join.
  - If a link compares a credential column, the values in the text of its warning are replaced too. `prepare_for_model` recognizes only the name of a column, which is not in the text.
- **`read_check_source`**
  - It also lists the other functions of the same class. In 14 field checks, the message and the condition are in two functions that do not call each other.
  - It names other checks that can write the same message. For example, two checks report a missing `public_id`.
  - It was tried on all messages of four local projects, 121 in total. Each message led to a function that writes this text.
- The tools are offered in the order in which their files are imported, so `preview_entity` and `run_checks` come before `diagnose_link`. The order is the same in each request.

Changed after this phase, on 2027-01-02:

- **Same parent columns as the link.** The data check compared a link on the parent's `public_id` with the public IDs, while the link compares `system_id`. The foreign-key value check, the data type check, and the **Troubleshoot link** dialog now use the columns that the link compares, from `ForeignKeyConfig.compared_remote_keys`. In `arbodat`, the false warning about `dataset_submission` is gone, and the other 18 messages of the complete data check are the same. A link that is skipped because the child already has the column is compared as before. The question about `dataset_submission` in `V-5` therefore no longer applies.
- **Progress of `run_checks`.** It now waits for the page before the check starts, as `diagnose_link` does. Both use `show_progress` in `tools/base.py`.
- **`read_check_source`.** A message from a file outside the list could be given the wrong check when its text had a single word in common with it. It is now reported as not found.
- The rule about `FK_REMOTE_PUBLIC_ID_JOIN` in `instructions.md` was rewritten to match. `V-5` was not repeated, but the rule was tested with the real model in staging on 2027-01-02, as reported by the person who ran the test.

Ideas for later work:

- `preview_entity` and `suggest_entity_change` report progress without this wait, so their message can appear only after the work.

### Area 3 results

`T3.1` is done. The user guide has a new section, "Check Whether a Warning Is Real", and four new sources. The operations guide says that a row count warning can send 20 key values without a match and 20 with several matches.

The Advisor searches the user guide, so the first three sections were compared for 30 search texts before and after. The new section is now the first result for "link warning", "false alarm", and "which check reports message". For "fixed values", the same three sections come in another order. The first result for the other 26 texts is the same. The texts for the model were not changed after `V-5`, but the user guide was, and `V-5` was not repeated.

Staging test, 2027-01-02, with the changes that were made after this phase:

| Check | Result |
|---|---|
| `V-7` | Pass, as reported by the person who ran the test. This completes `PH4-AC-1`, `PH4-AC-4`, `PH4-AC-6`, and `PH4-AC-7` |
| `V-7`, step 1 | On a copy of `arbodat`, the dialog showed 1 row without a match for the link from `ecocode` to `ecocode_definition`, and 229 to 134 rows for the link from `sample` to `feature`. `site` has a missing key value. The false warning about `dataset_submission` is gone |

The results of the other steps were not recorded one by one.

## Definition Of Done

* [x] All seven acceptance criteria have passing validation results.
* [x] All deliverables are complete, and `V-1` to `V-7` pass.
* [x] The other Advisor tools, the data checks, and the **Troubleshoot link** dialog behave as before, except for the correction in `T1.1`.
* [x] The documentation matches the code, and the proposal shows step 4 as implemented.
* [x] Differences from this plan and ideas for later work are recorded here.

## Risks And Open Questions

There are no open questions that block the work.

- **The model may draw the wrong conclusion from correct counts.** The `ecocode` case needs the settings of two entities and the counts. `V-5` shows whether the model manages this. If not, let the tool return a sentence about matches by chance when `compares_with_local_identity` is true.
- **A diagnosis blocks the application while it runs.** Each one processes the project, and neither the time limit nor **Cancel** can interrupt a running check. The times were measured on two local projects only. If this is slow in staging, lower the limit of five warnings first.
- **Code can be explained wrongly.** The Advisor then sounds more certain than it should. Rule 6 in `T2.3` asks for two sources before it calls a message a false alarm, and the original message stays visible.
- **A message text can change.** The tool reads the code of the running version, so a new text is found without an update. A check in a file outside the list is not found, and the Advisor says so.
- **Checks that give false alarms stay as they are in this phase.** The case of `dataset_submission` was corrected afterwards, see [Area 2 results](#area-2-results).

If the repository no longer matches this plan, stop and report the difference instead of designing a replacement.
