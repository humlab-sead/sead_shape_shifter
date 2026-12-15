<template>
  <v-dialog
    :model-value="modelValue"
    max-width="760"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <v-card>
      <v-card-title>Review New decision</v-card-title>
      <v-card-subtitle>{{ originalLabel }}</v-card-subtitle>
      <v-card-text>
        <p class="mb-3">
          New values affect only the row inserted by a change request. They do not change the search label or business
          key. “Use source” keeps the normalized target-row value; “Set NULL” is an explicit override.
        </p>
        <v-alert v-if="!available" type="info" variant="tonal" class="mb-3">
          {{ unavailableMessage || 'No editable target-model columns are available.' }}
          This saves the New decision without insert-value overrides.
        </v-alert>
        <div v-else class="curation-fields">
          <div v-for="column in columns" :key="column.name" class="curation-field">
            <div class="d-flex align-center justify-space-between">
              <label class="text-body-2 font-weight-medium" :for="inputId(column.name)">
                {{ column.name }}
                <span v-if="column.required" class="text-error">· required</span>
              </label>
              <span class="text-caption text-medium-emphasis">
                Source: {{ formatValue(sourceValues[column.name]) }}
              </span>
            </div>
            <v-select
              v-model="modes[column.name]"
              :items="modeOptions(column)"
              item-title="title"
              item-value="value"
              label="Value source"
              density="compact"
              variant="outlined"
              hide-details
              :data-testid="`curation-mode-${column.name}`"
            />
            <v-select
              v-if="modes[column.name] === 'override' && column.allowed_values.length"
              :id="inputId(column.name)"
              v-model="inputs[column.name]"
              :items="column.allowed_values"
              :label="column.name"
              density="compact"
              variant="outlined"
              :data-testid="`curation-value-${column.name}`"
            />
            <v-select
              v-else-if="modes[column.name] === 'override' && column.type === 'boolean'"
              :id="inputId(column.name)"
              v-model="inputs[column.name]"
              :items="booleanOptions"
              item-title="title"
              item-value="value"
              :label="column.name"
              density="compact"
              variant="outlined"
              :data-testid="`curation-value-${column.name}`"
            />
            <v-text-field
              v-else-if="modes[column.name] === 'override'"
              :id="inputId(column.name)"
              v-model="inputs[column.name]"
              :type="inputType(column)"
              :label="column.name"
              density="compact"
              variant="outlined"
              :data-testid="`curation-value-${column.name}`"
            />
          </div>
        </div>
        <v-alert v-if="formError" type="error" variant="tonal" class="mt-3" data-testid="curation-form-error">
          {{ formError }}
        </v-alert>
        <v-alert v-if="localNameDuplicate" type="warning" variant="tonal" class="mt-3" data-testid="curation-local-name-warning">
          Another saved or staged New row in this specification uses the same name.
        </v-alert>
        <v-alert
          v-if="nameCheck?.duplicate"
          type="warning"
          variant="tonal"
          class="mt-3"
          data-testid="curation-authority-name-warning"
        >
          {{ nameCheck.message || 'The Authority Service returned a record with this exact name.' }}
        </v-alert>
        <v-alert
          v-else-if="nameCheck && nameCheck.coverage !== 'complete'"
          type="info"
          variant="tonal"
          class="mt-3"
          data-testid="curation-name-coverage"
        >
          {{ nameCheck.message }}
        </v-alert>
        <v-alert
          v-else-if="nameCheck?.coverage === 'complete'"
          type="info"
          variant="tonal"
          class="mt-3"
          data-testid="curation-name-coverage"
        >
          No exact name was found in the complete Authority Service list.
        </v-alert>
        <v-textarea
          v-model="notes"
          label="Reason (optional)"
          rows="2"
          variant="outlined"
          class="mt-3"
          data-testid="curation-notes"
        />
      </v-card-text>
      <v-card-actions>
        <v-spacer />
        <v-btn variant="text" @click="emit('update:modelValue', false)">Cancel</v-btn>
        <v-btn
          data-testid="confirm-new"
          variant="tonal"
          color="warning"
          :disabled="Boolean(formError)"
          @click="save"
        >
          Save as New
        </v-btn>
      </v-card-actions>
    </v-card>
  </v-dialog>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import type { CuratedScalar, CuratedValues, CurationColumnOption } from '@/types/reconciliation'

interface NameCheckResult {
  coverage: 'complete' | 'limited' | 'unavailable'
  duplicate: boolean
  message: string
}

interface Props {
  modelValue: boolean
  available: boolean
  unavailableMessage?: string | null
  columns: CurationColumnOption[]
  sourceValues: Record<string, unknown>
  initialValues?: CuratedValues | null
  initialNotes?: string | null
  originalLabel: string
  otherNewNames?: string[]
  checkName?: (name: string) => Promise<NameCheckResult>
}

const props = withDefaults(defineProps<Props>(), {
  initialValues: null,
  initialNotes: null,
  unavailableMessage: null,
  otherNewNames: () => [],
  checkName: undefined,
})

const emit = defineEmits<{
  'update:modelValue': [value: boolean]
  save: [value: { curated_values: CuratedValues; notes: string | null }]
}>()

type ValueMode = 'source' | 'override' | 'null'

