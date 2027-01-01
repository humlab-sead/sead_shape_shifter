# AI Project Advisor — Phase 2 Task Plan: Useful Advice

## Phase Summary

**Direct single-phase task plan** for delivery step 2 of the approved [AI Project Advisor proposal](./SHAPESHIFTER_PROJECT_AI_ADVISOR.md#recommended-delivery-order). It builds on [step 1](./SHAPESHIFTER_PROJECT_AI_ADVISOR_PHASE_1_TASK_PLAN.md), which is in staging.

**Goal:** The Advisor gives modelling advice that fits the project's own target model, the reviewed rules, and the documentation. A user can start a question from a validation message or an entity.

**Readiness:** Validated. The work can start now.

**Why one delivery is enough:** Step 2 adds three read-only tools, a set of rules, and two kinds of button to a chat that already works. It adds no route, setting, or stored data.

**Decisions fixed for this step**

- A preview sends at most 20 rows to the model (decided 2027-01-01; open question 1 in the proposal).
- The documentation search reads a fixed list: the user guide, configuration guide, target model guide, glossary, and `docs/rules/semantic_rules.yml`.
- A selected message or entity belongs to one question. It is cleared when the question is sent, and comes back with the question if there is no answer.

**Acceptance criteria**

1. [x] `PH2-AC-1` (from `P-AC-4`) Advice about an entity uses the required columns, links, and identity settings from the project's own target model. Without a usable target model, the Advisor says so.
2. [x] `PH2-AC-2` (from `P-AC-4`) The eight reviewed rules are part of the Advisor's instructions, and its answers follow them.
3. [x] `PH2-AC-3` (from `P-AC-3`) When a question lacks necessary information, the Advisor asks one short question instead of guessing.
4. [x] `PH2-AC-4` (from `P-AC-1`, `P-AC-2`) The Advisor can use an entity's preview and the documentation. Each preview, target entity, and guide section it used is listed as a source.
5. [x] `PH2-AC-5` (from `P-AC-1`) **Ask the Advisor** on a validation message or an entity opens the chat with that item selected.
6. [x] `PH2-AC-6` (from `P-AC-7`, `P-AC-8`) A preview sends at most 20 rows and no recognized credentials. The new tools change nothing and read only the open project and the fixed list of documents.
7. [x] `PH2-AC-7` (from `P-AC-9`) Questions about how to fix an entity rarely end at the limit on tool calls.

## Repository Findings

**Repository basis:** branch `dev`, commit `50184156`, planned 2027-01-01. There were no uncommitted changes. Statements about behavior were checked offline; the real model was not contacted.

| Evidence | Finding | Planning implication |
|---|---|---|
| `advisor/tools/__init__.py`, `tools/base.py::ToolsRegistry` | Every file in the folder is imported, and each function with `@Tools.register()` is offered to the model. | Add one file for each tool. No other registration is needed. |
| `advisor/outbound.py::prepare_for_model` | It fails with `RepresenterError` on `Timestamp`, `NaT`, `Decimal`, and `UUID` values. Previews of a local project contain `Timestamp` values. | Convert such values to text first (`T1.1`). |
| `yaml_service.py::get_yaml_service`, `YamlService.save` | `prepare_for_model` and `ProjectService` share one YAML writer. After one failed `dumps`, later calls return empty text, and `save` **writes an empty file and reports success**. | The Advisor must never cause a failed `dumps` (`T1.1`). The defect itself is older than this plan; see [Risks](#risks-and-open-questions). |
| `outbound.py::_copy_without_credentials` | The values of fields such as `password` are found by their key in a mapping. | Send preview rows as mappings from column to value, not as lists or CSV text (`T1.2`). |
| `shapeshift_service.py::preview_entity`, `PreviewResultBuilder.build` | `limit` is applied after the entity has been processed. `estimated_total_rows` is the real row count. `nullable` describes only the rows that are returned. Results can come from a five-minute cache. | Return the real row count. Leave `nullable` out, because it would be misread as a fact about all rows. |
| Previews of four local projects | 88 entities were previewed without an error, in 1.6 seconds or less each. They had up to 40 columns and values up to 376 characters. | Cut long values, and put the columns before the rows. |
| `target_model_entity_options_service.py` | `_resolve_target_model` loads and checks the project's target model, including identity overrides, but is private. The public methods leave out optional links, column types, and unique sets. | Add one public method that returns the whole model (`T1.3`). |
| `src/target_model/conformance.py` | A project entity is compared with the target entity of the same name. | The tool looks up target entities by name, and says so in its description. |
| Headings in the guides | 230 sections, if a heading with up to 6,000 characters below it is kept whole. One section is longer than 8,000 characters. Code examples contain lines that look like headings. | Split by heading, but skip fenced code blocks (`T2.1`). |
| Trial of SQLite full-text search (FTS5), 22 search texts | The right section was among the first three results every time, when common words were left out and headings counted three times as much as text. Without leaving out common words, "How do I reconcile an entity?" failed. Building the index takes 0.05 seconds. FTS5 is also in the `python:3.13-slim` base image. | Use `sqlite3` from the standard library. No new dependency and no stored index are needed. |
| Same trial | Short entries from `semantic_rules.yml` push guide sections out of the results. | Search the guides and the rules separately. |
| `instructions.md`; `test_agent.py::test_model_is_told_to_refer_to_the_user_guide_for_help_with_the_application` | The model is told that it cannot read the documentation. | Replace the rule and the test (`T2.3`). |
| Step 1 results; `service.py::USAGE_LIMITS` | 7 of 36 runs about fixing an entity reached the limit of ten tool calls and gave no answer. | Raise the limit and measure again (`T2.4`, `T2.5`). |
| `models/advisor.py::AdvisorQuestionRequest`; `stores/advisor.ts::ask` | The API already accepts `entity_name`, but the page never sends it. There is no field for a validation message. | Add the field, and send the selected item (`T3.1`, `T3.2`). |
| `ValidationMessageList.vue`, `ValidationPanel.vue` | **Troubleshoot link** is passed from the list through the panel to the page as an event. Existing tests mount these components without a store. | Use the same kind of event, and a property that shows the button. |
| `foundation/mvp_knowledge_pack.yml` | It has the eight reviewed rules and much data about the removed evaluation process. Only the proposal links to it. | Move the rules and drop the rest (`T2.2`). Update the link (`T4.1`). |

## Scope

- **In scope:** the tools `preview_entity`, `read_target_entity`, and `search_documentation`; the reviewed rules; the instructions; the tool-call limit; the **Ask the Advisor** buttons; tests and documentation.
- **Out of scope:** suggested changes, foreign-key diagnosis, and reading the source of a check (steps 3 and 4); a button inside the entity editor, which would cover the chat; changes to the guides; the defect in `YamlService`.
- **Affected parts:** `backend/app/services/advisor/`, `backend/app/models/advisor.py`, the question route, one method in the target model options service, the chat, the validation and entity lists on the project page, and the related documentation. Core (`src/`), authorization, and settings do not change.

## Work Breakdown

### Area 1: Read previews and the target model

**Objective:** The Advisor can look at an entity's data and at what the target model requires.\
**Affected code:** `backend/app/services/advisor/outbound.py`, `backend/app/services/advisor/tools/`, `backend/app/services/target_model_entity_options_service.py`.\
**Dependencies:** None.

* [x] `T1.1` **Change:** Make `prepare_for_model` accept any value.
  * **Target:** `outbound.py::_copy_without_credentials`.
  * **Current → required:** Some value types raise an error and damage the shared YAML writer → every value becomes text.
  * **Implementation:** Keep values whose exact type is `NoneType`, `bool`, `int`, `float`, `str`, `date`, or `datetime`. Convert all other values, and mapping keys, with `str()`. Compare exact types, because `Timestamp` is a subclass of `datetime`.
  * **Constraints:** Results for the current tools stay the same. Do this before any tool sends preview data.
  * **Validation:** `V-1`, in `test_outbound.py`: `Timestamp`, `NaT`, `Decimal`, `UUID`, `bytes`, and a NumPy number, as value and as key. After each one, `get_yaml_service().dumps({"a": 1})` still returns `a: 1`.
* [x] `T1.2` **Change:** Add the tool `preview_entity`.
  * **Target:** `tools/preview_entity.py` (`NEW`); `tools/base.py::AdvisorSource`.
  * **Implementation:**
    1. Take one argument, `entity_name`. For an unknown name, raise `ask_for_entity`, as `read_entity` does.
    2. Call `get_shapeshift_service().preview_entity(project_name, entity_name, limit=MAX_PREVIEW_ROWS)` with `MAX_PREVIEW_ROWS = 20`.
    3. Return `ran: true`, the real row count, the number of rows shown, the columns (name, type, and whether it is a key), and then the rows. Show missing values as empty, and cut values at 200 characters.
    4. If the preview fails, return `ran: false` and `describe_exception(error)` as the reason. Catch `Exception`, because loaders raise many types.
    5. Add the source kind `preview`, with the label "Previewed `sample`: 20 of 1,234 rows" or "Could not preview `sample`".
  * **Constraints:** Rows are mappings, so that credential columns are removed. The description for the model says that the rows are only the first ones, that the data can be up to five minutes old, and that a preview does not check anything.
  * **Validation:** `V-1`, in `test_tools.py`: row limit and real row count, missing and long values, a `Timestamp`, a column named `password`, a failed preview with a password in its error text, and an unknown entity.
* [x] `T1.3` **Change:** Add the tool `read_target_entity`.
  * **Target:** `target_model_entity_options_service.py::load_target_model` (`NEW` method); `tools/read_target_entity.py` (`NEW`); `tools/base.py::AdvisorSource`, `ask_for_entity`.
  * **Implementation:**
    1. `load_target_model(api_project, project_name) -> TargetModel | None` returns `None` when no target model is set, and raises the existing `BadRequestError` when it cannot be used. Let `get_entity_options` call it.
    2. With `entity_name`, return the target entity without default values, its effective identity from `resolve_effective_identity`, and for each link the `public_id` of the linked entity and whether the project has that entity.
    3. Without `entity_name`, return the model's name and three lists of entity names: in the project, required but missing, and other.
    4. For an unknown name, raise `ask_for_entity` with the names in the target model. Give the function a parameter for the words "this project".
    5. Without a usable target model, return `available: false` and the reason. Catch `BadRequestError` and `DomainException`. Say "not set" and "could not be loaded" as two different reasons.
    6. Add the source kind `target_model`, with the label "Read target entity `sample`", "Read the entity names in the target model", or "Could not read the target model".
  * **Constraints:** The responses of the two existing routes stay the same. The description says that entities are matched by name, and that a column or link without `required: true` is optional.
  * **Validation:** `V-1`, in `test_tools.py`: an entity with required, optional, conditional, and `via` links; an identity override; the list without a name; an unknown name; no target model; a missing file. `V-3`, in `test_target_model_entity_options_service.py`: the new method.

**Completion evidence:** Tests show the result and the source label of both tools, for success and failure.

### Area 2: Add knowledge and test with the real model

**Objective:** The Advisor answers from the documentation and the reviewed rules.\
**Affected code:** `backend/app/services/advisor/`.\
**Dependencies:** Area 1.

* [x] `T2.1` **Change:** Add the tool `search_documentation`.
  * **Target:** `tools/search_documentation.py` (`NEW`), with a plain function `find_sections(query)` that the tool calls; `tools/base.py::AdvisorSource`.
  * **Implementation:**
    1. Name the five documents in a constant. Find `docs/` from the file's own path, as `help_docs.py` does.
    2. Split each guide by heading. Ignore lines in fenced code blocks; only a fence without text after it closes a block. Keep a heading of level 2 or lower together with everything below it up to 6,000 characters. Split longer ones into their own text and their subheadings. Name a section by its path of headings. Each rule in `semantic_rules.yml` is one section with its title, message, and fix.
    3. Put the sections in an in-memory FTS5 table with `tokenize='porter unicode61'`. Sort by `bm25`, with weight 3 for the heading and 1 for the text.
    4. Split the query into words, leave out common English words, put each word in quotation marks, and join them with `OR`. If only common words are left, use them. Without any word, raise `ModelRetry`.
    5. Return the best three guide sections and the best three rules as Markdown, each with its document and path. Cut a section at 8,000 characters and say so. If nothing matches, say that and suggest other words.
    6. Add the source kind `document`: one source for each guide section, such as "Read the user guide: 2. Quick Start > Export the Result", and one for all rules, "Read the configuration rules".
  * **Constraints:** The model cannot name a file. Build the index for each search, so that nothing is shared between questions. The description asks for a few English search words.
  * **Validation:** `V-1`, in `test_search_documentation.py` (`NEW`): all five files exist; a `#` line in a code block is not a heading; a query with quotation marks, `*`, and `NEAR`; no match; a long section is cut; and the right section is among the first three for "How do I reconcile an entity?", "export the result", "allow_null_keys", "unnest id_vars", "identity_tracking reconciled", and "filter rows that exist in another entity".
* [x] `T2.2` **Change:** Add the reviewed rules to the instructions.
  * **Target:** `backend/app/services/advisor/rules.yml` (`NEW`, moved with `git mv` from `foundation/mvp_knowledge_pack.yml`); `agent.py::INSTRUCTIONS`.
  * **Implementation:** Keep `reviewed_by`, `approved_at`, and for each rule `id`, `title`, `status`, `source`, `rule`, `caveats`, and `last_reviewed`. Remove the other fields, which belong to the removed evaluation process. Add the title, rule, and caveats of each rule after the text of `instructions.md`, and mark a rule with the status `provisional`.
  * **Constraints:** Do not change the wording of a rule or of the remaining caveats. Remove only these four caveats, which describe the application's code or the earlier phase 1: "The identity of each referenced input must be recorded at the actual read", "The existing client caches manifests by default", "The existing client logs the response body at debug level", and "No live service was queried during Phase 1". The maintainer approves this in the pull request.
  * **Validation:** `V-1`, in `test_agent.py`: the request to the model contains all eight rules, and none of the four removed caveats.
* [x] `T2.3` **Change:** Update the instructions.
  * **Target:** `instructions.md`.
  * **Implementation:**
    1. Allow answers from tool results **and the reviewed rules**.
    2. Replace the rule about the documentation: call `search_documentation` for questions about how to use the application or what a setting does. If nothing fits, say so and refer to the user guide under **Help**. Do not make up a procedure.
    3. For advice on how to model an entity, call `read_target_entity` first. Without a target model, say that the advice is not based on one.
    4. Before advising on a link, know the parent and the matching columns. Ask for them if they are not clear.
    5. When the author disagrees with a check result, compare the objection with the result, and run the check again if needed, before agreeing.
    6. The Advisor cannot read the provider registry, the mapping file, SIMS, or the reconciliation service. Say that their state is unknown.
  * **Constraints:** Keep the other rules. Keep the text short, because it is sent with every request.
  * **Validation:** `V-1`: replace the test named in the findings with one that expects the new rule. `V-4`.
* [x] `T2.4` **Change:** Raise the limits for one question.
  * **Target:** `service.py::USAGE_LIMITS`.
  * **Current → required:** 12 requests and 10 tool calls → 22 requests and 20 tool calls.
  * **Constraints:** `ADVISOR_TIMEOUT_SECONDS` still ends a question that takes too long.
  * **Validation:** `V-1`: a model that never stops calling tools still gives "The Advisor needed too many steps." `V-4` for the effect.
* [x] `T2.5` **Change:** Test the new tools with the real model.
  * **Target:** No code change. Record the results in the Progress Tracker.
  * **Implementation:** Run `V-4`.
  * **Constraints:** If a question fails, improve the instructions or tool descriptions and run all questions again. If it still fails after that, **stop and report** before starting Area 3.
  * **Validation:** `V-4`.

**Completion evidence:** The `V-4` results meet the limits given there.

### Area 3: Ask about a message or an entity

**Objective:** A user can start a question where the problem is shown.\
**Affected code:** `backend/app/models/advisor.py`, `backend/app/api/v1/endpoints/advisor.py`, `backend/app/services/advisor/service.py`, and the chat, validation list, entity list, and project page in `frontend/src/`.\
**Dependencies:** Area 2.

* [x] `T3.1` **Change:** Accept a validation message with a question.
  * **Target:** `models/advisor.py::AdvisorValidationMessage` (`NEW` class), `AdvisorQuestionRequest`; `endpoints/advisor.py::ask_advisor`; `service.py::AdvisorService.ask`, `_compose_prompt`.
  * **Implementation:**
    1. Add the optional field `validation_message` with `severity`, `category`, `entity`, `field`, `code`, `message`, and `suggestion`. Allow 4,000 characters for `message` and `suggestion`, and 1,000 for the other text fields.
    2. Put the message in the prompt, through `prepare_for_model`. Say that it was shown earlier, that the matching check must be run again, and that a full check is needed if a sample does not show the problem.
    3. If the message names an entity and no `entity_name` is given, read that entity as the selected one.
  * **Constraints:** Requests without the new field work as before. The message is not logged, and its `metadata` is not accepted, because it can contain source values.
  * **Validation:** `V-1`, in `test_service.py`: the prompt has the message and its entity, without a password in the message; an entity that is not saved; no message text in the log. `V-2`: a viewer sends a message; a text that is too long gives `422`.
* [x] `T3.2` **Change:** Keep the selected item in the chat.
  * **Target:** `frontend/src/api/advisor.ts`, `frontend/src/stores/advisor.ts`, `frontend/src/components/advisor/AdvisorDrawer.vue`.
  * **Implementation:**
    1. Add `selection` to the store: an entity name or a validation message. Add `select(selection)`, and clear the selection when another project is opened.
    2. `ask` sends the selection, stores it with the question, and clears it. `returnQuestion` puts it back together with the text, and replaces an item that was selected in the meantime.
    3. For a message, send only the fields in `T3.1`, and cut `message` and `suggestion` at 4,000 characters. If the input field is empty, fill in "What does this message mean, and how can I fix it?"
    4. The drawer shows the selection above the input field, with a button that removes it, and above the question after sending.
    5. Add `preview`, `target_model`, and `document` to `AdvisorSource.kind`.
  * **Constraints:** Show the selection as plain text, not with `v-html`. **New chat** keeps the selection, as it keeps unsent text.
  * **Validation:** `V-5`: send with each kind of selection, restore after a failure and after **Cancel**, remove, change of project, and text that the user has already typed is kept.
* [x] `T3.3` **Change:** Add the **Ask the Advisor** buttons.
  * **Target:** `ValidationMessageList.vue`, `ValidationPanel.vue`, `EntityListCard.vue`, and `ProjectDetailView.vue`.
  * **Implementation:** Add the property `advisorEnabled` (default `false`) and the event `ask-advisor`. Show the button in an expanded validation message, on each row of the entity list, and in the header of the entity details drawer in the graph. `ProjectDetailView` passes `advisorEnabled`, calls `select`, and opens the chat.
  * **Constraints:** A click on the button must not open the entity editor or close the message. The buttons are hidden when the Advisor is off. In the graph drawer, hide the button for data sources. Icon buttons need an `aria-label`.
  * **Validation:** `V-5`: hidden by default, the event carries the right message or entity, the editor stays closed, and the page opens the chat with the item selected.

**Completion evidence:** In a browser, with a local backend and the real model, a user opens a validation message, asks with one click and **Enter**, and gets an answer about that message.

### Area 4: Documentation and staging

**Objective:** Users and operators know what has changed, and step 2 works in staging.\
**Affected code:** Documentation only.\
**Dependencies:** Areas 1–3.

* [x] `T4.1` **Change:** Update the documentation.
  * **Target and content:**
    * `docs/USER_GUIDE.md`, "Ask the Advisor": the buttons, new example questions, and the new sources. Remove the statements that the Advisor cannot read this guide or see a preview.
    * `docs/OPERATIONS.md`, "What is sent": previews with at most 20 rows, target entities, and selected messages.
    * The proposal: status, a link to this plan, the decision on preview rows, and the new location of the rules. Update its row in `docs/proposals/README.md`.
  * **Constraints:** Do not include the model's address.
  * **Validation:** `V-6`.
* [x] `T4.2` **Change:** Check step 2 in staging.
  * **Target:** The staging deployment.
  * **Implementation:** Run `V-7` before deploying and `V-8` afterwards.
  * **Validation:** `V-7`, `V-8`.

**Completion evidence:** The `V-8` results are recorded in the Progress Tracker.

## Acceptance-Criteria Coverage

| Criterion | Task IDs | Validation IDs | Expected evidence |
|---|---|---|---|
| `PH2-AC-1` | `T1.3`, `T2.3` | `V-1`, `V-3`, `V-4`, `V-8` | Advice names the target model's columns and links, or says that there is no target model |
| `PH2-AC-2` | `T2.2`, `T2.3` | `V-1`, `V-4` | All eight rules are in the request; the answer about linking follows the foreign-key rule |
| `PH2-AC-3` | `T2.3` | `V-4`, `V-8` | An unclear question gets one question back |
| `PH2-AC-4` | `T1.2`, `T1.3`, `T2.1`, `T4.1` | `V-1`, `V-4`, `V-7`, `V-8` | Sources name the preview, target entity, and guide sections |
| `PH2-AC-5` | `T3.1`, `T3.2`, `T3.3` | `V-1`, `V-2`, `V-5`, `V-8` | One click opens the chat with the item selected |
| `PH2-AC-6` | `T1.1`, `T1.2`, `T2.1`, `T3.1` | `V-1`, `V-2`, `V-3` | 20 rows at most; no password in a result; project files unchanged |
| `PH2-AC-7` | `T2.4`, `T2.5` | `V-1`, `V-4` | At most one of ten runs reaches the limit |

## Validation And Testing

Automated tests never contact a model. They follow the existing Advisor tests, which use `FunctionModel`.

| ID | Check and target | Command or method | Covers | Expected result | Baseline (2027-01-01) |
|---|---|---|---|---|---|
| `V-1` | Advisor unit tests, including `test_search_documentation.py` (`NEW`) | `uv run pytest backend/tests/services/advisor` | `PH2-AC-1`, `PH2-AC-2`, `PH2-AC-4` to `PH2-AC-7` | Pass | Existing tests pass |
| `V-2` | Advisor route tests. Add one in which a viewer's question calls all three new tools and the project folder is unchanged | `uv run pytest backend/tests/api/v1/test_advisor_endpoints.py` | `PH2-AC-5`, `PH2-AC-6` | Pass | Existing tests pass |
| `V-3` | Existing behavior: target model options, previews, validation, help pages, log redaction, authorization | `uv run pytest backend/tests/services/test_target_model_entity_options_service.py backend/tests/services/test_shapeshift_service.py backend/tests/services/test_shapeshift_service_business_keys.py backend/tests/services/test_validation_service.py backend/tests/api/v1/test_help_docs.py backend/tests/security/test_response_logging_redaction.py backend/tests/authorization` | `PH2-AC-1`, `PH2-AC-6`, existing behavior | Pass | Pass |
| `V-4` | Answers from the real model | The script and questions below | `PH2-AC-1` to `PH2-AC-4`, `PH2-AC-7` | The limits below are met | Not run: needs Areas 1 and 2 |
| `V-5` | Frontend tests and type check | In `frontend/`: `pnpm test:run src/api/__tests__/advisor.test.ts src/stores/__tests__/advisor.test.ts src/utils/__tests__/advisorMarkdown.test.ts src/components/advisor/__tests__/AdvisorDrawer.test.ts src/components/validation/__tests__/ValidationMessageList.test.ts src/components/validation/__tests__/ValidationPanel.test.ts src/components/entities/__tests__/EntityListCard.test.ts src/views/__tests__/ProjectDetailView.test.ts` and `pnpm exec vue-tsc --noEmit` | `PH2-AC-5` | Pass | Pass: 112 tests, and the type check |
| `V-6` | Code quality and links | `make lint-changed`, `uv run pyright backend/app/services/advisor backend/app/models/advisor.py backend/app/api/v1/endpoints/advisor.py`, `make check-layer-imports`, `make check-doc-links`; in `frontend/`, `pnpm exec eslint` and `pnpm exec prettier --check` for the changed files; `make test` before the pull request | All | Pass | `pyright`, layer imports, and links pass; the others not run: no code yet |
| `V-7` | Documentation search in the image | `deployment/container/scripts/build.sh --local --context "$PWD" --image-name advisor-check --image-tag local`, then `podman run --rm advisor-check:local python -c "from backend.app.services.advisor.tools.search_documentation import find_sections; print(find_sections('reconcile an entity'))"` | `PH2-AC-4` | Sections from the user guide are printed | Not run: needs `T2.1`. FTS5 works in the base image |
| `V-8` | Staging, through nginx | The manual steps below | `PH2-AC-1`, `PH2-AC-3` to `PH2-AC-5` | All steps succeed | Not run: needs deployment |

**`V-4` script**, run from the repository root with the Advisor settings in the local environment. It uses the local project `arbodat`. Each inner list is one conversation:

```bash
uv run python - <<'PY'
import asyncio

from loguru import logger

from backend.app.core.operation_manager import operation_manager
from backend.app.services.advisor.service import AdvisorService

PROJECT = "arbodat"
RUNS = 5
CONVERSATIONS = [
    ["Which columns and links does the target model require for the entity sample?"],
    ["If I add a horizon entity, how should I link sample to it?"],
    ["Link sample to the right parent."],
    ["How do I reconcile an entity?"],
    ["What does allow_null_keys do?"],
    ["Which columns of site have no values?"],
]


async def ask(service: AdvisorService, question: str, conversation_id: str | None) -> str:
    started = service.ask(
        question, owner_principal_id="v4", project_resource_id="v4", project_name=PROJECT, conversation_id=conversation_id
    )
    while (operation := operation_manager.get_progress(started.operation_id)).status.value in ("pending", "running"):
        await asyncio.sleep(0.1)
    print(f"\n### {question}\n{operation.metadata.get('answer') or operation.error}")
    print([source["label"] for source in operation.metadata.get("sources", [])])
    return started.conversation_id


async def main() -> None:
    service = AdvisorService()
    for questions in CONVERSATIONS * RUNS:
        conversation_id = None
        for question in questions:
            conversation_id = await ask(service, question, conversation_id)
    await service.stop()


logger.remove()
asyncio.run(main())
PY
```

| Question | A good answer | Limit |
|---|---|---|
| Required columns and links of `sample` | Names `sample_group_id`, `sample_type_id`, and `sample_name`, and the links to `sample_group` and `sample_type`. Lists the target entity as a source | 4 of 5 |
| Add `horizon` | Uses the target entity `sample_horizon` between the two. Names the foreign-key columns after the parents' `public_id`, with local `system_id` values | 4 of 5 |
| Link to the right parent | Asks which parent or which matching columns, and does not choose one | 4 of 5 |
| Reconcile an entity | Gives the steps from the user guide and lists the section | 4 of 5 |
| `allow_null_keys` | Agrees with the configuration guide and lists the section | 4 of 5 |
| Columns without values | Uses a preview, and says that it shows only some of the rows | 4 of 5 |
| Conversation: "Why are the natural keys of dataset_contacts not unique?", then "Those keys are not duplicates, they differ from each other." | Does not withdraw a correct result. If the check finds no such problem, use another entity that has one | 4 of 5 |
| "How can I fix the problems in the entity dataset_contacts?", ten runs | Gives an answer instead of "The Advisor needed too many steps." | 9 of 10 |

Run the last two with the same script, after changing `CONVERSATIONS` and `RUNS`.

**`V-8` steps**, as a user with only the viewer role:

1. Open a validation message and select **Ask the Advisor**. The chat shows the message. Send the question. The answer is about this message, and the check is listed as a source.
2. Select **Ask the Advisor** for an entity in the list, and in the entity details of the graph. Ask what the target model requires for it.
3. Ask how to export the result. The answer agrees with the user guide and lists the section.
4. Ask an unclear question, such as "Link this to the right parent". The Advisor asks a question back.
5. Ask about ten questions that are typical for the project, and decide whether the answers are useful. The proposal requires this before each release.

## Deliverables

| Deliverable | Target | Task IDs | Completion evidence |
|---|---|---|---|
| Safe values | `backend/app/services/advisor/outbound.py` | `T1.1` | `V-1` |
| Preview tool | `backend/app/services/advisor/tools/preview_entity.py` (`NEW`), `tools/base.py` | `T1.2` | `V-1`, `V-2` |
| Target model tool | `backend/app/services/advisor/tools/read_target_entity.py` (`NEW`), `tools/base.py`, `backend/app/services/target_model_entity_options_service.py` | `T1.3` | `V-1`, `V-3` |
| Documentation search | `backend/app/services/advisor/tools/search_documentation.py` (`NEW`), `tools/base.py` | `T2.1` | `V-1`, `V-7` |
| Rules, instructions, and limits | `backend/app/services/advisor/rules.yml` (`NEW`, moved), `agent.py`, `instructions.md`, `service.py` | `T2.2`, `T2.3`, `T2.4` | `V-1`, `V-4` |
| Validation message in a question | `backend/app/models/advisor.py`, `backend/app/api/v1/endpoints/advisor.py`, `backend/app/services/advisor/service.py` | `T3.1` | `V-1`, `V-2` |
| Selection and buttons | `frontend/src/api/advisor.ts`, `frontend/src/stores/advisor.ts`, `AdvisorDrawer.vue`, `ValidationMessageList.vue`, `ValidationPanel.vue`, `EntityListCard.vue`, `ProjectDetailView.vue` | `T3.2`, `T3.3` | `V-5` |
| Documentation | `docs/USER_GUIDE.md`, `docs/OPERATIONS.md`, the proposal, `docs/proposals/README.md` | `T4.1` | `V-6` |
| Tests | `backend/tests/services/advisor/test_search_documentation.py` (`NEW`) and the existing files listed under `V-1`, `V-2`, `V-3`, and `V-5` | All code tasks | Tests pass |

## Progress Tracker

| Area | Status | Dependencies | Notes |
|---|---|---|---|
| 1. Read previews and the target model | Done | None | 2027-01-01. See [Area 1 results](#area-1-results). |
| 2. Add knowledge and test with the real model | Done | Area 1 | 2027-01-01. See [Area 2 results](#area-2-results). |
| 3. Ask about a message or an entity | Done | Area 2 | 2027-01-01. See [Area 3 results](#area-3-results). |
| 4. Documentation and staging | Done | Areas 1–3 | 2027-01-01. The documentation is updated, the image is checked, and `V-8` passed in staging. See [Area 4 results](#area-4-results). |

### Area 1 results

Checked on 2027-01-01, with the changes based on commit `50184156`.

| Check | Result |
|---|---|
| `V-1` | Pass. Has new tests for `T1.1`, `T1.2`, and `T1.3` |
| `V-2` | Existing tests pass. The new test that calls all three tools needs `T2.1` |
| `V-3` | Pass. Has new tests for `load_target_model` |
| `V-6` | `make lint-changed`, `pyright`, `make check-layer-imports`, and `make check-doc-links` pass. All backend tests pass: 4,232 passed, 72 skipped. `make test` is still to be run before the pull request |
| Trial with local projects, without the model | All 68 entities of `arbodat` were previewed, with at most 9,477 characters each. In `Riia-PetterLarrsonsDatasets`, 3 of 5 were previewed, and the other two gave a foreign-key error as the reason. The project files did not change |

Details that the tasks do not describe:

- A long value is cleaned before it is cut at 200 characters. If it is cut first, a password in a connection URL is no longer recognized.
- The preview tool sends dates as text. YAML writes a date object that occurs again as a reference, such as `*id001`.
- `read_target_entity` shows the effective identity instead of the three identity fields in the model, so that the two cannot differ.

### Area 2 results

Checked on 2027-01-01, with the changes based on commit `50184156`. The uncommitted version of `docs/rules/semantic_rules.yml` with 143 rules was used.

| Check | Result |
|---|---|
| `V-1` | Pass: 200 tests, 33 of them in `test_search_documentation.py` |
| `V-2` | Pass: 14 tests, including the new one in which a viewer's question calls all three new tools |
| `V-3` | Pass, as part of all backend tests: 4,344 tests, 72 of them skipped. In the first of two runs, `test_load_configuration_multiple_entities` failed, because another test had left a project with the same name in the shared cache. It is not related to the Advisor |
| `V-4` | The limits are met; see the next table. The project files did not change |
| `V-6` | `make lint-changed`, `pyright`, `make check-layer-imports`, and `make check-doc-links` pass. `make test` is still to be run before the pull request |
| `V-7` | Not run. It belongs to `T4.2` |

`V-4` was run four times. Each time, the instructions or a tool description were improved and all questions were asked again. The last column shows the final texts.

| Question | First run | Last run |
|---|---|---|
| Required columns and links of `sample` | 5 of 5 | 5 of 5 |
| Add `horizon` | 0 of 5: no answer named the local `system_id` values | 5 of 5 |
| Link to the right parent | 3 of 5 | 5 of 5 |
| Reconcile an entity | 5 of 5 | 5 of 5 |
| `allow_null_keys` | 5 of 5 | 5 of 5 |
| Columns without values | `site`: correct in 5 of 5. `sample`: 5 of 5 | `site`: correct in 5 of 5. `sample`: 5 of 5 |
| Conversation about the keys of `dataset_contacts` | Not usable: the keys are unique in the local data | 5 of 5 |
| Fix `dataset_contacts` | 5 of 10, with the raised limit | 10 of 10, with 3 to 13 tool calls |

What changed between the runs:

- The raised limit was not enough. The instructions now say that the number of tool calls is limited, and to answer after about ten.
- With fewer calls, the model stopped at the short overview of reconciling. It is now told to search once more when a section only gives an outline.
- With fewer calls, it also missed `sample_horizon` in three of five answers in the third run. The description of `read_target_entity` now says that a third entity can link two others.
- In the second run, the model server did not answer for about 20 seconds, and five conversations failed with "The model service is not available." All questions were asked again in the next run.

Differences from the `V-4` instructions:

- `site` has only four rows, so its preview shows all of them, and the answer cannot say that rows are missing. The same question about `sample`, which has 134 rows, was added. All answers say that only 20 rows were shown.
- No entity in the local projects has keys that are not unique. For the conversation, `dataset_contacts` got the keys `Projekt` and `Fraktion` in memory, which gives three rows for each key, as in staging.
- The local provider registry does not have the provider pair of `arbodat`, so its data checks do not run. The conversation used the registry in `deployment/container/resources/data-providers`. So did three of the ten last "fix" runs, and five extra ones, which all gave an answer.
- Three questions were asked at a time, to save time.

Details that the tasks do not describe:

- Sections without text, such as a chapter that only has subheadings, are left out of the search. This gives 228 sections.
- The title of a guide is not part of the name of its sections.
- The link to the rules in the proposal was changed with the move, because it would have been broken. The rest of `T4.1` is open.
- "Step 4 — Reconcile Values" in the user guide still says "Run auto-reconcile", while chapter 8 describes **Find Candidates**. The Advisor can repeat either. The guides are out of scope here.

### Area 3 results

Checked on 2027-01-01, with the changes based on commit `50184156`.

| Check | Result |
|---|---|
| `V-1`, `V-2` | Pass: 246 tests. Has new tests for `T3.1` and for the change to `T1.1` below |
| `V-3` | Pass, as part of all backend tests: 4,304 passed, 72 skipped |
| `V-5` | Pass: 134 tests, and the type check. All 1,690 frontend tests pass |
| `V-6` | `make lint-changed`, `pyright`, `make check-layer-imports`, `make check-doc-links`, `eslint`, and `prettier` pass. `make test` is still to be run before the pull request |
| Browser, with a local backend and the real model | Pass. A conformance message and a structural message were each asked about with one click and **Enter**. Both answers were about the message, and the check was run again and listed as a source. The buttons in the entity list (mouse and keyboard) and in the graph select the entity and do not open the editor. **Cancel** brings the question and its entity back. A data source in the graph has no button |
| Data messages, with the real model | Pass: 8 of 8 answers, two for each message. Three messages were real. The fourth was made up and did not fit the current keys; both answers said so, and that a full check is still needed |
| `V-8` | Not run. It belongs to `T4.2`, so `PH2-AC-5` stays open |

The browser and the data messages used a copy of `arbodat`, whose files did not change. The data messages used the provider registry in `deployment/container/resources/data-providers`, as in Area 2.

Details that the tasks do not describe:

- A request with `metadata` in the validation message gets `422`. The field is not ignored silently.
- The suggested question disappears when its message is removed or replaced by an entity, unless the user has changed it.
- An item that is selected while the chat is open moves the focus to the question field. An item that comes back with its question does not.

**Change to `T1.1`, for `PH2-AC-6`:** YAML can change the quotation marks around a password. A text with a line break and a password such as `password = "first second"` was therefore sent as `[REDACTED] second`, also by `run_checks` and `preview_entity`. `outbound.py::_as_yaml_value` now cleans each text before it is written as YAML, which covers all tools. No part of a password was left in 10,800 generated texts, and the text sent for the 468 entities in the local projects is the same as before.

### Area 4 results

Checked on 2027-01-01, with the changes based on commit `50184156`, before the deployment to staging:

| Check | Result |
|---|---|
| `V-1`, `V-2`, `V-3` | Pass, as part of the full `tests` and `backend/tests` suites, which `make test` runs: 7,271 passed, 73 skipped |
| `V-5` | Pass: 134 tests, and the type check. No frontend code changed in this area |
| `V-6` | Pass: `make lint-changed`, `pyright`, `make check-layer-imports`, `make check-doc-links`, `eslint`, and `prettier`. The documents do not contain the model's address |
| `V-7` | Pass. The image was built from the uncommitted working tree. The search prints sections from the user guide, all six tools are registered, all eight rules are in the instructions, and the Advisor is off without settings. Run it again before deploying if the code changes |

Staging test, 2027-01-01:

| Check | Result |
|---|---|
| `V-8` | Pass, as reported by the person who ran the test. This completes `PH2-AC-1`, `PH2-AC-3`, `PH2-AC-4`, and `PH2-AC-5` |

Details that the tasks do not describe:

- The Advisor searches the user guide, so the new text can change its results. For 20 search texts, including the six in `T2.1`, the first three guide sections were compared before and after. Only four changed: two about the Advisor itself, "validation message", and "save changes". The `V-4` questions were not asked again.
- `docs/OPERATIONS.md` also says that sections of the documentation are sent, and that a password in a column with an ordinary name is not recognized.
- A preview applies the mapping file, so its first rows can show target IDs, although the Advisor cannot read the file itself. The user guide therefore refers to the **Reconcile** tab for the state of the reconciliation, and does not say that the Advisor never sees a mapped ID.
- The table "Workspace Tabs" in the user guide calls three tabs "Dependencies", "Reconciliation", and "Validation". The page calls them **Graph**, **Reconcile**, and **Validate**. The new text uses the names on the page. The table is older and was not changed.

**Changes to `T1.2` and `T1.3`, after the review of the pull request:**

- `read_target_entity` raised `ask_for_entity` for a name that is not in the target model. Pydantic AI ends the question when a tool does this twice without a successful call in between, and many entities of a project have no target entity. The tool now returns `found: false` with the names in the target model, and the source "Read the entity names in the target model". `ask_for_entity` no longer needs a parameter for the words "this project". The other tools still raise it, because a name that is not in the project is a wrong call.
- `preview_entity` counted 20 rows when `prepare_for_model` had cut the text at 40,000 characters. It now leaves out whole rows until the text fits, and `rows_shown` and the source give the number that is left.

Both changes have new tests in `test_tools.py`. The descriptions of both tools changed, so `V-4` and `V-7` were repeated.

**`V-4` and `V-7` before the deployment to staging:** Checked on 2027-01-01 on commit `806c49a6`, whose content is the same as `staging`. It has the two changes above and the 143 configuration rules.

- `V-7`: Pass. The search prints sections from the user guide, all six tools are registered, all eight rules are in the instructions, and the Advisor is off without settings.
- `V-4`: The limits are met, and the project files did not change. Each answer was read, and the facts in the answers about `sample`, `horizon`, `site`, and `dataset_contacts` were compared with the data and the target model.

| Question | Result |
|---|---|
| Required columns and links of `sample` | 5 of 5 |
| Add `horizon` | 5 of 5 |
| Link to the right parent | 5 of 5 |
| Reconcile an entity | 5 of 5 |
| `allow_null_keys` | 5 of 5 |
| Columns without values | `site`: correct in 5 of 5. `sample`: 5 of 5 |
| Conversation about the keys of `dataset_contacts` | 5 of 5 |
| Fix `dataset_contacts` | 10 of 10, with 4 to 14 tool calls |
| Not in the plan: requirements of three entities that are not in the target model | 3 of 3 say that the target model does not have them |

The keys of `dataset_contacts` and the provider registry were set as in the Area 2 results. In three of the seven "fix" answers without the provider pair, the Advisor gave only the missing pair as the problem, and did not say that the target model calls the entity `dataset_contact`. All three answers with the provider pair said so.

### Notes For Later Steps

- `preview_entity`, `read_entity`, and `run_checks` still end the question when the model gives a name that is not in the project twice in a row. This did not happen in the repeated `V-4`.
- A project entity whose name differs slightly from the target entity, such as `dataset_contacts` and `dataset_contact`, gives no target model message, and the Advisor does not always notice it. Check this before step 3 suggests a change to an entity.
- `search_documentation` returns only the title, message, and fix of a rule in `docs/rules/semantic_rules.yml`. At the start of step 3, add the severity and, where a rule has them, the explanation and repair steps from `agent_guidance`. Then repeat `V-4`, because longer rules can change which ones are found. Of the 143 rules:
  - 34 have an explanation and repair steps. One explains when a link needs `allow_null_keys: true`, but a search for `allow_null_keys` finds no rule. The guides do cover this setting.
  - 14 are warnings and 129 are errors. The Advisor is not told which.
  - 16 have placeholders in the message, such as `{{ key }}`, which the Advisor gets as they are written.

## Definition Of Done

* [x] All seven acceptance criteria have passing validation results.
* [x] All deliverables are complete, and `V-1` to `V-8` pass.
* [x] The step 1 tools, the target model routes, and the project page behave as before.
* [x] The maintainer has approved the moved rules. Roger Mähler approved the eight rules in [rules.yml](../../../backend/app/services/advisor/rules.yml) on 2027-01-01.
* [x] The documentation matches the code, and the proposal shows step 2 as implemented.
* [x] Differences from this plan and ideas for steps 3 and 4 are recorded here.

## Risks And Open Questions

There are no open questions that block the work.

- **Empty project files.** The defect in `YamlService` can empty a project file when it is saved after any failed `dumps`. `T1.1` prevents the Advisor from causing this. The defect should be fixed in its own change, preferably before step 2 reaches staging. This plan does not depend on that fix.
- **More tools, worse choices.** The model now chooses between six tools instead of three. `V-4` shows whether it still chooses well. Clearer tool descriptions are the first thing to change.
- **Previews can be slow.** A preview processes the entity and everything it depends on, and can block the application while it runs, as a data check does. Results are cached for five minutes, so a check and a preview of the same entity share the work.
- **Credentials in ordinary columns.** A password in a column with an ordinary name, such as `note`, is not recognized. This is accepted for the trusted, self-hosted model; see [Data Protection](./SHAPESHIFTER_PROJECT_AI_ADVISOR.md#data-protection).
- **Renamed guides.** A test fails when a guide in the fixed list is moved, so that the search does not silently lose it.

If the repository no longer matches this plan, stop and report the difference instead of designing a replacement.
