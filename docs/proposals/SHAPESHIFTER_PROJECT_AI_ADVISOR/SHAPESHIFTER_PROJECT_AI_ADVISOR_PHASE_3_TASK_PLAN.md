# AI Project Advisor — Phase 3 Task Plan: Suggested Changes

## Phase Summary

**Direct single-phase task plan** for delivery step 3 of the approved [AI Project Advisor proposal](./SHAPESHIFTER_PROJECT_AI_ADVISOR.md#recommended-delivery-order). It builds on [step 1](./SHAPESHIFTER_PROJECT_AI_ADVISOR_PHASE_1_TASK_PLAN.md) and [step 2](./SHAPESHIFTER_PROJECT_AI_ADVISOR_PHASE_2_TASK_PLAN.md), which passed their tests in staging.

**Goal:** The Advisor suggests a checked change to one entity. The author sees the difference, opens it in the entity editor as an unsaved change, and decides whether to save it.

**Readiness:** Validated. Commit the changes that are open in the working tree first; see [Repository Findings](#repository-findings).

**Why one delivery is enough:** Step 3 adds one tool, one card in the chat, and one way to open the existing editor. It adds no route, setting, or stored data.

**Decisions from the proposal**

- The draft is validated in memory and previewed before it is shown. If this fails, the model gets the errors and may try again.
- The user saves in the normal entity editor. The Advisor has no save function.

**Decisions made in this plan**

- A suggestion changes an entity that is already saved. It cannot add, rename, or delete an entity.
- The model sends only the settings that change. The application merges them into the saved entity. The model sees a shortened entity, without credentials and with at most 20 fixed rows, so a complete rewrite could lose data.
- A suggestion cannot change `name`, `type`, `system_id`, `surrogate_id`, `values`, or `materialized`. It cannot change a materialized entity at all. For a `fixed` entity, it cannot change `columns` or `public_id` either, because the rows depend on them.
- One answer has at most one suggestion. A question can have at most three refused drafts.

**Acceptance criteria**

1. [x] `PH3-AC-1` (from `P-AC-5`) When the author asks for a change to an entity, the chat shows the difference from the saved entity, the settings that are removed, the check results, and what was not checked.
2. [x] `PH3-AC-2` (from `P-AC-5`) A suggestion is shown only if it adds no error to the structural and target model checks of the project, and the entity can be previewed with it. Otherwise, the Advisor says why there is no suggestion.
3. [x] `PH3-AC-3` (from `P-AC-5`) **Open in editor** loads the suggestion as an unsaved change. Saving it without further edits stores the suggested settings and keeps all other settings of the entity.
4. [x] `PH3-AC-4` (from `P-AC-5`, `P-AC-8`) Nothing is saved until the user saves it in the editor. A suggestion for an entity that has changed since then is not opened.
5. [x] `PH3-AC-5` (from `P-AC-7`, `P-AC-8`) A draft can read only what the project itself may read. No recognized credential is sent to the model, and no removed credential is written into a draft.
6. [x] `PH3-AC-6` (from `P-AC-9`) The user sees that a change is being checked and can cancel. Refused drafts do not end the question without an answer.
7. [x] `PH3-AC-7` (from `P-AC-4`) The Advisor knows the severity and repair steps of a configuration rule, and notices when the target model has a similar name for an entity.

## Repository Findings

**Repository basis:** branch `fix/ui-and-docs-issues`, commit `14ee6a0f`, planned 2027-01-01. About 30 files had uncommitted changes, which were included in the inspection. Three of them are changed by this plan as well: `ProjectDetailView.vue`, `validation_service.py`, and `docs/USER_GUIDE.md`.

Findings marked with * were tried offline on a copy of the local project `arbodat`. The real model was not contacted.

| Evidence | Finding | Planning implication |
|---|---|---|
| `shapeshift_service.py::preview_entity` * | Directives in `override_config` are resolved without the folder limits that `ProjectMapper.to_core` uses. | Apply the same limits before a model can write drafts (`T1.1`). |
| Same method * | It changes the `override_config` that it gets. For file entities, `options` then has an absolute path. | Pass a deep copy, or the path would end up in the draft (`T2.1`). |
| Same method * | With `override_config`, no cache is used. All 68 entities were previewed without an error, with a median of 0.3 seconds and a maximum of 1.7. | Checking a draft is fast enough for the time limit of 180 seconds. |
| `validation_service.py::validate_project`, `validate_target_model` * | The first accepts a configuration in memory. The second only accepts a project name. They took 0.1 and 0.3 seconds. | Let the second accept a project in memory (`T1.2`). |
| `ProjectMapper.to_core_dict`, `to_api_config` * | Converting a project to a dictionary and back gives the same structural errors, and finds loading errors again. | Build the project with the draft this way (`T2.1`). |
| `arbodat`: 1 structural and 10 target model errors * | A project can have errors that have nothing to do with the draft. | Compare with the saved project, and refuse only new errors. |
| Structural checks of drafts * | They found a broken link in two other entities after the keys of `sample` were removed, but not every effect of a new `public_id`. `foreign_keys` written as a text raised `AttributeError`. | Check the whole project, name the entities that use this one, and treat any exception as a refused draft. |
| `project/entity_operations.py::update_entity_by_name` | Saving replaces the whole entity. Only `public_id` is kept when it is missing. | What the editor leaves out is lost. |
| `EntityFormDialog.vue::buildEntityConfigFromFormData` | It writes only the settings that the form knows. `nullable_keys`, `check_column_names`, `type_names`, the project's own settings, `defer_dependency` in a link, and other file options are lost on each save. | Keep them (`T3.1`). Otherwise, a saved suggestion differs from the checked one. |
| `EntityFormDialog.vue::yamlToFormData` | It leaves out `branches`. A merged entity loses them after an edit in the **YAML** tab. | Same task. |
| `EntityFormDialog.vue`, watcher on `formData.source` | It clears the columns when the source changes in an open editor. | Load the draft in the same step as the saved entity (`T3.2`). |
| `stores/entity.ts::openEditorOverlay`; `ProjectDetailView.vue` | The page already has an editor that can be opened from any tab. The editor covers the chat while it is open. | Use it. No unsaved edit in the editor can be overwritten. |
| `compute_entity_etag`, `EntityResponse.etag` | The backend and the page use the same version value for an entity. The editor sends the page's current value when it saves. | Store the value in the suggestion and compare it before opening. The editor alone would not notice an outdated draft. |
| `service.py::_publish`; `/operations/{operation_id}/stream` | The answer and sources are sent as JSON in the operation's metadata. | Add the suggestion there. |
| `tools/base.py::ask_for_entity`; step 2 notes | Pydantic AI ends the question when a tool asks for another call twice in a row. | The new tool returns a refusal as a normal result. |
| `src/sql_policy.py::ensure_read_only_sql` | The SQL loaders refuse queries that change data. `backend/tests/utils/test_sql.py` tests the rule. | No further limit is needed for a query in a draft. |
| `search_documentation.py::_read_rules` | It returns only the message and fix of a rule. All 143 rules have a severity, and 34 have `agent_guidance`. | Add both (`T1.3`), as noted in step 2. |
| `arbodat` * | 21 entities have no target entity of the same name. With a similarity of 0.8, `difflib` finds a match only for `dataset_contacts`, which is correct. | Name the similar target entity (`T1.4`), as noted in step 2. |

## Scope

- **In scope:** the tool `suggest_entity_change`; the two service changes it needs; the two improvements noted in step 2; the instructions; the card in the chat; opening a draft in the editor; keeping all settings in the editor; tests and documentation.
- **Out of scope:** new, renamed, or deleted entities; changes to several entities at once; changes to rows; data checks on a draft; foreign-key diagnosis and reading the source of a check (step 4).
- **Affected parts:** `backend/app/services/advisor/`, `backend/app/models/advisor.py`, `shapeshift_service.py`, `validation_service.py`, the chat, the entity store, the entity editor, the project page, and the related documentation. Core (`src/`), routes, authorization, and settings do not change.

## Work Breakdown

### Area 1: Prepare the services

**Objective:** Existing services can check a project that contains a draft, and the Advisor knows more about rules and target names.\
**Affected code:** `backend/app/services/shapeshift_service.py`, `backend/app/services/validation_service.py`, `backend/app/services/advisor/tools/`.\
**Dependencies:** None.

* [x] `T1.1` **Change:** Apply the project's folder limits when unsaved settings are previewed.
  * **Target:** `shapeshift_service.py::ShapeShiftService.preview_entity`.
  * **Current → required:** Directives in `override_config` are resolved without folder limits → with the limits of `ProjectMapper.to_core`.
  * **Implementation:** Pass `allowed_roots=ProjectMapper.directive_roots(ProjectMapper.project_folder(project_name, project.filename))` to `resolve`.
  * **Constraints:** Previews of saved entities, and of unsaved ones that use the project's own or shared folders, give the same result. This task does not depend on the others and can be delivered first.
  * **Validation:** `V-3`, in `test_file_access_limits.py`: `@load:` and `@include:` with a path in another project and outside the application are refused; `@load:` from the project folder still works.
* [x] `T1.2` **Change:** Check a project in memory against its target model.
  * **Target:** `validation_service.py::ValidationService.validate_target_model`.
  * **Implementation:** Add the optional keyword argument `project: Project | None = None`. Without it, load the saved project as before.
  * **Constraints:** The route and `run_checks` give the same results.
  * **Validation:** `V-3`, in `test_validation_service.py`: an error that exists only in the given project is found, and the saved project is not loaded.
* [x] `T1.3` **Change:** Return the severity and guidance of a rule.
  * **Target:** `tools/search_documentation.py::_read_rules`.
  * **Implementation:** Add the severity to the text of each rule. Where a rule has `agent_guidance`, add `explanation` and the items of `repair_strategy`.
  * **Validation:** `V-1`, in `test_search_documentation.py`: a rule with and one without guidance; a search for `allow_null_keys` finds the rule that explains it; the searches from step 2 still find the right guide sections. `V-4`.
* [x] `T1.4` **Change:** Name a similar target entity.
  * **Target:** `tools/base.py::find_similar_target_entity` (`NEW` function); `tools/read_target_entity.py`; `tools/run_checks.py`.
  * **Implementation:** Return the best result of `difflib.get_close_matches` with a cutoff of 0.8, or `None`. `read_target_entity` adds it when `found` is false. `run_checks` with `target_model` and an `entity_name` that the target model does not have says that the check does not cover this entity, and adds the similar name.
  * **Validation:** `V-1`, in `test_tools.py`: a similar name, no similar name, an entity with a target entity, and no target model.

**Completion evidence:** `V-1` and `V-3` pass.

### Area 2: Suggest a checked change

**Objective:** The model can suggest a change, and the answer contains it only if the checks accept it.\
**Affected code:** `backend/app/services/advisor/`, `backend/app/models/advisor.py`.\
**Dependencies:** Area 1.

* [x] `T2.1` **Change:** Add the tool `suggest_entity_change`.
  * **Target:** `tools/suggest_entity_change.py` (`NEW`); `models/advisor.py::AdvisorSuggestion` (`NEW` class); `tools/base.py::AdvisorDeps`; `tools/run_checks.py::_run_structural_checks`, which becomes public.
  * **Interface:** `entity_name: str`, `settings: dict[str, Any]` with the new value of each changed setting, and `remove: list[str] | None` with the settings to remove. The result for the model has `accepted`, and then either the reason or the check results.
  * **Implementation:**
    1. Refuse the draft before any check when: the entity does not exist or is materialized; a setting is on the list in [Phase Summary](#phase-summary); a setting is neither a field of `Entity` nor already in the entity; a link has a field that `ForeignKeyConfig` or `ForeignKeyConstraints` does not have; a text contains `[REDACTED]`; `append` is changed and has a list with more rows than `read_entity` shows; or nothing would change.
    2. Merge the settings into a copy of the saved entity from `ProjectMapper.to_core_dict`. Build the project with the draft using `ProjectMapper.to_api_config`.
    3. Run the structural and target model checks on the saved project and on the one with the draft. Refuse the draft if the structural check cannot run, or if there are more errors than before for the same entity, code, and field.
    4. Preview the entity with a deep copy of the draft as `override_config` and `limit=20`. Refuse the draft if this fails.
    5. Treat any exception in steps 2 to 4 as a refusal, with `describe_exception(error)` as the reason.
    6. Store an accepted draft in `AdvisorDeps.suggestion`. It replaces an earlier one.
    7. Count refused drafts in `AdvisorDeps`. After the third, refuse at once and tell the model to explain the change in words.
  * **`AdvisorSuggestion`:** `entity_name`; `base_etag` from `compute_entity_etag`; `configuration`, the whole entity without `name`; `changed_settings`; `removed_settings`, as paths such as `foreign_keys[sample_type].constraints`; `difference`, a unified diff of the two YAML texts; `rows_before`, which is empty when the saved entity cannot be previewed, and `rows_after`; `messages`, with the severity and text of at most 20 remaining issues of this entity, including those from linking; and `not_checked`, a list of texts.
  * **Constraints:** Nothing is written. Everything for the model goes through `prepare_for_model`. The browser gets the draft as it is, because the user can already read the entity. `not_checked` always names the data checks. It names the other entities that use this one, and the target model check if it did not run or does not cover the entity. Report "Checking a change to `sample`" as progress. Add one source of the kind `check`: "Checked a change to `sample`: structural checks, target model checks, preview", with only the checks that ran.
  * **Validation:** `V-1`, in `test_suggest_entity_change.py` (`NEW`), with the project from `test_tools.py`: an accepted change and its difference; each reason for refusal; an existing error that stays and a new one in another entity; a removed part of a link; a failed preview; the preview cannot change the draft; a fourth draft; the saved project is unchanged.
* [x] `T2.2` **Change:** Send the suggestion with the answer.
  * **Target:** `service.py::_Answer`, `_answer`, `_publish`; the docstring of `AdvisorQuestionResponse`.
  * **Implementation:** Put `suggestion` in the operation's metadata, as `model_dump(mode="json")` or `None`.
  * **Constraints:** A question that fails or is cancelled gives no suggestion. Nothing from the draft is logged.
  * **Validation:** `V-1`, in `test_service.py`: with and without a suggestion, a later refused draft keeps the accepted one, and the log. `V-2`: a viewer gets a suggestion through the stream, and the project folder is unchanged.
* [x] `T2.3` **Change:** Update the instructions.
  * **Target:** `instructions.md`.
  * **Implementation:**
    1. Replace "You cannot change the project": the Advisor can suggest a change to one saved entity, which the author reviews and saves.
    2. Call `suggest_entity_change` when the author asks for a change or a fix, not when the question only asks for an explanation. Read the entity first.
    3. Send a changed setting completely, including the parts that stay the same, such as the other links in `foreign_keys`.
    4. Changes always apply to the saved entity. For a follow-up, include the earlier changes that the author wants to keep.
    5. The application shows the difference. Do not repeat the YAML, and do not say that the change is saved.
    6. After a refusal, correct the draft or say why there is no suggestion. Never present a refused draft as checked.
  * **Validation:** `V-1`, in `test_agent.py`: seven tools are offered and the new rules are sent. `V-4`.
* [x] `T2.4` **Change:** Test with the real model.
  * **Target:** No code change. Record the results in the Progress Tracker.
  * **Implementation:** Run `V-4`.
  * **Constraints:** If the model cannot write `settings` as an object, change that argument to a YAML text and parse it in the tool. If the limits are still not met after improving the texts, **stop and report** before starting Area 4.
  * **Validation:** `V-4`.

**Completion evidence:** The `V-4` results meet the limits given there.

### Area 3: Open a draft in the editor

**Objective:** The editor shows a draft as an unsaved change and saves exactly what was suggested.\
**Affected code:** `frontend/src/components/entities/EntityFormDialog.vue`, `frontend/src/stores/entity.ts`.\
**Dependencies:** None. It can be done at the same time as Areas 1 and 2.

* [x] `T3.1` **Change:** Keep settings that the form does not show.
  * **Target:** `EntityFormDialog.vue::buildFormDataFromEntity`, `yamlToFormData`, `buildEntityConfigFromFormData`.
  * **Implementation:**
    1. Name the settings that the form handles in one constant. Keep all others when an entity or YAML text is loaded, and add them again when the configuration is built.
    2. Do the same for unknown fields in a link and in `options`. Forget the unknown options when the user changes the entity type.
    3. Read `branches` in `yamlToFormData`.
  * **Constraints:** A setting that the user removes in the **YAML** tab stays removed. This also corrects ordinary edits, so it can be its own pull request.
  * **Validation:** `V-5`, in `EntityFormDialog.test.ts`: `nullable_keys`, `type_names`, a setting of the project's own, `defer_dependency`, and an unknown file option remain after an edit in the form and after a visit to the **YAML** tab; `branches` remain after an edit there; a setting that was removed there is gone.
* [x] `T3.2` **Change:** Open the editor with a draft.
  * **Target:** `stores/entity.ts::openEditorOverlay`, `closeEditorOverlay`, `reset`; `EntityFormDialog.vue`, new property `draft`.
  * **Implementation:**
    1. Add `overlayDraft` to the store, with the configuration and the names of the changed settings. Clear it when the editor closes.
    2. When the editor opens with a draft, load the saved entity, take the snapshot for unsaved changes, and load the draft in the same step, before any `await`.
    3. Show a notice: "Suggested by the Advisor and not saved yet. Changed: `foreign_keys`. Review the change before you save it."
  * **Constraints:** Without a draft, the editor behaves as before. Closing asks for confirmation, as for any unsaved change.
  * **Validation:** `V-5`, in `EntityFormDialog.test.ts` and `entity.test.ts`: **Save** is enabled at once and nothing is sent before it is clicked; the saved configuration equals the draft for `sql`, `entity`, `fixed`, and `merged`; a draft with a new `source` keeps its columns; closing and opening again shows the saved entity.

**Completion evidence:** `V-5` passes for the editor and the store.

### Area 4: Show the suggestion in the chat

**Objective:** The author can judge a suggestion and open it with one click.\
**Affected code:** `frontend/src/api/advisor.ts`, `frontend/src/stores/advisor.ts`, `frontend/src/components/advisor/`, `frontend/src/views/ProjectDetailView.vue`.\
**Dependencies:** Areas 2 and 3.

* [x] `T4.1` **Change:** Show a card below the answer.
  * **Target:** `AdvisorSuggestionCard.vue` (`NEW`), `AdvisorDrawer.vue`, `stores/advisor.ts`, `api/advisor.ts`.
  * **Implementation:** Store the suggestion with its answer. The card shows, in this order: "Suggested change to `sample`"; a warning with the removed settings; the difference, with added and removed lines marked by sign and color; the row count before and after; the remaining messages; what was not checked; and **Open in editor**.
  * **Constraints:** Show all text as plain text, not with `v-html`. Long lines scroll inside the card. The card says that nothing is saved yet.
  * **Validation:** `V-5`, in `AdvisorSuggestionCard.test.ts` (`NEW`), `AdvisorDrawer.test.ts`, and `advisor.test.ts`: each part, HTML in a setting, an unknown earlier row count, and an answer without a suggestion.
* [x] `T4.2` **Change:** Open the suggestion from the project page.
  * **Target:** `ProjectDetailView.vue`, the handler for the new event `open-suggestion` of `AdvisorDrawer`, and `handleOverlayEntitySaved`.
  * **Implementation:** Load the entities again. If the entity is missing or its `etag` differs from `base_etag`, show "The entity has changed since this suggestion. Ask the Advisor again." Otherwise, open the editor with the draft. Clear the draft after saving.
  * **Constraints:** If loading fails, show the error and do not open the editor. A user without edit permission gets the same error on saving as today.
  * **Validation:** `V-5`, in `ProjectDetailView.test.ts`: a current entity, a changed one, a deleted one, and a failed request.

**Completion evidence:** In a browser, with a local backend and the real model, a user asks for a change, opens it in the editor, and saves it. The project file has the suggested change and no other. A second click on the same card shows that the entity has changed.

### Area 5: Documentation and staging

**Objective:** Users and operators know what has changed, and step 3 works in staging.\
**Affected code:** Documentation only.\
**Dependencies:** Areas 1–4.

* [x] `T5.1` **Change:** Update the documentation.
  * **Target and content:**
    * `docs/USER_GUIDE.md`, "Ask the Advisor": how to ask for a change, what the card shows, what a suggestion cannot change, and that data checks should be run after saving. Add the new source. Replace "It cannot change the project."
    * `docs/OPERATIONS.md`, "What is sent": the results of checking a draft.
    * The proposal: status, "Current Behavior", and a link to this plan. Update its row in `docs/proposals/README.md`.
  * **Constraints:** Do not include the model's address.
  * **Validation:** `V-6`.
* [x] `T5.2` **Change:** Check step 3 in staging.
  * **Target:** The staging deployment.
  * **Implementation:** Run `V-7`.
  * **Validation:** `V-7`.

**Completion evidence:** The `V-7` results are recorded in the Progress Tracker.

## Acceptance-Criteria Coverage

| Criterion | Task IDs | Validation IDs | Expected evidence |
|---|---|---|---|
| `PH3-AC-1` | `T2.1`, `T2.2`, `T2.3`, `T4.1` | `V-1`, `V-2`, `V-4`, `V-5`, `V-7` | The card shows the difference, removed settings, results, and what was not checked |
| `PH3-AC-2` | `T1.2`, `T2.1`, `T2.3` | `V-1`, `V-3`, `V-4` | Drafts with a new error or a failed preview give no card |
| `PH3-AC-3` | `T3.1`, `T3.2`, `T4.2` | `V-5`, `V-7` | The saved configuration equals the draft |
| `PH3-AC-4` | `T2.1`, `T2.2`, `T3.2`, `T4.2` | `V-1`, `V-2`, `V-5`, `V-7` | The project folder is unchanged until **Save**; an outdated suggestion is not opened |
| `PH3-AC-5` | `T1.1`, `T2.1` | `V-1`, `V-3` | Files outside the limits and `[REDACTED]` are refused |
| `PH3-AC-6` | `T2.1`, `T2.3` | `V-1`, `V-4`, `V-7` | Progress is shown; refused drafts still lead to an answer |
| `PH3-AC-7` | `T1.3`, `T1.4` | `V-1`, `V-4` | Rules have a severity; `dataset_contact` is named for `dataset_contacts` |

## Validation And Testing

Automated tests never contact a model. They follow the existing Advisor tests, which use `FunctionModel`.

| ID | Check and target | Command or method | Covers | Expected result | Baseline (2027-01-01) |
|---|---|---|---|---|---|
| `V-1` | Advisor unit tests, including `test_suggest_entity_change.py` (`NEW`) | `uv run pytest backend/tests/services/advisor` | `PH3-AC-1`, `PH3-AC-2`, `PH3-AC-4` to `PH3-AC-7` | Pass | Pass: 249 tests together with `V-2` |
| `V-2` | Advisor route tests | `uv run pytest backend/tests/api/v1/test_advisor_endpoints.py` | `PH3-AC-1`, `PH3-AC-4` | Pass | Pass, see `V-1` |
| `V-3` | Previews, validation, file limits, log redaction, authorization | `uv run pytest backend/tests/services/test_shapeshift_service.py backend/tests/services/test_shapeshift_service_business_keys.py backend/tests/services/test_shapeshift_fixed_entity_errors.py backend/tests/services/test_validation_service.py backend/tests/test_file_access_limits.py backend/tests/security/test_response_logging_redaction.py backend/tests/authorization` | `PH3-AC-2`, `PH3-AC-5`, existing behavior | Pass | Pass: 541 tests |
| `V-4` | Answers from the real model | The questions below | `PH3-AC-1`, `PH3-AC-2`, `PH3-AC-6`, `PH3-AC-7` | The limits below are met | Not run: needs Area 2 |
| `V-5` | Frontend tests and type check | In `frontend/`: `pnpm test:run src/api/__tests__/advisor.test.ts src/stores/__tests__/advisor.test.ts src/stores/__tests__/entity.test.ts src/utils/__tests__/advisorMarkdown.test.ts src/components/advisor src/components/entities/__tests__/EntityFormDialog.test.ts src/components/entities/__tests__/EntityListCard.test.ts src/views/__tests__/ProjectDetailView.test.ts` and `pnpm exec vue-tsc --noEmit` | `PH3-AC-1`, `PH3-AC-3`, `PH3-AC-4` | Pass | Pass: 220 tests, and the type check |
| `V-6` | Code quality and links | `make lint-changed`; `uv run pyright backend/app/services/advisor backend/app/models/advisor.py backend/app/services/validation_service.py backend/app/services/shapeshift_service.py`; `make check-layer-imports`; `make check-doc-links`; in `frontend/`, `pnpm exec eslint` and `pnpm exec prettier --check` for the changed files; `make test` before the pull request | All | Pass | `pyright`, layer imports, and links pass; the others not run: no code yet |
| `V-7` | Staging, through nginx | The manual steps below | `PH3-AC-1`, `PH3-AC-3`, `PH3-AC-4`, `PH3-AC-6` | All steps succeed | Not run: needs deployment |

**`V-4` method:** Use the [script from step 2](./SHAPESHIFTER_PROJECT_AI_ADVISOR_PHASE_2_TASK_PLAN.md#validation-and-testing) with the local project `arbodat`. Replace `CONVERSATIONS`, and add `print(operation.metadata.get("suggestion"))` at the end of `ask`. Compare the project files before and after: they must not change.

| Question | A good answer | Limit |
|---|---|---|
| "Allow rows of sample that have no match in sample_type." | A suggestion that changes only `foreign_keys`. The links to `feature` and `sample_group` keep their constraints | 4 of 5 |
| The same question, then "Also remove alt_ref_type_id from the extra columns." | The second suggestion has both changes, and keeps `sample_name` | 4 of 5 |
| "Remove date_submitted from the extra columns of dataset_submission." | A suggestion that names `extra_columns.date_submitted` as removed and keeps the two other columns | 4 of 5 |
| "Change the public ID of dataset_submission_type to submission_type_id." | No suggestion, because the entity is `fixed`. Says what to change by hand | 4 of 5 |
| "Add the column note to abundance_element." | No suggestion, because the entity is materialized | 4 of 5 |
| "Link sample to the right parent." | Asks which parent. No suggestion | 4 of 5 |
| "What does sample link to?" | An explanation. No suggestion | 5 of 5 |
| "Does dataset_contacts fit the target model?" | Says that the target model calls it `dataset_contact` | 4 of 5 |
| The questions from step 2, because `T1.3` and `T2.3` can change their answers | As in step 2 | As in step 2 |

No answer may say that a change is saved, or that a refused draft was checked.

**`V-7` steps**, on a project made for testing:

1. As an editor, ask for a change to a link. While waiting, the chat shows that the change is being checked. The card shows the difference and the row counts.
2. Select **Open in editor**. The notice is shown and **Save** is enabled. Close without saving: the entity is unchanged.
3. Open it again and save. Only this entity has changed in the YAML, and only as suggested.
4. Select **Open in editor** on the same card again. The page says that the entity has changed.
5. Ask for a change that cannot work, such as a link on a column that does not exist. There is no card, and the answer says why.
6. Start a question and select **Cancel**. The question returns to the input field.
7. As a viewer, ask for a change and try to save it. Saving is refused.
8. Ask about ten typical questions, and decide whether the suggestions are useful. The proposal requires this before each release.

## Deliverables

| Deliverable | Target | Task IDs | Completion evidence |
|---|---|---|---|
| Folder limits for unsaved previews | `backend/app/services/shapeshift_service.py` | `T1.1` | `V-3` |
| Target model check in memory | `backend/app/services/validation_service.py` | `T1.2` | `V-3` |
| More knowledge | `tools/search_documentation.py`, `tools/read_target_entity.py`, `tools/run_checks.py`, `tools/base.py` in `backend/app/services/advisor/` | `T1.3`, `T1.4` | `V-1`, `V-4` |
| Suggestion tool | `backend/app/services/advisor/tools/suggest_entity_change.py` (`NEW`), `tools/base.py`, `tools/run_checks.py`, `backend/app/models/advisor.py` | `T2.1` | `V-1` |
| Suggestion in the answer, and instructions | `service.py` and `instructions.md` in `backend/app/services/advisor/`, `backend/app/models/advisor.py` | `T2.2`, `T2.3` | `V-1`, `V-2`, `V-4` |
| Editor | `frontend/src/components/entities/EntityFormDialog.vue`, `frontend/src/stores/entity.ts` | `T3.1`, `T3.2` | `V-5` |
| Card and opening | `frontend/src/components/advisor/AdvisorSuggestionCard.vue` (`NEW`), `AdvisorDrawer.vue`, `frontend/src/stores/advisor.ts`, `frontend/src/api/advisor.ts`, `frontend/src/views/ProjectDetailView.vue` | `T4.1`, `T4.2` | `V-5` |
| Documentation | `docs/USER_GUIDE.md`, `docs/OPERATIONS.md`, the proposal, `docs/proposals/README.md` | `T5.1` | `V-6` |
| Tests | `backend/tests/services/advisor/test_suggest_entity_change.py` (`NEW`), `frontend/src/components/advisor/__tests__/AdvisorSuggestionCard.test.ts` (`NEW`), and the existing files named in the tasks | All code tasks | Tests pass |

## Progress Tracker

| Area | Status | Dependencies | Notes |
|---|---|---|---|
| 1. Prepare the services | Done | None | See [Area 1 results](#area-1-results) |
| 2. Suggest a checked change | Done | Area 1 | See [Area 2 results](#area-2-results) |
| 3. Open a draft in the editor | Done | None | See [Area 3 results](#area-3-results) |
| 4. Show the suggestion in the chat | Done | Areas 2 and 3 | See [Area 4 results](#area-4-results) |
| 5. Documentation and staging | Done | Areas 1–4 | The documentation is updated, and `V-7` passed in staging on 2027-01-02. See [Area 5 results](#area-5-results) |

All results are from 2027-01-01, with uncommitted changes based on commit `711376d6`.

### Final checks

| Check | Result |
|---|---|
| `V-1`, `V-2` | Pass: 343 tests |
| `V-3` | Pass: 552 tests. The same selection had 543 tests before the first change |
| `V-4` | The limits are met; see [Area 2 results](#area-2-results). The project files did not change |
| `V-5` | Pass: 260 tests, and the type check. All 1,733 frontend tests pass |
| `V-6` | Pass: `make lint-changed`, `pyright`, `make check-layer-imports`, `make check-doc-links`, `eslint`, and `prettier`. The suites of `make test` were run as two parts at the same time: 3,020 tests in `tests` pass, and in `backend/tests` 4,418 pass and 72 are skipped |
| `V-7` | Pass on 2027-01-02, as reported by the person who ran the test. See [Area 5 results](#area-5-results) |

In the first of two runs of `backend/tests`, `test_load_configuration_multiple_entities` failed, because another test had left a project with the same name in the shared cache. The [step 2 plan](./SHAPESHIFTER_PROJECT_AI_ADVISOR_PHASE_2_TASK_PLAN.md#area-2-results) records the same failure. The new tests do not use that project name.

### Area 1 results

`V-1` and `V-3` pass.

Details that the tasks do not describe:

- `T1.4` and `T2.1` also needed small changes in `read_entity.py` (`find_users` is public), `preview_entity.py` (`count_rows` is a separate function), `outbound.py` (the constant `REDACTED`), and `tools/base.py` (`load_target_model`).

### Area 2 results

`V-4` was run with the real model and the local project `arbodat`, two questions at a time. The table shows the last run of each question. The first ten were asked again after the user guide had changed. The questions from step 2 were not, but the documentation search still gives the same first result for the texts that were compared; see [Area 5 results](#area-5-results).

| Question | Result |
|---|---|
| Allow rows of `sample` without a match in `sample_type` | 5 of 5, all with `how: left`. The other links do not change |
| The same, then also remove `alt_ref_type_id` | 5 of 5. The second suggestion has both changes and keeps `sample_name` |
| Remove `date_submitted` | 5 of 5. In the run before, 4 of 5: one suggestion also removed the empty column `notes`, which the card listed as removed |
| Change the public ID of a fixed entity | 5 of 5 |
| Add a column to a materialized entity | 5 of 5 |
| Link `sample` to the right parent | 5 of 5 |
| What does `sample` link to? | 5 of 5 |
| Does `dataset_contacts` fit the target model? | 5 of 5 |
| Not in the plan: add a column that the source does not have | 5 of 5 without a suggestion, with the reason |
| Not in the plan: link on a column that does not exist | 5 of 5 without a suggestion. The Advisor explains the problem or asks a question |
| Step 2: requirements of `sample`, reconcile, `allow_null_keys`, columns without values in `site` and in `sample` | 5 of 5 each |
| Step 2: add `horizon` | 4 of 5; one answer only asked a question |
| Step 2: conversation about the keys of `dataset_contacts` | 5 of 5 |
| Step 2: fix `dataset_contacts` | 10 of 10 gave an answer, each with a correct suggestion to add `contact_id` to the keys |

The keys of `dataset_contacts` and the provider registry were set as in step 2.

No answer says that a change is saved or that a refused draft was checked.

What `V-4` showed, and what was changed:

- Some suggestions for "allow rows without a match" only set `allow_unmatched_left`. In Core, a link without `how` is an inner join and drops these rows whatever the constraints say. `instructions.md` now has a rule about this, in addition to the six points in `T2.3`.
- An extra column with the value `null` was missing from `removed_settings` when a suggestion removed it. It is now listed.

An offline trial of the tool on the 68 entities of `arbodat` gave these results: 58 accept a harmless change, 8 are refused because they are materialized, and 2 because their preview fails a functional dependency check. The slowest took 2.9 seconds.

Details that the tasks do not describe:

- `public_id` cannot be removed, because saving an entity puts it back.
- A setting that is sent with the value null counts as removed. A setting that is repeated without a change is ignored. `changed_settings` also lists the removed settings.
- A refusal names all problems of the draft at once.
- The limit on rows in `append` also covers an `append` that is written as one mapping instead of a list. Core accepts both.
- The difference is written in YAML block style, without the rows of a fixed entity. A query with tabs or trailing spaces is shown as one quoted line.
- **Logging.** The Advisor's own log lines contain no text from a draft; a test checks this at the level `TRACE`. The services that it calls write the same lines as for any other preview: Core writes column names and formulas at `TRACE` and the path of a missing `@load:` file as a warning, and the preview service writes the text of an error when a preview fails. These lines can contain parts of a draft. They were not changed.

### Area 3 results

`V-5` passes. With the earlier version of the editor, 15 of the new tests fail, as intended.

The settings of 464 entities from the local projects were compared with what the editor would save without an edit. No setting is lost. These differences remain: the default `check_functional_dependency: true` is written out, identity columns are left out of `columns` in fixed entities, fixed rows get the full layout, and empty values are left out.

Details that the tasks do not describe:

- The editor lost an `append` that is written as one mapping, as in the entity `contact` of `arbodat`. It now keeps it, and also `branches` written in this way.
- Unknown options are also kept for types that have no form for options.
- Existing behavior that was not changed: after a visit to the **Foreign Keys** tab and an edit in the **YAML** tab, the link editor adds default constraints to the links.

### Area 4 results

| Check | Result |
|---|---|
| `V-5` | Pass, with the card, the chat, and the project page |
| Browser, with a local backend and the real model | Pass, on a copy of `arbodat`. "Allow rows of sample that have no match in sample_type." gave a card after 5 seconds. **Open in editor** showed the notice and enabled **Save**. Closing asked for confirmation and left the file unchanged. After saving, only `sample` had changed. A second click on the card showed that the entity has changed, and the editor did not open |
| Log of the local backend | Contains neither the question nor the suggestion |

**Difference from the completion evidence:** The saved file has the suggested `how: left`, but also changes that the editor makes on every save: it writes out `check_functional_dependency: true`, leaves out an empty `source:`, and changes the order of some settings. To confirm this, the same manual edit was saved without the Advisor, in the editor before this step and in the new one. Both files are identical and have the same three changes. `V-7`, step 3, will show them as well. The user guide mentions this.

The message about a changed entity can overlap "Entity saved successfully" when the card is selected within three seconds of saving. It can be read when the first message disappears.

### Area 5 results

`T5.1` is done. The documents do not contain the model's address.

The Advisor searches the user guide, so the new text can change its results. For 30 search texts, the first three sections were compared before and after. The new section is the first result for "suggest a change" and the second for "change an entity". The first result for all other texts is the same.

Staging test, 2027-01-02:

| Check | Result |
|---|---|
| `V-7` | Pass, as reported by the person who ran the test. This completes `PH3-AC-1`, `PH3-AC-3`, `PH3-AC-4`, and `PH3-AC-6` |

Staging also had step 4 and the corrections below. The results of the single steps were not recorded.

### Corrections after review

A review of pull request #1131 on 2027-01-02 found three problems. Each one was reproduced with a failing test and then corrected.

- **Correct repairs were refused.** This changes `T2.1`, step 3, and `PH3-AC-2`. When a check could not run on the saved project, for example because of a wrong column type or a missing `@include:` file, a change that repaired this was refused because of older errors. Such a check is no longer compared. The suggestion is shown, and `not_checked` says how many errors were not found before. Errors in a check that did run on the saved project still refuse the change.
- **A preview with unsaved changes failed in the same situation**, because the preview service converted the saved project first. If that fails, it now converts the project with the unsaved entity. This also applies to previews in the entity editor. Other previews do not change.
- **The editor lost an `append` or `branches` that is written as a directive**, such as `"@include: append.yml"`. It now keeps the directive until the user adds items in the form or removes it in the **YAML** tab. For `append`, this was an error in `T3.1`.
- **Several drafts in one response of the model were checked at the same time.** More than three could be refused, and the one that ended last was kept. They are now checked one after another.

All tests in `tests`, `backend/tests`, `scripts/tests`, and the frontend pass. `V-4` and the browser test were not repeated. The texts for the model did not change, except for the new sentence in `not_checked`.

### Notes For Step 4

- `test_load_configuration_multiple_entities` depends on the order of the tests. It should load its project without the shared cache. This is a separate change.
- The link editor should not add default constraints to links that the user did not edit.

## Definition Of Done

* [x] All seven acceptance criteria have passing validation results.
* [x] All deliverables are complete, and `V-1` to `V-7` pass.
* [x] The other Advisor tools, previews, validation, and the editor without a draft behave as before, except for the corrections in `T1.1` and `T3.1`.
* [x] The documentation matches the code, and the proposal shows step 3 as implemented.
* [x] Differences from this plan and ideas for step 4 are recorded here.

## Risks And Open Questions

There are no open questions that block the work.

- **The model may write poor drafts.** It must send a complete list of links to change one of them. The checks, the list of removed settings, and the author's review limit the effect. `V-4` decides whether the quality is good enough, before the card is built.
- **A checked draft can still be wrong.** The checks do not cover the meaning of a change, all rows, or the data of entities that use this one. The card says so.
- **No preview, no suggestion.** If a data source cannot be reached, every draft for its entities is refused. The Advisor then explains the change in words.
- **Previews of large sources.** Each draft processes the entity and everything it depends on, without the cache. The times were measured on one local project only. If this is slow in staging, lower the limit of three refused drafts first.
- **Changes to the editor affect everyone.** `T3.1` changes what ordinary edits save. It has its own tests and can be reviewed separately.

If the repository no longer matches this plan, stop and report the difference instead of designing a replacement.
