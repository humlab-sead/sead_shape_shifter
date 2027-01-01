<template>
  <v-card class="fk-editor-compact">
    <v-card-title class="d-flex align-center justify-space-between py-2">
      <span class="text-body-2">Foreign Keys</span>
      <v-btn variant="text" size="x-small" prepend-icon="mdi-plus" @click="handleAddForeignKey"> Add </v-btn>
    </v-card-title>

    <v-divider />

    <v-card-text class="pa-2">
      <v-alert v-if="foreignKeys.length > 0" type="info" variant="tonal" density="compact" class="mb-3 text-caption">
        <strong>Foreign Keys</strong> link this entity to other entities through matching column values.
        <ul class="mt-2 mb-0 pl-4">
          <li>Compound keys are matched by position: local item N maps to remote item N</li>
          <li>Join types control how unmatched rows are handled (inner/left/right/outer)</li>
          <li>Constraints validate the relationship (cardinality, uniqueness, null handling)</li>
          <li>Extra columns pull additional fields from the remote entity during the join</li>
        </ul>
      </v-alert>

      <v-expansion-panels v-if="foreignKeys.length > 0" variant="accordion" density="compact">
        <v-expansion-panel v-for="(fk, index) in foreignKeys" :key="index">
          <v-expansion-panel-title class="py-2">
            <div class="d-flex align-center justify-space-between flex-grow-1">
              <span class="text-caption">
                {{ getForeignKeyLabel(fk) }}
              </span>
              <v-btn
                icon="mdi-delete"
                variant="text"
                size="x-small"
                color="error"
                @click.stop="handleRemoveForeignKey(index)"
              />
            </div>
          </v-expansion-panel-title>

          <v-expansion-panel-text class="pt-2">
            <v-row class="mb-2">
              <v-col cols="12" md="5">
                <v-autocomplete
                  v-model="fk.entity"
                  :items="availableEntities"
                  label="Target Entity"
                  variant="outlined"
                  density="compact"
                  hide-details
                  prepend-inner-icon="mdi-link-variant"
                />
              </v-col>

              <v-col cols="12" md="2">
                <v-select
                  :model-value="fk.how"
                  :items="joinTypes"
                  label="Join Type"
                  variant="outlined"
                  density="compact"
                  hide-details
                  @update:model-value="handleJoinTypeUpdate(index, $event)"
                />
              </v-col>

              <v-col cols="12" md="5" v-if="fk.constraints">
                <v-expansion-panels variant="accordion" density="compact">
                  <v-expansion-panel>
                    <v-expansion-panel-title class="py-1 text-caption"> Constraints </v-expansion-panel-title>
                    <v-expansion-panel-text class="pt-1">
                      <v-select
                        v-model="fk.constraints.cardinality"
                        :items="cardinalityTypes"
                        label="Cardinality"
                        variant="outlined"
                        density="compact"
                        class="mb-1"
                      />

                      <v-checkbox
                        v-model="fk.constraints.allow_unmatched_left"
                        label="Allow Unmatched Left"
                        density="compact"
                        hide-details
                      />

                      <v-checkbox
                        v-model="fk.constraints.allow_unmatched_right"
                        label="Allow Unmatched Right"
                        density="compact"
                        hide-details
                      />

                      <v-checkbox
                        v-model="fk.constraints.require_unique_left"
                        label="Require Unique Left"
                        density="compact"
                        hide-details
                      />

                      <v-checkbox
                        v-model="fk.constraints.require_unique_right"
                        label="Require Unique Right"
                        density="compact"
                        hide-details
                      />

                      <v-checkbox
                        v-model="fk.constraints.allow_null_keys"
                        label="Allow Missing Join Keys"
                        density="compact"
                        hide-details
                      />

                      <div class="text-caption text-grey-darken-1 mb-1">
                        {{ getNullKeyHelpText(fk) }}
                      </div>

                      <v-checkbox
                        v-model="fk.constraints.null_keys_equal"
                        label="Match Null Join-Key Parts"
                        density="compact"
                        hide-details
                      />

                      <div class="text-caption text-grey-darken-1 mb-1">
                        When enabled, null values in matching key positions are treated as equal. This also allows null
                        key parts.
                      </div>

                      <v-checkbox
                        v-model="fk.constraints.allow_row_decrease"
                        label="Allow Row Decrease"
                        density="compact"
                        hide-details
                      />
                    </v-expansion-panel-text>
                  </v-expansion-panel>
                </v-expansion-panels>
              </v-col>
            </v-row>

            <v-row dense class="mb-2">
              <v-col cols="12" md="5">
                <v-combobox
                  v-model="fk.local_keys"
                  label="Local Keys"
                  multiple
                  chips
                  closable-chips
                  persistent-placeholder
                  variant="outlined"
                  density="compact"
                  :items="getLocalColumnItems(index)"
                  :error="localKeyErrors[index] !== undefined"
                  :messages="localKeyErrors[index]"
                  @update:model-value="handleLocalKeysUpdate(index, $event)"
                >
                  <template #chip="{ item, props: chipProps }">
                    <ValueReferenceChip
                      v-if="typeof item.raw === 'string' && item.raw.trim().startsWith('@value:')"
                      :value="item.raw"
                      :chip-props="chipProps"
                      :entities="referenceEntities ?? null"
                    />
                    <v-chip v-else v-bind="chipProps">{{ item.title }}</v-chip>
                  </template>
                </v-combobox>
              </v-col>

              <v-col cols="12" md="2" class="d-flex align-center justify-center">
                <v-icon icon="mdi-arrow-right" size="small" />
              </v-col>

              <v-col cols="12" md="5">
                <v-combobox
                  v-model="fk.remote_keys"
                  label="Remote Keys"
                  multiple
                  chips
                  closable-chips
                  persistent-placeholder
                  variant="outlined"
                  density="compact"
                  :items="getRemoteKeyItems(index)"
                  :error="remoteKeyErrors[index] !== undefined"
                  :messages="remoteKeyErrors[index]"
                  @update:model-value="handleRemoteKeysUpdate(index, $event)"
                >
                  <template #chip="{ item, props: chipProps }">
                    <ValueReferenceChip
                      v-if="typeof item.raw === 'string' && item.raw.trim().startsWith('@value:')"
                      :value="item.raw"
                      :chip-props="chipProps"
                      :entities="referenceEntities ?? null"
                    />
                    <v-chip v-else v-bind="chipProps">{{ item.title }}</v-chip>
                  </template>
                </v-combobox>
              </v-col>
            </v-row>

            <div v-if="getKeyPairRows(fk).length > 1" class="mb-2" data-testid="fk-key-pair-preview">
              <div class="text-caption font-weight-medium mb-1">Key Pair Preview</div>
              <table class="w-100 text-caption">
                <thead>
                  <tr>
                    <th scope="col" class="text-left">Pair</th>
                    <th scope="col" class="text-left">Local Key</th>
                    <th scope="col" class="text-left">Remote Key</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="pair in getKeyPairRows(fk)" :key="pair.index">
                    <td>{{ pair.index }}</td>
                    <td>{{ pair.local }}</td>
                    <td>{{ pair.remote }}</td>
                  </tr>
                </tbody>
              </table>
            </div>

            <v-alert
              v-if="hasKeyCountMismatch(fk)"
              type="warning"
              variant="tonal"
              density="compact"
              class="mb-2"
              data-testid="fk-key-count-warning"
            >
              Local and remote key counts differ. Each local key must match the remote key at the same position.
            </v-alert>
            <v-alert
              v-if="hasSuspiciousKeyReorder(fk)"
              type="warning"
              variant="tonal"
              density="compact"
              class="mb-2"
              data-testid="fk-key-order-warning"
            >
              Local and remote keys contain the same names in a different order. Key matching is positional; verify each
              pair.
            </v-alert>

            <!-- Extra Columns Section -->
            <v-row dense class="mb-2">
              <v-col cols="12">
                <v-expansion-panels variant="accordion" density="compact">
                  <v-expansion-panel>
                    <v-expansion-panel-title class="py-1 text-caption">
                      <v-icon size="small" class="mr-1">mdi-table-column-plus-after</v-icon>
                      Extra Columns
                      <v-chip v-if="getExtraColumnsCount(fk) > 0" size="x-small" class="ml-2">
                        {{ getExtraColumnsCount(fk) }}
                      </v-chip>
                    </v-expansion-panel-title>
                    <v-expansion-panel-text class="pt-2">
                      <div v-if="getExtraColumnsArray(fk).length > 0" class="mb-2">
                        <v-row
                          v-for="(extraCol, colIndex) in getExtraColumnsArray(fk)"
                          :key="colIndex"
                          dense
                          class="mb-2"
                        >
                          <v-col cols="5">
                            <v-text-field
                              v-model="extraCol.local"
                              label="Local Name"
                              variant="outlined"
                              density="compact"
                              hide-details
                              @update:model-value="updateExtraColumn(index, colIndex, extraCol.local, extraCol.remote)"
                            />
                          </v-col>
                          <v-col cols="1" class="d-flex align-center justify-center">
                            <v-icon size="small">mdi-arrow-left</v-icon>
                          </v-col>
                          <v-col cols="5">
                            <v-combobox
                              v-model="extraCol.remote"
                              label="Remote Column"
                              variant="outlined"
                              density="compact"
                              :items="getExtraColumnSourceItems(index)"
                              hide-details
                              @focus="loadDirectives"
                              @update:model-value="updateExtraColumn(index, colIndex, extraCol.local, extraCol.remote)"
                            />
                          </v-col>
                          <v-col cols="1" class="d-flex align-center">
                            <v-btn
                              icon="mdi-delete"
                              variant="text"
                              size="x-small"
                              color="error"
                              @click="removeExtraColumn(index, colIndex)"
                            />
                          </v-col>
                        </v-row>
                      </div>
                      <v-btn
                        variant="outlined"
                        size="small"
                        prepend-icon="mdi-plus"
                        @click="addExtraColumn(index)"
                        block
                      >
                        Add Extra Column
                      </v-btn>
                      <div class="text-caption text-grey mt-2">
                        Extra columns are pulled from the remote entity during the join
                      </div>
                    </v-expansion-panel-text>
                  </v-expansion-panel>
                </v-expansion-panels>
              </v-col>
            </v-row>

            <!-- Test Join Button -->
            <v-row dense>
              <v-col cols="12">
                <ForeignKeyTester
                  :project-name="projectName"
                  :entity-name="entityName"
                  :foreign-key="fk"
                  :foreign-key-index="index"
                  :disabled="!isEntitySaved"
                />
                <div v-if="isEntitySaved && hasUnsavedChanges" class="text-caption text-medium-emphasis mt-1">
                  Tests this foreign key against saved entity data without saving your changes.
                </div>
              </v-col>
            </v-row>
          </v-expansion-panel-text>
        </v-expansion-panel>
      </v-expansion-panels>

      <v-alert v-else type="info" variant="tonal" density="compact">
        No foreign keys defined. Click "Add" to create a relationship.
      </v-alert>
    </v-card-text>
  </v-card>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'
