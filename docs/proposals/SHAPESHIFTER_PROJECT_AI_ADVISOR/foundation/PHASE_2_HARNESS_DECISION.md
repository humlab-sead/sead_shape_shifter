# Phase 2 harness decision

**Status:** Pydantic AI selected for the pilot; `VM-2` review remains incomplete.

The maintainer selected Pydantic AI for the pilot. The synthetic comparison
shows that it can return typed answers and clarifications with the tested
provider; it does not establish that its answers meet the MVP quality standard.
The direct SDK results remain supporting evidence, not a selection gate. Revisit
the choice if a concrete provider, functionality, or maintenance problem
justifies the cost of changing the integration.

Both candidates' revised results failed the frozen evaluation. The answer
records lack the required limitation and declare a scope that differs from the
fixture's required scope. The clarification review also found that the question
did not explicitly ask for matching fields on both entities. These reviews
were performed by an AI assistant, not a human reviewer. Review and resolve
these findings for the Phase 3 backend quality gate; do not report the failed
runs as passing.

Phase 3 backend development may proceed with the Phase 1 inputs, runner, and
Pydantic AI decision. The remaining Phase 2 disclosure and mutation review is
still required for `VM-2`; `VM-2` and the Phase 3 backend gate must pass before
frontend user evaluation. Real project content still requires separate
disclosure approval and a transport-risk decision.

The [screened run records](./phase_2_runs.jsonl) contain the pilot, the revised
comparison, the additional diagnostic, reviews, dependency versions, fixture
digests, and per-record integrity digests. No endpoint address or credential
is included.

## Provider preflight

The maintainer approved synthetic requests to the university endpoint and
selected `Mistral-5-Nano-Preview` instead of `default`. Live metadata checks
reported one loaded model with that ID and Basalt `0.9.0`. Model metadata,
health, properties, and all four slot rows reported 1,048,576 tokens. The slot
values are server-reported per-slot limits; no million-token end-to-end test
was run.

The maintainer attested that the loaded pack is
`Mistral-5-Nano-Preview-MXFP4.basalt`, built from checkpoint
`9cd610c3f4de49ebdaed5ca745acee74757713d6`, with the bundled Tekken tokenizer
and SHA-256 `a4112e8130f4ac34979a4e3b41ef93327786e5cb85a8ccc64d8a25a653fcc200`.
The hash is accepted on the maintainer's authority, not an independently
measured loaded-file hash. The server does not expose a pack digest, so
rechecking the returned model ID cannot detect replacement under the same ID.

For both request schemas, `/apply-template` produced the same prompt as the
request without a response schema. `/tokenize` with special-token parsing and
`/v1/messages/count_tokens` agreed on the synthetic inputs. The revised
requests counted 227 tokens for the answer and 246 for the clarification; each
successful generation reported the same input count. The server implements
the response schema as a generation grammar. This verifies counting for these
particular text-only requests, not arbitrary future prompts or tools.

Preflight made metadata, template, and token-count requests before generation.
It rechecked the model and context settings around each completed attempt,
with no proxy, redirect, retry, or external fallback. The full request was
checked against the frozen synthetic prompt and expected SDK serialization
before generation. The private deployment note remains outside the report.

## Comparison

The recorded generation interval was December 31, 2026, 19:24:36–19:27:00 UTC.
Each generation attempt had a 30-second timeout. The pilot ran three attempts
per candidate and scenario: all six answers parsed, but all six clarifications
failed the one-question output validator. One extra guarded diagnostic showed
that a clarification contained a question followed by additional text. Its
output text was not retained.

The prompt was then updated to require exactly one question with no text after
the question mark. The revised comparison used that same prompt for both
candidates:

| Candidate | Answer | Clarification | Unknown citation |
|---|---|---|---|
| Direct OpenAI SDK | 3/3 typed | 3/3 typed | Rejected after parsing in 3/3 answer attempts |
| Pydantic AI | 3/3 typed | 3/3 typed | Rejected after parsing in 3/3 answer attempts |

These are parsing and application-check results, not quality passes. All
revised answer runs returned an observation but omitted the required
limitation. The AI reviewer mapped the generated `c1` to the fixture's
`observed-missing-column` ID. The original model output and the explicit
mapping are both retained; the text, scope, citations, and limitations were
not rewritten. The evaluator reports `unsupported_scope` because the scope
string does not match the required string. This is an exact-string check, not
an independent semantic determination that the scope is too broad.

The revised clarification asked for a parent and one link field. The recorded
AI review rejected it because it did not explicitly ask for the matching
fields on both entities. This is a review decision, not an exact-match result;
it needs maintainer review before being treated as final.

The configuration-review skill was applied to the synthetic saved-YAML
clarification scenario by static inspection. Its pinned skill digest, source
revision, available tools, synthetic prompt, and limits are in the run file.
It asked for the parent and matching fields without modifying the project. The
constructed column-validator case has no corresponding saved project
configuration, so that skill comparison is marked unavailable. Skill
agreement was not used as the scoring oracle.

## Implementation and limits

Both SDKs use the same selected fixture context and application citation check.
Each request has one user message, a JSON-schema response format,
`temperature: 0`, `max_completion_tokens: 1024`, and streaming disabled.
The direct SDK requests strict structured output; Pydantic AI requests
`strict: false`. Both formats produced typed output against this provider.
Pydantic AI additionally needs version checks and instrumentation disabled; the
direct SDK needs an explicit parsing call. Both require the same application
guard and failure handling. The implementation and mock tests cover timeouts,
provider failures, malformed output, model drift, token-budget failures, and
disclosure checks without fallback.

The tested endpoint required no authentication. The adapters use a synthetic
SDK placeholder and do not yet read real provider authentication from private
settings; the comparison does not establish support for an authenticated
endpoint.

The optional SDK lock update moves `idna` from 3.11 to 3.22 because the
selected `httpx2` requires `idna>=3.18`; the existing preservation baseline
passed afterward. A Pydantic AI update-check announcement cache entry was
created during local inspection; its recorded state indicates no update check
was made. It was left in place because the environment may be shared.

## Gate disposition

- `PH2-AC-1`: supported by offline scoring, negative-case tests, repeated
  synthetic runs, and recorded skill provenance. The meaning reviews are
  AI-only, and the live results do not pass the rubric.
- `PH2-AC-2`: Pydantic AI parsing, application citation rejection, failure
  paths, and integration limits were recorded. Pydantic AI is selected for the
  pilot; the direct SDK comparison is not required for that decision.
- `PH2-AC-3`: synthetic-only guarded requests and no fallback were exercised;
  final disclosure and project-state review remain part of `V-6`.
- `VM-2`: incomplete while the remaining disclosure and project/shared-state
  mutation review is finished. Model-quality failures are carried to `VM-3`,
  not used to block backend development or to claim an MVP quality pass.
