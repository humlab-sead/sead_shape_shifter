<template>
  <v-dialog :model-value="true" max-width="720" @update:model-value="emit('cancel')">
    <v-card data-testid="group-under-dialog">
      <v-card-title> Group {{ childKeys.length }} {{ childKeys.length === 1 ? 'row' : 'rows' }} under… </v-card-title>

      <template v-if="!parent">
        <v-card-text>
          <v-text-field
            v-model="query"
            data-testid="group-parent-search"
            label="Search parent rows by label or business key"
            density="compact"
            variant="outlined"
            autofocus
            hide-details
            class="mb-2"
            @keydown.down.prevent="highlight(1)"
            @keydown.up.prevent="highlight(-1)"
            @keydown.enter.prevent="chooseHighlighted"
          />
          <div class="text-caption mb-1" data-testid="group-parent-count">
            {{ matches.length }} possible {{ matches.length === 1 ? 'parent' : 'parents'
            }}<template v-if="matches.length > shown.length">; showing the first {{ shown.length }}</template>
          </div>
          <div ref="list" class="group-parent-list" role="listbox" aria-label="Possible parent rows">
            <div
              v-for="(option, index) in shown"
              :key="option.key"
              class="group-parent-option"
              :class="{ 'group-parent-option--highlighted': index === highlighted }"
              data-testid="group-parent-option"
              role="option"
              :aria-selected="index === highlighted"
              @click="choose(option.key)"
            >
              <span class="font-weight-medium">{{ option.label }}</span>
              <span class="text-caption ms-2">{{ option.key }}</span>
              <v-chip v-if="option.selected" size="x-small" class="ms-2" data-testid="group-parent-selected">
                selected
              </v-chip>
              <v-spacer />
              <span class="text-caption">{{ option.status }}</span>
            </div>
          </div>
        </v-card-text>
        <v-card-actions>
          <v-spacer />
          <v-btn data-testid="group-cancel" variant="text" @click="emit('cancel')">Cancel</v-btn>
        </v-card-actions>
      </template>

      <template v-else>
        <v-card-text>
          <p class="mb-2" data-testid="group-chosen-parent">
            Parent: <strong>{{ parent.label }}</strong> ({{ parent.key }}) · {{ parent.status }}
          </p>
          <v-alert v-if="blockedColumns.length" type="error" variant="tonal" class="mb-2" data-testid="group-blocked">
            These rows cannot be grouped because their values differ in: {{ blockedColumns.join(', ') }}.
          </v-alert>
          <v-alert
            v-if="warningColumns.length"
            type="warning"
            variant="tonal"
            class="mb-2"
            data-testid="group-property-warning"
          >
            The rows differ in these matching properties: {{ warningColumns.join(', ') }}. Check that they mean the same
            record.
          </v-alert>
          <div v-if="removals.length" data-testid="group-removals">
            <p class="mb-1">
              A grouped row takes the decision of its parent. Saving removes the following from the selected rows.
            </p>
            <v-alert v-if="removesNotes" type="warning" variant="tonal" density="compact" class="mb-2">
              Notes are not kept.
            </v-alert>
            <ul class="group-removal-list">
              <li v-for="removal in removals" :key="removal.key" class="text-caption">
                <strong>{{ removal.key }}</strong
                >: {{ removal.parts.join('; ') }}
              </li>
            </ul>
          </div>
        </v-card-text>
        <v-card-actions>
          <v-btn data-testid="group-back" variant="text" @click="back">Back</v-btn>
          <v-spacer />
          <v-btn data-testid="group-cancel" variant="text" @click="emit('cancel')">Cancel</v-btn>
          <v-btn
            ref="confirmButton"
            data-testid="group-confirm"
            variant="elevated"
            color="primary"
            :disabled="blockedColumns.length > 0"
            @click="emit('confirm', parent.key)"
          >
            Group
          </v-btn>
        </v-card-actions>
      </template>
    </v-card>
  </v-dialog>
</template>

<script setup lang="ts">
import { computed, nextTick, ref, watch, type ComponentPublicInstance } from 'vue'
import { hasCatalogEntry } from '@/utils/reconciliationDecision'
import { curationValuesToDiscard, formatCurationValue } from '@/utils/reconciliationDrafts'
import { buildGroupIndex, differingColumns, rowLabel } from '@/utils/reconciliationGroups'
import { rowKey } from '@/utils/reconciliationReview'
import type { ReconciliationPreviewRow, StagedDecision, WorkspaceRowDraft } from '@/types/reconciliation'

interface Props {
  /** The business keys of the rows to group. */
  selectedKeys: string[]
  previewRows: ReconciliationPreviewRow[]
  rowDrafts: Record<string, WorkspaceRowDraft>
  decisions: Record<string, StagedDecision>
  targetField: string
  /** The specification's mapping from matching property to source column. */
  propertyMappings: Record<string, string>
  /** Columns whose values must be equal for rows in one group. */
  foreignKeyColumns: string[]
}

interface ParentOption {
  key: string
  label: string
  status: string
  /** True for one of the rows being grouped. Choosing it makes the other selected rows its children. */
  selected: boolean
}

const props = defineProps<Props>()

const emit = defineEmits<{
  confirm: [parentKey: string]
  cancel: []
}>()

/** The list is not virtualized, so only the first matches are rendered. */
const SHOWN_LIMIT = 100

const STATUS_LABELS: Record<string, string> = {
  accepted: 'Accepted',
  'local-only': 'New',
  rejected: 'Rejected',
}

const query = ref('')
const highlighted = ref(0)
const parentKey = ref<string | null>(null)
const list = ref<HTMLElement | null>(null)
const confirmButton = ref<ComponentPublicInstance | null>(null)

