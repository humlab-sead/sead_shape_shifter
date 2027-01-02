# AI Project Advisor

## Status

- Approved December 31, 2026. All four steps are implemented and passed their tests in staging, steps 1 and 2 on January 1, 2027, and steps 3 and 4 on January 2, 2027.
- Scope: a project chat in Shape Shifter that explains problems, gives modelling advice for SEAD, and suggests entity changes
- Goal: help project authors fix and improve a project without needing expert knowledge of every part of the system
- Revised: December 31, 2026. This version replaces the earlier proposal and its phase and task plans, which have been removed. The acceptance criteria are renumbered.
- Task plan for step 1: [Working chat](./SHAPESHIFTER_PROJECT_AI_ADVISOR_PHASE_1_TASK_PLAN.md)
- Task plan for step 2: [Useful advice](./SHAPESHIFTER_PROJECT_AI_ADVISOR_PHASE_2_TASK_PLAN.md)
- Task plan for step 3: [Suggested changes](./SHAPESHIFTER_PROJECT_AI_ADVISOR_PHASE_3_TASK_PLAN.md)
- Task plan for step 4: [Investigation](./SHAPESHIFTER_PROJECT_AI_ADVISOR_PHASE_4_TASK_PLAN.md)

## Summary

Add an **Advisor** chat to the project page. A project author asks a question in plain language. The Advisor looks at the project with a small set of read-only tools, runs the existing checks when needed, and answers with a list of what it looked at. In a later step it can suggest a change to an entity, which the author reviews and saves in the normal entity editor.

The Advisor is built with **Pydantic AI** and uses a trusted, self-hosted language model. Most of its tools are thin wrappers around services that Shape Shifter already has, so the work is mainly to connect them and build a good chat.

Deliver it in four steps. Each step gives users something they can use. The first step is a small working chat against the real model, because that exposes the main technical problems early.

## Problem

To fix or improve a project, an author has to combine several kinds of knowledge:

- the YAML configuration rules and the order of the pipeline stages
- validation results and entity dependencies
- the source data
- the target model and SEAD's rules for identities, shared metadata, and relationships

The editor reports errors but does not explain them in terms of the author's project. A valid configuration can still be a poor fit for SEAD. A message can also be misleading. Two real cases:

- **A false alarm.** A check reported a column conflict that was not real, because it treated the input columns listed in `unnest.id_vars` as output columns.
- **A larger problem than reported.** A foreign-key check reported one orphaned value. In fact, the whole column held business codes where local identities were expected. Eleven codes happened to match an identity and joined to the wrong rows; only the twelfth was reported.

Today, authors need help from a maintainer with these questions. General AI chat tools do not see the project and tend to invent YAML fields and SEAD rules.

## Scope

1. A chat for one project at a time, opened from the project page, a validation message, or an entity.
2. Explanations of validation messages, entities, dependencies, and cycles.
3. Advice on modelling and next steps, based on the project, its target model, and the Shape Shifter documentation.
4. Suggested changes to one entity at a time, checked before they are shown and saved only by the user.
5. Deeper investigation of foreign-key warnings and possible false alarms.

## Non-Goals