const modes = ref<Record<string, ValueMode>>({})
const inputs = ref<Record<string, CuratedScalar>>({})
const notes = ref('')
const nameCheck = ref<NameCheckResult | null>(null)
const booleanOptions = [
  { title: 'True', value: true },
  { title: 'False', value: false },
]
let nameCheckTimer: ReturnType<typeof setTimeout> | null = null
let nameCheckSequence = 0

function inputId(column: string): string {
  return `curation-${column.replace(/[^a-zA-Z0-9_-]/g, '-')}`
}

function modeOptions(column: CurationColumnOption) {
  return [
    { title: 'Use source', value: 'source' },
    { title: 'Set a value', value: 'override' },
    ...(column.nullable === false ? [] : [{ title: 'Set NULL', value: 'null' }]),
  ]
}

function inputType(column: CurationColumnOption): string {
  if (column.type === 'integer' || column.type === 'float' || column.type === 'number') return 'number'
  if (column.type === 'date') return 'date'
  return 'text'
}

function formatValue(value: unknown): string {
  if (value === undefined) return 'not present'
  if (value === null) return 'NULL'
  return String(value)
}

function toInputValue(value: unknown): CuratedScalar {
  if (value === null || typeof value === 'string' || typeof value === 'number' || typeof value === 'boolean') return value
  return value === undefined ? '' : String(value)
}

function resetForm() {
  const nextModes: Record<string, ValueMode> = {}
  const nextInputs: Record<string, CuratedScalar> = {}
  for (const column of props.columns) {
    if (props.initialValues && Object.prototype.hasOwnProperty.call(props.initialValues, column.name)) {
      const value = props.initialValues[column.name]
      nextModes[column.name] = value === null ? 'null' : 'override'
      nextInputs[column.name] = toInputValue(value)
    } else {
      nextModes[column.name] = 'source'
      nextInputs[column.name] = toInputValue(props.sourceValues[column.name])
    }
  }
  modes.value = nextModes
  inputs.value = nextInputs
  notes.value = props.initialNotes ?? ''
  nameCheck.value = null
}

watch(
  () => props.modelValue,
  (open) => {
    if (open) resetForm()
  }
)

watch(
  () => [props.sourceValues, props.initialValues, props.columns] as const,
  () => {
    if (props.modelValue) resetForm()
  }
)

const nameColumn = computed(() => props.columns.find((column) => column.is_name))

function effectiveValue(column: CurationColumnOption): unknown {
  const mode = modes.value[column.name]
  if (mode === 'null') return null
  if (mode === 'override') return inputs.value[column.name]
  return props.sourceValues[column.name]
}

const nameValue = computed(() => (nameColumn.value ? effectiveValue(nameColumn.value) : null))
const localNameDuplicate = computed(() => {
  if (typeof nameValue.value !== 'string' || nameValue.value === '') return false
  return props.otherNewNames.includes(nameValue.value)
})
const formError = computed(() => {
  for (const column of props.columns) {
    const value = effectiveValue(column)
    if (column.required && (value === undefined || value === null || value === '')) {
      return `Required target column '${column.name}' needs a value.`
    }
    if (value === null && column.nullable === false) {
      return `Target column '${column.name}' does not allow NULL.`
    }
    if (modes.value[column.name] === 'override' && ['integer', 'float', 'number'].includes(column.type ?? '')) {
      if (typeof value === 'string' && value.trim() === '') return `Enter a numeric value for '${column.name}'.`
      if (typeof value === 'number' && !Number.isFinite(value)) return `Enter a finite number for '${column.name}'.`
    }
    if (value !== undefined && value !== null && !['string', 'number', 'boolean'].includes(typeof value)) {
      return `Target column '${column.name}' must have a scalar value.`
    }
  }
  return null
})

watch(
  nameValue,
  (value) => {
    if (nameCheckTimer) clearTimeout(nameCheckTimer)
    const sequence = (nameCheckSequence += 1)
    nameCheck.value = null
    if (typeof value !== 'string' || value.trim() === '' || !props.checkName) return
    nameCheckTimer = setTimeout(async () => {
      try {
        const result = await props.checkName!(value)
        if (sequence === nameCheckSequence) nameCheck.value = result
      } catch {
        if (sequence === nameCheckSequence) {
          nameCheck.value = {
            coverage: 'unavailable',
            duplicate: false,
            message: 'The Authority Service name check is unavailable. Saving is still allowed.',
          }
        }
      }
    }, 300)
  },
  { flush: 'post' }
)

function serializedValue(column: CurationColumnOption, value: unknown): string | number | boolean | null {
  if (value === null) return null
  if (['integer', 'float', 'number'].includes(column.type ?? '') && typeof value === 'string') {
    const parsed = Number(value)
    return Number.isFinite(parsed) ? parsed : value
  }
  if (typeof value === 'string' || typeof value === 'number' || typeof value === 'boolean') return value
  return String(value)
}

function save() {
  if (formError.value) return
  const curatedValues: CuratedValues = {}
  for (const column of props.columns) {
    const mode = modes.value[column.name]
    if (mode === 'source') continue
    curatedValues[column.name] = mode === 'null' ? null : serializedValue(column, inputs.value[column.name])
  }
  emit('save', { curated_values: curatedValues, notes: notes.value.trim() || null })
}

onBeforeUnmount(() => {
  if (nameCheckTimer) clearTimeout(nameCheckTimer)
  nameCheckSequence += 1
})
</script>

<style scoped>
.curation-fields {
  display: grid;
  gap: 16px;
}

.curation-field {
  display: grid;
  gap: 8px;
}
</style>