import type { EntityResponse, ForeignKeyColumnCandidates } from '@/api/entities'
import type { ForeignKeyConfig, ForeignKeyConstraints } from '@/types'
import ForeignKeyTester from './ForeignKeyTester.vue'
import { useDirectiveValidation } from '@/composables/useDirectiveValidation'
import { normalizeForeignKeyKeys } from './foreignKeyEditorUtils'
import { getKeyPairRows, hasKeyCountMismatch, hasSuspiciousKeyReorder } from './foreignKeyPreviewUtils'
import ValueReferenceChip from './ValueReferenceChip.vue'

interface Props {
  modelValue: ForeignKeyConfig[]
  availableEntities?: string[]
  columnCandidates?: ForeignKeyColumnCandidates[]
  referenceEntities?: EntityResponse[] | null
  referenceSuggestions?: string[]
  projectName: string
  entityName: string
  isEntitySaved?: boolean
  hasUnsavedChanges?: boolean
}

const props = withDefaults(defineProps<Props>(), {
  availableEntities: () => [],
  columnCandidates: () => [],
  referenceEntities: null,
  referenceSuggestions: () => [],
  isEntitySaved: false,
  hasUnsavedChanges: false,
})

const emit = defineEmits<{
  'update:modelValue': [value: ForeignKeyConfig[]]
}>()