- Changing or saving a project without the user doing it in the editor.
- Allocating identities or deciding SEAD policy.
- Running code written by the model, or giving it shell or general file access.
- Access for external coding agents. They can keep using the [`review-shapeshifter-configuration` skill](../../../.agents/skills/review-shapeshifter-configuration/SKILL.md).
- Storing conversations permanently.
- Sending project content to an external model provider. That needs a separate decision; see [Data Protection](#data-protection).

## Current Behavior

Shape Shifter already has most of what the Advisor needs:

| Need | Existing code |
|---|---|
| Read the project with directives such as `${ENV_VAR}` left as written | `ProjectService.load_project` |
| Dependencies and cycles | `DependencyService.analyze_dependencies` |
| Structural, target-model, and data checks | `ValidationService`; `validate_project` also accepts a configuration held in memory |
| Entity data after all transformations | `ShapeShiftService.preview_entity`, with a row limit; `override_config` previews an unsaved entity |
| Foreign-key warning diagnosis | `IntegrityTroubleshooterService` and `LinkTroubleshooterService` |
| Removing credentials from error text | `backend/app/utils/safe_logging.py` |
| Temporary storage tied to a user and a project | the context store used by the link troubleshooter |
| Documentation and framework source | `docs/` and `src/` are included in the container image |

Step 1 has added the chat and the first three tools: project overview, read entity, and run checks. Step 2 has added three more, preview entity, read target entity, and search documentation, and also the reviewed rules and the **Ask the Advisor** buttons. Step 3 has added a tool that checks a suggested change to one entity, a card in the chat that shows the difference, and a way to open the suggestion in the entity editor as an unsaved change. Step 4 has added two tools: one repeats the check of a link on all rows and counts the rows that a warning affects, and the other reads the code of the check behind a message.

## Proposed Design

### What the user can do

| Capability | Example question | Step |
|---|---|---|
| Explain | "Why is this entity failing validation?" | 1 |
| Advise | "If I add a site entity, how should sample link to it?" | 2 |
| Suggest a change | "Fix the foreign key on this entity." | 3 |
| Investigate | "Is this warning real, and how many rows does it affect?" | 4 |

When a question is unclear, the Advisor asks one short question back. For example, "Link sample to the right parent" should lead to a question about which parent and which matching columns.

### How it works

```mermaid
flowchart LR
    user[Project author] --> chat[Advisor chat]
    chat --> agent[Advisor service<br/>Pydantic AI agent]
    agent <--> model[Self-hosted model]
    agent --> tools[Read-only tools]
    tools --> services[Existing services]
    agent --> answer[Answer and sources]
    answer --> chat
    answer -. "Suggested change" .-> editor[Entity editor]
    editor -. "User saves" .-> project[Project YAML]

    classDef person fill:#e8f0fe,stroke:#6283b8,color:#1f2937;
    classDef app fill:#e5f4ec,stroke:#5a9b71,color:#1f2937;
    classDef data fill:#f3eefb,stroke:#8b73ad,color:#1f2937;

    class user person;
    class chat,agent,tools,answer,editor app;
    class model,services,project data;
```

Pydantic AI runs the exchange between the model and the tools. It also provides typed tool arguments, limits on requests and tool calls, progress events, and test models that work without a network.

Each question starts with the user's text, a short project overview, and the selected entity or validation message. The model fetches anything else through tools.

The answer is ordinary Markdown text. The application adds a **Sources** list built from the tool calls that actually ran, such as "Checked `sample`: data checks, sample mode". The model does not write this list.

### Tools

| Tool | Returns | Step |
|---|---|---|
| Project overview | Entities, dependencies, cycles, target model name, provider pair | 1 |
| Read entity | Saved YAML for one entity and its direct relationships | 1 |
| Run checks | Current structural, target-model, or data check results, and what was checked | 1 |
| Preview entity | Columns, types, row count, and at most 20 rows | 2 |
| Read target entity | Required columns, foreign keys, and names from the project's target model | 2 |
| Search documentation | Matching sections from a fixed list of guides | 2 |
| Suggest entity change | A checked draft of one entity | 3 |
| Diagnose link | Results from the existing foreign-key troubleshooters | 4 |
| Read check source | The code of the check that produced a message | 4 |

The Advisor runs checks when a question needs them. It does not reuse older results, so there is no need to track which version of the project an earlier result belongs to.

The project is fixed by the application for each conversation. The model cannot choose another project, and no tool can save anything. A conversation is removed two hours after its last question.

### Suggested changes

1. The model drafts a new configuration for one entity.
2. The application validates an in-memory copy of the project that contains the draft, and previews the entity using the draft. If this fails, the model gets the errors and may try again within the question's limits.
3. The chat shows the difference from the saved entity, together with the check results.
4. **Open in editor** loads the draft into the entity editor as an unsaved change.
5. The user reviews, adjusts, and saves it as usual.

Saving therefore uses the existing editor, permissions, and validation. The Advisor needs no approval records or save endpoint of its own.

### Knowledge

The Advisor's instructions include a short set of reviewed rules. These are the eight rules in [rules.yml](../../../backend/app/services/advisor/rules.yml), which cover validation results, directives, identities and foreign keys, target models, provider pairs, materialized entities, SIMS, and reconciliation. The file is in the backend, so that it is part of the application.

Three rules from the earlier work are important for correct answers:

- A check that did not run has not passed.
- A sample does not show that all data is correct.
- Information that is unavailable is not the same as information that does not exist.

Longer guidance comes from the documentation search. The first list of documents is the configuration guide, target model guide, user guide, glossary, and `docs/rules/semantic_rules.yml`.

### Model and provider

An administrator configures one OpenAI-compatible endpoint, a model name, and optional credentials in the backend settings. The Advisor is turned off when no endpoint is set. If the endpoint does not respond, the user gets a clear message. There is no fallback to another provider.

### Data Protection

The configured provider is self-hosted and trusted, so project content, including at most 20 rows of each preview, may be sent to it. These rules apply:

1. **Credentials are never sent.** Tools read YAML with directives unresolved, do not expose data source connection settings, and clean error text with the existing helpers.
2. **One function prepares everything that is sent to the model.** It removes credentials and limits size. If the provider is later changed to one that is not self-hosted, stricter filtering is added in this one place, after a new decision on what may be sent.
3. **Access follows the project.** Asking a question requires the same project read permission as preview and validation.
4. **Conversations stay in memory.** They belong to one user and one project, expire after a period without use, and are lost when the application restarts. Logs record timing, token counts, and tool names, not content.
5. **Project text is treated as data.** Text in a project could try to instruct the model. Because the tools are read-only and tied to one project, the worst result is bad advice, not a changed project or access to another one.

### User interface

A drawer on the project page keeps the chat visible next to the entities, validation results, and YAML. **Ask the Advisor** buttons on validation messages and entities open it with that item selected. While waiting, the user sees what the Advisor is doing, such as "Running data checks for `sample`", and can cancel.

## Early Hurdles

These are the problems most likely to cause delays. All of them should be handled in step 1 unless noted.

| Hurdle | What we know | What to do |
|---|---|---|
| The model may be poor at calling tools | Tool calling has not been tried with the current model, `Mistral-5-Nano-Preview`. The whole design depends on it. | Try this first, with one real question and one tool. If it does not work, change the model or its server settings. |
| Slow answers | The server reports `high` as the default reasoning effort and has four slots. | Make reasoning effort a setting and start with `low`. Show progress, and limit the number of questions running at once. |
| Pydantic AI is missing from the container | The image installs only the `api` extra; Pydantic AI is in a separate optional extra. | Move it to `api` and build the image early. |
| Showing progress in the browser | The browser's `EventSource` supports only GET requests, and nginx buffers responses by default. | Reuse the reconciliation approach: one request starts the work and a second one streams progress. Send the answer when it is complete, not word by word. |
| One question can slow down other users | The application runs as one process, and some checks block it while they run. | Limit tool calls and total time per question. Use sample mode for data checks unless the user asks for a full check. |
| Too much text for the model | Project files are up to 79 KB and the configuration guide is 191 KB. | Send only the overview and the selected item at the start. Return documentation by section. |
| Unsaved edits | The validation routes check the saved project. | When there are unsaved edits, tell the user that the Advisor sees only the saved version. |
| "No errors" is misread as "all is well" | A validation result does not list which checks ran. | The check tool returns the mode, entities, and checks requested. The instructions tell the model to state these limits. |
| Drafts that lose settings (step 3) | The model may leave out parts of an entity when it rewrites it. | Always show the difference from the saved entity, and highlight removed settings. |

## Risks And Tradeoffs

- **Wrong advice.** The model can still misread a result. The sources list, the unchanged validation messages next to the chat, and checked drafts make errors easier to notice, but do not remove them. The chat is labelled as advice.
- **A small model limits quality.** If answers are not useful enough, a larger self-hosted model is the first thing to try. The model is a setting, so this needs no code change.
- **Unencrypted connection.** The current model endpoint uses plain HTTP on the university network. Real project content would be readable to anyone who can watch that traffic. This is accepted for a trusted network, but HTTPS is preferred if the server can offer it.
- **Lost conversations.** Keeping them in memory avoids storage and retention rules, but a restart clears them.
- **Outdated rules.** Review the short rule set when the identity or target-model documentation changes.

## Testing And Validation

- Automated tests use Pydantic AI's test models and make no network calls. They cover project access, credential removal, limits, cancellation, provider failure, and the fact that no tool can save.
- Before each step is released, a maintainer asks about ten typical questions on a real project and decides whether the answers are useful. The questions in this proposal and in [mvp_scenarios.yml](./foundation/mvp_scenarios.yml) are a starting point. There is no scoring system.

## Acceptance Criteria

- `P-AC-1` A user with read access to a project can ask about the project, an entity, or a validation message and get an answer based on the current saved project.
- `P-AC-2` Each answer lists the entities, checks, and documents the Advisor used, taken from the tool calls that ran.
- `P-AC-3` When a question lacks necessary information, the Advisor asks for it instead of guessing.
- `P-AC-4` Modelling advice uses the project's own target model and the reviewed rules.
- `P-AC-5` A suggested change is validated and previewed before it is shown, opens in the entity editor as an unsaved change, and is saved only by the user.
- `P-AC-6` The Advisor can use the foreign-key troubleshooters to say whether a warning is reproduced and how many rows it affects, and can cite the check that produced a message.
- `P-AC-7` Credentials and resolved environment values are never sent to the model or written to logs. Requests go only to the configured provider.
- `P-AC-8` A conversation cannot read another project or another user's conversation, and no Advisor tool changes project files, source data, or mappings.
- `P-AC-9` The user sees progress and can cancel. Reaching a limit or losing the provider gives a clear message.

## Recommended Delivery Order

Each step has one task plan, written when the step starts. No separate phase plan is needed.

1. **Working chat.** Provider settings, the chat drawer, progress, and the first three tools, running in staging against the real model. Covers `P-AC-1`, `P-AC-2`, `P-AC-7`, `P-AC-8`, and `P-AC-9`.
2. **Useful advice.** Preview, target model, documentation search, the reviewed rules, and the **Ask the Advisor** buttons. Covers `P-AC-3` and `P-AC-4`.
3. **Suggested changes.** Checked drafts that open in the entity editor. Covers `P-AC-5`.
4. **Investigation.** Foreign-key diagnosis and reading the source of a check. Covers `P-AC-6`.

Stop after any step if the result is good enough. Let user feedback from steps 1 and 2 decide whether step 3 or step 4 comes first.

## Open Questions

1. How many preview rows may be sent to the model? Decided January 1, 2027: at most 20 for each preview.
2. Should everyone with project read access have the Advisor from the start, or a small test group first? Decided January 2, 2027: everyone with project read access, also in production.

## Final Recommendation

Build the Advisor with Pydantic AI on top of the services Shape Shifter already has. Start with a small chat that works end to end against the real model, then add advice, suggested changes, and investigation. Keep saving in the user's hands and all provider traffic behind one function.
