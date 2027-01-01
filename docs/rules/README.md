# Shape Shifter Semantic Rules

This directory contains machine-readable semantic validation rules for Shape Shifter project YAML files.

## Files

| File                 | Description                                                                                              |
|----------------------|----------------------------------------------------------------------------------------------------------|
| `semantic_rules.yml` | Rule catalog covering entity contracts, loaders, identities, transforms, references, and project checks |

## Purpose

The generated JSON Schema (`frontend/src/schemas/entitySchema.json`) supports editor autocomplete and basic structural validation. It cannot express conditional or contextual rules such as:

- "an `xlsx` entity must define `options.filename`"
- "a `duckdb` entity must define both `query` and `depends_on`"
- "every entity referenced in `source` or `foreign_keys[].entity` must exist in `entities`"

The rule files in this directory capture those constraints in a stable, AI-readable format. AI coding agents load these rules via the `shapeshifter-configuration` skill to validate, explain, and repair project YAML.

The AI Project Advisor in Shape Shifter also searches `semantic_rules.yml` when it answers questions. It uses the `title`, `message`, and `fix` of each rule, so every rule needs all three. Write them so that a project author can understand them. A change to the file affects the Advisor's answers after the next deployment.

## Rule format

Rules follow the format defined in `docs/ai/semantic-rules-agent.md`. Each rule has:

- `id` — stable identifier (`<area>.<context>.<rule_name>`)
- `title` — short description
- `severity` — `error`, `warning`, or `info`
- `category` — `conditional`, `structural`, `project_resource`, `transformation`, or `consistency`
- `applies_to` — YAML path pattern
- `when` — condition (discriminator match)
- `require` or `check` — what to validate
- `message` — diagnostic message
- `fix` — suggested repair
- `agent_guidance` — optional explanation and repair steps for AI agents
- `source` — code or documentation references

## Enforcement boundaries

The catalog describes implemented behavior, but not every rule is enforced in the same layer:

- **Core structural validation** (`src/specifications/`): entity, reference, datasource, dependency, and project rules. This is the main source for most rules.
- **Load-time checks** (`src/loaders/`): missing files, missing query, Excel sheets, and similar errors that appear when an entity is loaded.
- **Data/linking validation**: foreign-key keys, remote public_id joins, missing key values, and query filter preflight checks.
- **Backend YAML Validation** (`backend/app/services/`): directive resolution, provider-schema binding, the fixed data_provider row, and target-model loading. Core CLI structural validation does not run the provider-registry or data_provider checks.

When a rule and the code disagree, the code is authoritative. Update the rule when behavior changes, and record the difference in `agent_guidance` if the documentation lags.

## Adding rules

1. Follow the format in `docs/ai/semantic-rules-agent.md`.
2. Use stable rule IDs. Do not reuse or rename existing IDs.
3. Add `confidence: medium` for rules inferred from examples rather than explicit code or schema.
4. Verify the rule against the current source, test, or schema; do not document a planned check as enforced.
5. Verify the file parses cleanly and that rule IDs are unique after editing:

```bash
.venv/bin/python - <<'PY'
import yaml
rules = yaml.safe_load(open('docs/rules/semantic_rules.yml'))['rules']
ids = [rule['id'] for rule in rules]
assert len(ids) == len(set(ids)), 'duplicate rule IDs'
print(f'{len(ids)} rules parsed')
PY
```