/**
 * Normalize keys array to always contain unique strings.
 * Handles case where v-combobox might store objects instead of string values.
 * Scalar strings are wrapped in a single-element array so they appear as a
 * removable chip in the combobox.
 */
function normalizeKeysArray(keys: any): string[] {
  return normalizeForeignKeyKeys(keys)
}

const DEFAULT_CARDINALITY = 'many_to_one'

function createDefaultConstraints(
  overrides?: ForeignKeyConstraints | null,
  how?: ForeignKeyConfig['how']
): ForeignKeyConstraints {
  return {
    // A cross join pairs every row with every parent row, so it cannot be many-to-one.
    cardinality: how === 'cross' ? undefined : DEFAULT_CARDINALITY,
    allow_unmatched_right: true,
    require_unique_left: false,
    require_unique_right: false,
    allow_row_decrease: true,
    ...overrides,
  }
}

function cloneForeignKey(fk: ForeignKeyConfig): ForeignKeyConfig {
  return {
    ...fk,
    local_keys: normalizeKeysArray(fk.local_keys),
    remote_keys: normalizeKeysArray(fk.remote_keys),
    constraints: createDefaultConstraints(fk.constraints, fk.how),
    extra_columns: fk.extra_columns
      ? Array.isArray(fk.extra_columns)
        ? [...fk.extra_columns]
        : { ...(fk.extra_columns as Record<string, string>) }
      : undefined,
  }
}