const groups = computed(() => buildGroupIndex(props.previewRows, props.decisions))

function statusText(row: ReconciliationPreviewRow, key: string): string {
  const staged = props.decisions[key]
  const status = staged?.status ?? row.status
  const targetId = staged ? (staged.status === 'accepted' ? staged.target_id : null) : row.target_id
  const label = (status && STATUS_LABELS[status]) || 'Undecided'
  return `${label}${targetId != null ? ` · target ID ${targetId}` : ''}${staged ? ' · unsaved' : ''}`
}

function optionFor(row: ReconciliationPreviewRow, selected: boolean): ParentOption {
  const key = rowKey(row)!
  return { key, label: rowLabel(row, props.targetField, key), status: statusText(row, key), selected }
}

/**
 * The selected rows that could be the parent, in the order given (the top row of the grid first).
 * With one selected row there is nothing to group under it, so none are offered.
 */
const selectedOptions = computed<ParentOption[]>(() => {
  if (props.selectedKeys.length < 2) return []
  const none = new Set<string>()
  return props.selectedKeys
    .map((key) => groups.value.row(key))
    .filter((row): row is ReconciliationPreviewRow => row !== undefined && groups.value.canBeParent(row, none))
    .map((row) => optionFor(row, true))
})

const options = computed<ParentOption[]>(() => {
  const selected = new Set(props.selectedKeys)
  const others = props.previewRows
    .filter((row) => groups.value.canBeParent(row, selected))
    .map((row) => optionFor(row, false))
  return [...selectedOptions.value, ...others]
})

const matches = computed(() => {
  const text = (query.value ?? '').trim().toLowerCase()
  if (!text) return options.value
  return options.value.filter(
    (option) => option.label.toLowerCase().includes(text) || option.key.toLowerCase().includes(text)
  )
})

const shown = computed(() => matches.value.slice(0, SHOWN_LIMIT))

watch(query, () => {
  highlighted.value = 0
})

function highlight(step: number) {
  if (shown.value.length === 0) return
  highlighted.value = Math.min(Math.max(highlighted.value + step, 0), shown.value.length - 1)
  void nextTick(() => {
    const element = list.value?.children[highlighted.value]
    element?.scrollIntoView?.({ block: 'nearest' })
  })
}

function chooseHighlighted() {
  const option = shown.value[highlighted.value]
  if (option) choose(option.key)
}

const parent = computed(() => options.value.find((option) => option.key === parentKey.value) ?? null)

/** The rows that take the parent's decision: the selected rows, without the parent when it is one of them. */
const childKeys = computed(() => props.selectedKeys.filter((key) => key !== parentKey.value))

/** The selected rows, the chosen parent and the rows already in its group. */
const members = computed(() => {
  const key = parentKey.value
  if (!key) return []
  return [...new Set([key, ...childKeys.value, ...groups.value.children(key)])]
    .map((member) => groups.value.row(member))
    .filter((row): row is ReconciliationPreviewRow => row !== undefined)
})

const blockedColumns = computed(() => differingColumns(members.value, props.foreignKeyColumns))

const warningColumns = computed(() => {
  const excluded = new Set([props.targetField, ...props.foreignKeyColumns])
  const columns = [...new Set(Object.values(props.propertyMappings))].filter((column) => !excluded.has(column))
  return differingColumns(members.value, columns)
})

function describe(status: string, targetId: number | null | undefined): string {
  return `${STATUS_LABELS[status] ?? 'Proposed'}${targetId != null ? `, target ID ${targetId}` : ''}`
}

/** What grouping removes from each row that becomes a child and has a decision or notes. */
const removals = computed(() =>
  childKeys.value.flatMap((key) => {
    const row = groups.value.row(key)
    if (!row) return []
    const draft = props.rowDrafts[key]
    const staged = draft?.decision
    const parts: string[] = []
    if (row.status && hasCatalogEntry(row.status, row.notes)) {
      parts.push(`saved decision: ${describe(row.status, row.target_id)}`)
    }
    if (staged) {
      parts.push(`staged decision: ${describe(staged.status, staged.status === 'accepted' ? staged.target_id : null)}`)
    }
    const notes = [...new Set([row.notes?.trim(), draft?.notes.trim()].filter(Boolean))]
    if (notes.length) parts.push(`notes: ${notes.join(' / ')}`)
    const values = Object.entries(curationValuesToDiscard(draft, row))
    if (values.length) {
      const text = values.map(([column, value]) => `${column} = ${formatCurationValue(value)}`).join(', ')
      parts.push(`New insert values that will be discarded: ${text}`)
    }
    return parts.length ? [{ key, parts, hasNotes: notes.length > 0 }] : []
  })
)

const removesNotes = computed(() => removals.value.some((removal) => removal.hasNotes))

/** Choose the parent. The rows are grouped at once when there is nothing to confirm or report. */
function choose(key: string) {
  parentKey.value = key
  if (!blockedColumns.value.length && !warningColumns.value.length && !removals.value.length) {
    emit('confirm', key)
    return
  }
  void nextTick(() => (confirmButton.value?.$el as HTMLElement | undefined)?.focus())
}

function back() {
  parentKey.value = null
}
</script>

<style scoped>
.group-parent-list {
  max-height: 360px;
  overflow-y: auto;
}

.group-parent-option {
  display: flex;
  align-items: center;
  padding: 4px 8px;
  cursor: pointer;
}

.group-parent-option--highlighted,
.group-parent-option:hover {
  background-color: rgba(var(--v-theme-primary), 0.16);
}

.group-removal-list {
  max-height: 240px;
  overflow-y: auto;
  padding-left: 20px;
}
</style>