const foreignKeys = ref<ForeignKeyConfig[]>(props.modelValue.map(cloneForeignKey))
const { validateDirective, getValidDirectives, isDirective } = useDirectiveValidation()
const directiveItems = ref<string[]>([])
let directivesLoaded = false

// Validation errors for directive values (indexed by FK index)
const localKeyErrors = ref<Array<string | undefined>>([])
const remoteKeyErrors = ref<Array<string | undefined>>([])

/**
 * Validate local keys for directive references.
 */
async function validateLocalKeys(fkIndex: number) {
  const fk = foreignKeys.value[fkIndex]
  if (!fk) return

  // Get normalized keys without mutating the original array
  const normalizedKeys = normalizeKeysArray(fk.local_keys)

  if (!normalizedKeys || normalizedKeys.length === 0) {
    localKeyErrors.value[fkIndex] = undefined
    return
  }

  // Check if any key is a directive
  const directiveKey = normalizedKeys.find((key) => isDirective(key))
  if (!directiveKey) {
    localKeyErrors.value[fkIndex] = undefined
    return
  }

  // Validate the directive
  const result = await validateDirective(props.projectName, directiveKey as string, {
    localEntity: props.entityName,
    remoteEntity: fk.entity,
    isLocalKeys: true,
  })

  if (result && !result.is_valid) {
    let errorMsg = result.error || 'Invalid @value directive'
    if (result.suggestions.length > 0) {
      errorMsg += `. Try: ${result.suggestions.slice(0, 2).join(', ')}`
    }
    localKeyErrors.value[fkIndex] = errorMsg
  } else {
    localKeyErrors.value[fkIndex] = undefined
  }
}

/**
 * Validate remote keys for directive references.
 */
async function validateRemoteKeys(fkIndex: number) {
  const fk = foreignKeys.value[fkIndex]
  if (!fk) return

  // Get normalized keys without mutating the original array
  const normalizedKeys = normalizeKeysArray(fk.remote_keys)

  if (!normalizedKeys || normalizedKeys.length === 0) {
    remoteKeyErrors.value[fkIndex] = undefined
    return
  }

  // Check if any key is a directive
  const directiveKey = normalizedKeys.find((key) => isDirective(key))
  if (!directiveKey) {
    remoteKeyErrors.value[fkIndex] = undefined
    return
  }

  // Validate the directive
  const result = await validateDirective(props.projectName, directiveKey as string, {
    localEntity: props.entityName,
    remoteEntity: fk.entity,
    isLocalKeys: false,
  })

  if (result && !result.is_valid) {
    let errorMsg = result.error || 'Invalid @value directive'
    if (result.suggestions.length > 0) {
      errorMsg += `. Try: ${result.suggestions.slice(0, 2).join(', ')}`
    }
    remoteKeyErrors.value[fkIndex] = errorMsg
  } else {
    remoteKeyErrors.value[fkIndex] = undefined
  }
}

async function handleLocalKeysUpdate(fkIndex: number, value: unknown) {
  const fk = foreignKeys.value[fkIndex]
  if (!fk) return

  fk.local_keys = normalizeKeysArray(value)
  await validateLocalKeys(fkIndex)
}

async function handleRemoteKeysUpdate(fkIndex: number, value: unknown) {
  const fk = foreignKeys.value[fkIndex]
  if (!fk) return

  fk.remote_keys = normalizeKeysArray(value)
  await validateRemoteKeys(fkIndex)
}

async function loadDirectives() {
  if (directivesLoaded) return
  directiveItems.value = await getValidDirectives(props.projectName)
  directivesLoaded = true
}

function getColumnCandidates(fkIndex: number): ForeignKeyColumnCandidates | undefined {
  const fk = foreignKeys.value[fkIndex]
  if (!fk) return undefined

  return props.columnCandidates.find((candidates) => candidates.index === fkIndex && candidates.entity === fk.entity)
}

function getLocalColumnItems(fkIndex: number): string[] {
  const candidates = getColumnCandidates(fkIndex)
  return [
    ...new Set([
      ...(candidates?.local_keys_before_unnest ?? []),
      ...(candidates?.local_keys_after_unnest ?? []),
      ...(props.referenceSuggestions ?? []),
    ]),
  ]
}

function getRemoteKeyItems(fkIndex: number): string[] {
  const candidates = getColumnCandidates(fkIndex)
  return [...new Set([...(candidates?.remote_keys ?? []), ...(props.referenceSuggestions ?? [])])]
}

function getExtraColumnSourceItems(fkIndex: number): string[] {
  const candidates = getColumnCandidates(fkIndex)
  return [...new Set([...(candidates?.extra_column_sources ?? []), ...directiveItems.value])]
}

const joinTypes = [
  { title: 'Inner Join', value: 'inner' },
  { title: 'Left Join', value: 'left' },
  { title: 'Right Join', value: 'right' },
  { title: 'Outer Join', value: 'outer' },
  { title: 'Cross Join', value: 'cross' },
]

const cardinalityTypes = [
  { title: 'One to One', value: 'one_to_one' },
  { title: 'One to Many', value: 'one_to_many' },
  { title: 'Many to One', value: 'many_to_one' },
]

function getForeignKeyLabel(fk: ForeignKeyConfig): string {
  const entity = fk.entity || 'Unnamed Entity'

  // Normalize keys to strings (handle both string[] and object arrays)
  const normalizeKeys = (keys: any): string => {
    if (!keys) return '?'
    if (!Array.isArray(keys)) return '?'
    if (keys.length === 0) return '?'

    // Map objects to their value property, or keep strings as-is
    const stringKeys = keys.map((key) => {
      if (typeof key === 'string') return key
      if (typeof key === 'object' && key !== null && 'value' in key) return key.value
      return String(key)
    })

    return stringKeys.join(', ')
  }

  const localKeys = normalizeKeys(fk.local_keys)
  const remoteKeys = normalizeKeys(fk.remote_keys)

  return `${entity}: ${localKeys} → ${remoteKeys}`
}

function getNullKeyHelpText(fk: ForeignKeyConfig): string {
  if (fk.constraints?.null_keys_equal) {
    return 'Null join-key parts match when all corresponding key parts are equal. This setting also allows null key parts.'
  }

  if (fk.constraints?.allow_null_keys) {
    return 'Missing join keys are tolerated, but null values do not match each other unless Match Null Join-Key Parts is enabled.'
  }

  if (fk.how === 'left') {
    return 'Leave this unchecked to use the default behavior. Lookup-style left joins keep rows with missing join keys and leave the foreign key unresolved. Enable this only when missing join keys should be tolerated explicitly.'
  }

  return 'Leave this unchecked for strict validation. The unresolved-link default only applies to lookup-style left joins. Enable this only when missing join keys should be tolerated explicitly.'
}

function handleAddForeignKey() {
  foreignKeys.value.push({
    entity: '',
    local_keys: [],
    remote_keys: [],
    how: 'inner',
    constraints: createDefaultConstraints(),
  })
}

function handleJoinTypeUpdate(index: number, how: ForeignKeyConfig['how']) {
  const fk = foreignKeys.value[index]
  if (!fk) return

  fk.how = how
  if (!fk.constraints) return
  if (how === 'cross') {
    fk.constraints.cardinality = undefined
  } else if (!fk.constraints.cardinality) {
    fk.constraints.cardinality = DEFAULT_CARDINALITY
  }
}

function handleRemoveForeignKey(index: number) {
  foreignKeys.value.splice(index, 1)
}

/**
 * Get count of extra columns for a foreign key.
 */
function getExtraColumnsCount(fk: ForeignKeyConfig): number {
  if (!fk.extra_columns) return 0
  if (Array.isArray(fk.extra_columns)) return fk.extra_columns.length
  if (typeof fk.extra_columns === 'object') return Object.keys(fk.extra_columns).length
  return 0
}

/**
 * Convert extra_columns to array format for editing.
 */
function getExtraColumnsArray(fk: ForeignKeyConfig): Array<{ local: string; remote: string }> {
  if (!fk.extra_columns) return []

  if (Array.isArray(fk.extra_columns)) {
    // If it's an array of strings, assume they map to themselves
    return fk.extra_columns.map((col) => ({ local: col, remote: col }))
  }

  if (typeof fk.extra_columns === 'object' && fk.extra_columns !== null) {
    // Convert object to array of { local, remote } pairs
    return Object.entries(fk.extra_columns).map(([local, remote]) => ({
      local,
      remote: remote as string,
    }))
  }

  return []
}

/**
 * Add a new extra column entry.
 */
function addExtraColumn(fkIndex: number) {
  const fk = foreignKeys.value[fkIndex]
  if (!fk) return

  // Initialize as object if not exists
  if (!fk.extra_columns || typeof fk.extra_columns !== 'object' || Array.isArray(fk.extra_columns)) {
    fk.extra_columns = {}
  }

  // Add new empty entry
  const newKey = `column_${Object.keys(fk.extra_columns).length + 1}`
  fk.extra_columns[newKey] = ''
}

/**
 * Update an extra column entry.
 */
function updateExtraColumn(fkIndex: number, colIndex: number, localName: string, remoteName: string) {
  const fk = foreignKeys.value[fkIndex]
  if (!fk) return

  // Ensure extra_columns is an object
  if (!fk.extra_columns || typeof fk.extra_columns !== 'object' || Array.isArray(fk.extra_columns)) {
    fk.extra_columns = {}
  }

  // Get current entries
  const entries = Object.entries(fk.extra_columns)

  if (colIndex >= 0 && colIndex < entries.length) {
    const entry = entries[colIndex]
    if (!entry) return

    const [oldKey] = entry

    // If local name changed, remove old key and add new one
    if (oldKey !== localName) {
      delete fk.extra_columns[oldKey]
    }

    // Set new/updated mapping
    if (localName && remoteName) {
      fk.extra_columns[localName] = remoteName
    }
  }
}

/**
 * Remove an extra column entry.
 */
function removeExtraColumn(fkIndex: number, colIndex: number) {
  const fk = foreignKeys.value[fkIndex]
  if (!fk) return

  if (!fk.extra_columns || typeof fk.extra_columns !== 'object' || Array.isArray(fk.extra_columns)) return

  const entries = Object.entries(fk.extra_columns)

  if (colIndex >= 0 && colIndex < entries.length) {
    const entry = entries[colIndex]
    if (!entry) return

    const [key] = entry
    delete fk.extra_columns[key]

    // Clean up if empty
    if (Object.keys(fk.extra_columns).length === 0) {
      fk.extra_columns = undefined
    }
  }
}

// Emit changes
watch(
  foreignKeys,
  (newValue) => {
    // Emit a fresh cloned array so parent watchers reliably detect FK changes
    // for nested fields like join type and constraints.
    emit('update:modelValue', newValue.map(cloneForeignKey))
  },
  { deep: true }
)

// Sync with prop changes (only when not editing)
watch(
  () => props.modelValue,
  (newValue) => {
    // Deep comparison to avoid overwriting user edits
    if (JSON.stringify(foreignKeys.value) !== JSON.stringify(newValue)) {
      foreignKeys.value = newValue.map(cloneForeignKey)
    }
  }
)
</script>
<style scoped>
.fk-editor-compact :deep(.v-field__input) {
  font-size: 11px;
  padding-top: 2px;
  padding-bottom: 2px;
}

.fk-editor-compact :deep(.v-field__prepend-inner) {
  padding-top: 2px;
}

.fk-editor-compact :deep(.v-label) {
  font-size: 11px;
}

.fk-editor-compact :deep(.v-chip) {
  font-size: 10px;
  height: 20px;
}

.fk-editor-compact :deep(.v-checkbox .v-label) {
  font-size: 11px;
}

.fk-editor-compact :deep(.v-field) {
  --v-field-padding-top: 2px;
  --v-field-padding-bottom: 2px;
}

.fk-editor-compact :deep(.v-field--variant-outlined .v-field__outline) {
  --v-field-border-opacity: 0.3;
}

.fk-editor-compact :deep(.v-expansion-panel-title) {
  min-height: 32px;
  font-size: 11px;
}

.fk-editor-compact :deep(.v-expansion-panel-text__wrapper) {
  padding: 4px 8px;
}

.fk-editor-compact :deep(.v-btn) {
  font-size: 11px;
}
</style>
