<template>
  <v-card variant="outlined" class="decision-pane" data-testid="decision-pane">
    <v-card-text v-if="!row" class="decision-pane-body">
      <v-alert type="info" variant="tonal" data-testid="pane-no-row">Choose a row in the grid to review it.</v-alert>
    </v-card-text>

    <template v-else>
      <v-card-title class="decision-pane-header text-subtitle-1">
        <div class="decision-pane-context">
          <div class="d-flex align-center flex-wrap ga-2">
            <span class="font-weight-medium" data-testid="pane-label">{{ label || '(no label)' }}</span>
            <v-chip v-if="draft.decision" size="x-small" color="warning" variant="flat" data-testid="pane-unsaved">
              Unsaved
            </v-chip>
          </div>
        </div>
      </v-card-title>

      <v-card-text class="decision-pane-body">
        <v-alert v-if="!key" type="warning" variant="tonal" class="mb-3" data-testid="pane-keyless">
          {{ NO_KEY_REASON }} Correct the source data to review it.
        </v-alert>
        <v-alert v-if="parentKey" type="info" variant="tonal" class="mb-3" data-testid="pane-grouped">
          <div>
            Grouped under <strong>{{ keyLabel(parentKey) }}</strong> · {{ parentStatus }}
          </div>
          <div class="text-caption">This row takes the decision of its parent and has none of its own.</div>
          <div v-if="draft.decision?.status === 'ungrouped'" class="text-caption" data-testid="pane-ungroup-staged">
            It leaves the group when you save. Save before deciding this row.
          </div>
          <v-btn
            v-else-if="savedParentKey"
            data-testid="pane-ungroup"
            variant="tonal"
            size="small"
            class="mt-1"
            @click="key && drafts.stageUngrouped(key, savedParentKey)"
          >
            Ungroup
          </v-btn>
        </v-alert>
        <div v-if="children.length" class="mb-3" data-testid="pane-children">
          <div class="text-caption font-weight-medium">Rows grouped under this row ({{ children.length }})</div>
          <div class="pane-child-list">
            <div v-for="child in children" :key="child.key" class="d-flex align-center" data-testid="pane-child">
              <span class="text-caption">
                {{ child.key }}<template v-if="!child.missing"> · {{ child.label }}</template>
                <template v-if="child.missing"> · not in the source rows</template>
                <template v-if="child.staged"> · {{ child.staged }}</template>
              </span>
              <v-spacer />
              <v-btn
                v-if="child.canUngroup"
                data-testid="pane-ungroup-child"
                variant="text"
                size="x-small"
                :aria-label="`Ungroup ${child.key}`"
                @click="key && drafts.stageUngrouped(child.key, key)"
              >
                Ungroup
              </v-btn>
            </div>
          </div>
          <div class="text-caption">Ungroup the rows before rejecting this row.</div>
        </div>

        <div v-if="errors.length" class="mb-3" data-testid="pane-row-errors">
          <div v-for="(message, index) in errors" :key="index" class="text-caption text-error">{{ message }}</div>
          <div v-if="key" class="text-caption">
            A decision can be staged. The save refuses a row with a source error and names it.
          </div>
        </div>

        <v-alert
          v-if="invalidTranslation"
          type="warning"
          variant="tonal"
          class="mb-3"
          data-testid="pane-invalid-translation"
        >
          The search translation details are invalid.
        </v-alert>
        <div v-else-if="translation" class="mb-3 text-caption" data-testid="pane-translation">
          Search terms ({{ translation.source_language }} to {{ translation.target_language }}):
          {{ translation.terms.join(', ') }}
        </div>

        <div class="d-flex align-center">
          <v-tabs :model-value="tab" density="compact" bg-color="transparent" @update:model-value="onTabChange">
            <v-tab value="info" data-testid="pane-tab-info">Info</v-tab>
            <v-tab value="candidates" data-testid="pane-tab-candidates">Candidates ({{ candidates.length }})</v-tab>
            <v-tab value="search" data-testid="pane-tab-search" :disabled="!searchEnabled">Search</v-tab>
            <v-tab value="browse" data-testid="pane-tab-browse" :disabled="!browseEnabled">Browse</v-tab>
          </v-tabs>
          <v-tooltip v-if="tabAvailabilityNote" location="bottom" max-width="360">
            <template #activator="{ props: tipProps }">
              <v-icon
                v-bind="tipProps"
                icon="mdi-information-outline"
                size="small"
                class="ml-1"
                tabindex="0"
                :aria-label="tabAvailabilityNote"
                data-testid="pane-tab-unavailable"
              />
            </template>
            {{ tabAvailabilityNote }}
          </v-tooltip>
        </div>

        <v-alert
          v-if="actionError"
          type="error"
          variant="tonal"
          class="mt-2"
          closable
          data-testid="pane-error"
          @click:close="actionError = null"
        >
          {{ actionError }}
        </v-alert>

        <div v-if="tab === 'info'" class="decision-pane-mode mt-2">
          <ReconciliationInfoTab
            :row="row"
            :target-field="targetField"
            :property-mappings="entitySpec.property_mappings"
            :target-id="infoTarget.targetId"
            :origin="infoTarget.origin"
            :no-record-reason="infoTarget.reason"
            :record="details.record.value"
            :state="details.state.value"
            :error="details.error.value"
            :saved="savedText"
            :saved-status="row.status ?? null"
            :unsaved="unsavedText"
            :current-id="currentId"
            :parent-label="parentKey ? keyLabel(parentKey) : null"
            :curated-values="curationValues"
          />
        </div>

        <div v-else-if="tab === 'candidates'" class="decision-pane-mode mt-2">
          <div v-if="candidates.length" class="decision-pane-grid" data-testid="pane-candidates">
            <SelectionBrowseGrid
              :items="candidateRecords"
              :columns="candidateColumns"
              match-mode="ranked"
              :score-bands="scoreBands"
              :selected-id="selectedCandidate?.id ?? null"
              @select="selectCandidate"
            />
          </div>
          <div v-if="candidates.length" class="decision-pane-compare mt-2" data-testid="pane-candidate-compare">
            <ReconciliationCompareTable
              v-if="selectedCandidate"
              :row="row"
              :target-field="targetField"
              :property-mappings="entitySpec.property_mappings"
              :target-id="infoTarget.targetId"
              :origin="infoTarget.origin"
              :no-record-reason="infoTarget.reason"
              :record="details.record.value"
              :state="details.state.value"
              :error="details.error.value"
            />
            <p v-else class="text-body-2 text-medium-emphasis" data-testid="pane-compare-hint">
              Select a candidate to compare it with the source row.
            </p>
          </div>
          <div v-else class="text-center py-6" data-testid="pane-no-candidates">
            <p class="mb-3">No cached candidates.</p>
            <v-btn
              data-testid="pane-find-candidates"
              variant="tonal"
              color="primary"
              prepend-icon="mdi-auto-fix"
              class="mr-2 mb-2"
              :disabled="!matchEligibility.canMatch"
              @click="emit('find-candidates')"
            >
              Find Candidates
            </v-btn>
            <v-btn
              data-testid="pane-search-label"
              variant="tonal"
              prepend-icon="mdi-magnify"
              class="mb-2"
              :disabled="!searchEnabled"
              @click="searchForLabel"
            >
              Search for "{{ label }}"
            </v-btn>
            <div v-if="!matchEligibility.canMatch" class="text-caption" data-testid="pane-find-blocked">
              {{ matchEligibility.message }}
            </div>
          </div>
        </div>

        <template v-else-if="capabilitiesLoading">
          <div class="d-flex align-center mt-4" data-testid="pane-loading">
            <v-progress-circular indeterminate size="20" color="primary" class="mr-3" />
            Loading Search and Browse...
          </div>
        </template>

        <div v-else-if="tab === 'search' && unavailableReason" class="decision-pane-mode mt-2">
          <div class="text-caption mb-2" data-testid="pane-suggest-note">
            Search shows name suggestions only, with no record lookup. Reason: {{ unavailableReason }}
          </div>
          <v-text-field
            v-model="searchQuery"
            data-testid="pane-suggest-input"
            label="Search for suggestions (at least two characters)"
            variant="outlined"
            density="compact"
            hide-details
            :loading="suggestState === 'loading'"
            @update:model-value="onSuggestQueryChange"
            @keydown.enter="onSuggestEnter"
          />
          <v-alert
            v-if="suggestState === 'error'"
            type="error"
            variant="tonal"
            class="mt-2"
            data-testid="pane-suggest-error"
          >
            {{ suggestError }}
          </v-alert>
          <div v-else-if="suggestState === 'empty'" class="text-caption mt-2" data-testid="pane-suggest-empty">
            No suggestions matched. A miss does not mean this row is new.
          </div>
          <div v-if="suggestions.length" class="decision-pane-grid mt-2">
            <SelectionBrowseGrid
              :items="suggestions"
              :columns="CANDIDATE_COLUMNS"
              match-mode="ranked"
              :selected-id="selectedSuggestion?.id ?? null"
              @select="selectSuggestion"
            />
          </div>
        </div>

        <div v-else class="decision-pane-mode mt-2">
          <RecordSearchPanel v-if="tab === 'search'" class="decision-pane-panel" :selection="selection" />
          <RecordBrowsePanel v-else class="decision-pane-panel" :selection="selection" />
        </div>

        <v-textarea
          :model-value="draft.notes"
          data-testid="pane-notes"
          label="Notes (optional)"
          rows="1"
          auto-grow
          max-rows="3"
          density="compact"
          variant="outlined"
          class="mt-3"
          hide-details
          :disabled="!decidable"
          @update:model-value="onNotes"
        />
      </v-card-text>

      <v-card-actions class="flex-wrap px-4 pb-4 decision-pane-actions">
        <v-btn
          data-testid="pane-accept"
          variant="elevated"
          color="primary"
          :disabled="!decidable || !selected"
          @click="accept"
        >
          Accept
        </v-btn>
        <v-btn data-testid="pane-new" variant="tonal" color="primary" :disabled="!decidable" @click="openNew">
          {{ isNew ? 'Edit New values' : 'New…' }}
        </v-btn>
        <v-btn
          data-testid="pane-reject"
          variant="tonal"
          color="error"
          :disabled="!decidable || children.length > 0"
          @click="reject"
        >
          Reject
        </v-btn>
        <v-btn data-testid="pane-skip" variant="text" :disabled="!canGoNext" @click="emit('next')">Skip</v-btn>
        <v-btn v-if="draft.decision" data-testid="pane-clear-staged" variant="text" @click="clearStaged">
          Clear staged
        </v-btn>
        <v-spacer />
        <v-menu location="top end">
          <template #activator="{ props: moreProps }">
            <v-btn
              v-bind="moreProps"
              data-testid="pane-more"
              variant="text"
              append-icon="mdi-menu-down"
              :disabled="!key"
            >
              More
            </v-btn>
          </template>
          <v-list density="compact">
            <v-list-item
              data-testid="pane-manual-link"
              prepend-icon="mdi-link-variant"
              title="Manual link"
              @click="row && emit('manual-link', row)"
            />
            <v-list-item
              v-if="canRemoveSaved"
              data-testid="pane-remove-saved"
              prepend-icon="mdi-delete-outline"
              title="Remove saved data…"
              :disabled="removeDisabled"
              @click="row && emit('remove-saved-entry', row)"
            />
          </v-list>
        </v-menu>
      </v-card-actions>
    </template>

    <NewDecisionCurationDialog
      v-model="curationDialog"
      :available="Boolean(curationOptions?.available)"
      :unavailable-message="curationOptionsError"
      :columns="curationOptions?.columns ?? []"
      :source-values="row?.curation_source_values ?? {}"
      :initial-values="newFormValues"
      :initial-notes="newFormNotes"
      :original-label="label"
      :other-new-names="newNamesElsewhere"
      :check-name="checkName"
      @save="saveNew"
    />

    <v-dialog :model-value="pendingDiscard !== null" max-width="640" persistent>
      <v-card data-testid="pane-discard-curation">
        <v-card-title>Discard New values?</v-card-title>
        <v-card-text>
          <p class="mb-2">This action replaces the New decision. These curated insert values will be removed:</p>
          <ul>
            <li v-for="(value, column) in pendingDiscard?.values" :key="column">
              {{ column }}: {{ formatCurationValue(value) }}
            </li>
          </ul>
        </v-card-text>
        <v-card-actions>
          <v-btn data-testid="pane-discard-cancel" variant="text" @click="pendingDiscard = null">Cancel</v-btn>
          <v-spacer />
          <v-btn data-testid="pane-discard-confirm" color="error" variant="tonal" @click="confirmDiscard">
            Replace New decision
          </v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>
  </v-card>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRecordDetails } from '@/composables/useRecordDetails'
import { useRecordSelection } from '@/composables/useRecordSelection'
import type { ReviewDrafts } from '@/composables/useReviewDrafts'
import { useReconciliationStore } from '@/stores/reconciliation'
import {
  curationValuesToDiscard,
  emptyRowDraft,
  formatCurationValue,
  initialCurationNotes,
  initialCurationValues,
  otherNewNames,
  reconciliationErrorMessage,
  shownCurationValues,
} from '@/utils/reconciliationDrafts'
import type { CurrentIdSource } from '@/utils/reconciliationCurrentId'
import { buildGroupIndex, rowLabel } from '@/utils/reconciliationGroups'
import type { RecordOrigin } from '@/utils/reconciliationInfo'
import { rowErrors, rowKey, sourceValue, targetIdFromCandidateId } from '@/utils/reconciliationReview'
import type {
  CuratedValues,
  CurationOptionsResponse,
  EntityResolutionSet,
  ReconciliationCandidate,
  ReconciliationCompatibility,
  ReconciliationPreviewRow,
  ReconciliationSelectionDescriptor,
  ReconciliationTranslation,
  SelectionDisplayField,
  SelectionMode,
  SelectionRecord,
} from '@/types/reconciliation'
import NewDecisionCurationDialog from './NewDecisionCurationDialog.vue'
import ReconciliationCompareTable from './ReconciliationCompareTable.vue'
import ReconciliationInfoTab from './ReconciliationInfoTab.vue'
import RecordBrowsePanel from './RecordBrowsePanel.vue'
import RecordSearchPanel from './RecordSearchPanel.vue'
import SelectionBrowseGrid from './SelectionBrowseGrid.vue'

/** A tab a target can be chosen on. */
type ChooserTab = 'candidates' | SelectionMode
type PaneTab = 'info' | ChooserTab

interface Props {
  projectName: string
  entityName: string
  targetField: string
  /** The row being reviewed, as the preview returned it. */
  row: ReconciliationPreviewRow | null
  /** Position of that row in the preview rows. */
  rowIndex: number | null
  previewRows: ReconciliationPreviewRow[]
  entitySpec: EntityResolutionSet
  drafts: ReviewDrafts
  selectionDescriptor: ReconciliationSelectionDescriptor | null
  matchEligibility: ReconciliationCompatibility
  canGoNext: boolean
  /** True when the row has a saved decision, saved notes or a sidecar entry. */
  canRemoveSaved?: boolean
  removeDisabled?: boolean
  curationOptions?: CurationOptionsResponse | null
  curationOptionsError?: string | null
  /** The ID the row has now and where it comes from. */
  currentId?: { id: unknown; source: CurrentIdSource } | null
  checkName?: (
    name: string
  ) => Promise<{ coverage: 'complete' | 'limited' | 'unavailable'; duplicate: boolean; message: string }>
}

const props = withDefaults(defineProps<Props>(), {
  canRemoveSaved: false,
  removeDisabled: false,
  curationOptions: null,
  curationOptionsError: null,
  currentId: null,
  checkName: undefined,
})

const emit = defineEmits<{
  next: []
  /** A decision is ready to be staged; the view calls `apply` and moves to the next row. */
  decide: [apply: () => void]
  'manual-link': [row: ReconciliationPreviewRow]
  'remove-saved-entry': [row: ReconciliationPreviewRow]
  'find-candidates': []
}>()

const NO_KEY_REASON = 'This row has no business key, so no decision can be saved for it.'
const SUGGEST_DEBOUNCE_MS = 300
const SUGGEST_MIN_LENGTH = 2
const CANDIDATE_COLUMNS: SelectionDisplayField[] = [
  { name: 'name', source: 'record', label: 'Name', value_type: 'string', display: true },
  { name: 'description', source: 'record', label: 'Description', value_type: 'string', display: true },
  { name: 'target_id', source: 'record', label: 'ID', value_type: 'integer', display: true },
]

const reconciliationStore = useReconciliationStore()

const key = computed(() => (props.row ? rowKey(props.row) : null))
const label = computed(() => {
  const value = props.row ? sourceValue(props.row, props.targetField) : undefined
  return value === null || value === undefined ? '' : String(value)
})
const errors = computed(() => (props.row ? rowErrors(props.row) : []))
const savedText = computed(() => {
  const status = props.row?.status
  if (!status) return 'None'
  if (status === 'accepted') return `Accepted (${props.row?.target_id ?? '—'})`
  return status === 'local-only' ? 'New' : status === 'rejected' ? 'Rejected' : 'Proposed'
})
const candidates = computed(() => props.row?.candidates ?? [])
const translation = computed<ReconciliationTranslation | null>(() => {
  const value = props.row?.reconciliation_metadata?.translation
  if (
    !value ||
    typeof value.source_language !== 'string' ||
    typeof value.target_language !== 'string' ||
    !Array.isArray(value.terms) ||
    !value.terms.every((term) => typeof term === 'string')
  )
    return null
  return value
})
const invalidTranslation = computed(() => props.row?.reconciliation_metadata?.translation != null && !translation.value)
const candidateColumns = computed<SelectionDisplayField[]>(() =>
  translation.value
    ? [
        ...CANDIDATE_COLUMNS,
        { name: 'score_from', source: 'fields', label: 'Score from', value_type: 'string', display: true },
      ]
    : CANDIDATE_COLUMNS
)
const draft = computed(() => (key.value ? props.drafts.rowDrafts.value[key.value] : undefined) ?? emptyRowDraft())

// ---------- Groups ----------

const groups = computed(() => buildGroupIndex(props.previewRows, props.drafts.decisions.value))
const parentKey = computed(() => (key.value ? groups.value.parentOf(key.value) : null))
const savedParentKey = computed(() => (key.value ? groups.value.savedParent(key.value) : null))
/** A row without a key, or grouped under another row, cannot be decided. */
const decidable = computed(() => Boolean(key.value) && parentKey.value === null)

function keyLabel(other: string): string {
  return rowLabel(groups.value.row(other), props.targetField, other)
}

const STATUS_NAMES: Record<string, string> = { accepted: 'Accepted', 'local-only': 'New', rejected: 'Rejected' }

/** The parent's staged status, else its saved one. */
const parentStatus = computed(() => {
  const parent = parentKey.value
  if (!parent) return ''
  const row = groups.value.row(parent)
  if (!row) return 'the parent is not in the source rows'
  const staged = props.drafts.decisions.value[parent]?.status
  if (staged && STATUS_NAMES[staged]) return `${STATUS_NAMES[staged]} (unsaved)`
  return (row.status && STATUS_NAMES[row.status]) || 'Undecided'
})

const children = computed(() => {
  const parent = key.value
  if (!parent) return []
  const saved = new Set(groups.value.savedChildren(parent))
  return groups.value.children(parent).map((child) => {
    const staged = props.drafts.decisions.value[child]?.status
    return {
      key: child,
      label: keyLabel(child),
      missing: !groups.value.row(child),
      staged: staged === 'grouped' ? 'unsaved' : staged === 'ungrouped' ? 'leaves the group when saved' : null,
      canUngroup: saved.has(child) && staged !== 'ungrouped',
    }
  })
})

const unsavedText = computed(() => {
  const decision = draft.value.decision
  if (!decision) return 'None'
  if (decision.status === 'grouped') return `Group under ${keyLabel(decision.parent_key)}`
  if (decision.status === 'ungrouped') return `Ungroup from ${keyLabel(decision.parent_key)}`
  if (decision.status === 'accepted') return `Accept ${decision.name} (${decision.target_id})`
  return decision.status === 'rejected' ? 'Reject' : 'New'
})
const isNew = computed(() => draft.value.decision?.status === 'local-only' || props.row?.status === 'local-only')

// ---------- Search and Browse ----------

const selection = useRecordSelection({
  scope: () => [props.projectName, props.entityName, props.targetField],
  selectionDescriptor: () => props.selectionDescriptor,
  // A row without a key can still be searched; only its decisions are disabled.
  activeKey: () => key.value ?? (props.row ? `row-${props.rowIndex}` : null),
  onChange: () => props.drafts.setSelectionState(selection.draftState()),
})
selection.restoreState(props.drafts.selectionState.value)
const { capabilities, capabilityState, fallbackMessage, searchQuery, selectedRecord } = selection

const capabilitiesLoading = computed(() => capabilityState.value === 'loading')

/** Why record Search and Browse cannot be used for this specification, or null when they can. */
const unavailableReason = computed(() => {
  if (capabilityState.value === 'fallback') return fallbackMessage.value
  const flags = capabilities.value?.type
  if (flags && !flags.search_supported && !flags.identifier_search_supported && !flags.browse_supported) {
    return 'This target type does not support record search, identifier search or browse.'
  }
  return null
})

const searchEnabled = computed(() => {
  const flags = capabilities.value?.type
  if (unavailableReason.value || !flags) return true
  return flags.search_supported || flags.identifier_search_supported
})

const browseEnabled = computed(() => {
  if (unavailableReason.value) return false
  return capabilities.value ? capabilities.value.type.browse_supported : true
})

const modeAvailabilityHint = computed(() => {
  if (!searchEnabled.value) {
    return 'Search is unavailable because this target type does not support text or identifier search.'
  }
  if (!browseEnabled.value) {
    return 'Browse is unavailable because this target type cannot list its complete record set.'
  }
  return ''
})

/** Why a tab is disabled. It is shown on hover of an icon next to the tabs. */
const tabAvailabilityNote = computed(() =>
  unavailableReason.value ? `Browse is unavailable: ${unavailableReason.value}` : modeAvailabilityHint.value
)

// ---------- Suggestions, used when record search is unavailable ----------

const suggestions = ref<SelectionRecord[]>([])
const selectedSuggestion = ref<SelectionRecord | null>(null)
const suggestState = ref<'idle' | 'loading' | 'ready' | 'empty' | 'error'>('idle')
const suggestError = ref('')
let suggestSequence = 0
let suggestTimer: ReturnType<typeof setTimeout> | null = null

function suggestionRecord(candidate: ReconciliationCandidate): SelectionRecord {
  return {
    id: candidate.id,
    target_id: targetIdFromCandidateId(candidate.id),
    type: props.entitySpec.remote.service_type ?? '',
    name: candidate.name,
    description: candidate.description ?? null,
    fields: {},
    score: candidate.score ?? null,
  }
}

function stopSuggestTimer() {
  if (suggestTimer !== null) clearTimeout(suggestTimer)
  suggestTimer = null
}

async function runSuggest() {
  stopSuggestTimer()
  const query = searchQuery.value.trim()
  const sequence = (suggestSequence += 1)
  selectedSuggestion.value = null
  suggestError.value = ''
  if (query.length < SUGGEST_MIN_LENGTH) {
    suggestions.value = []
    suggestState.value = 'idle'
    return
  }
  suggestState.value = 'loading'
  try {
    const found = await reconciliationStore.suggestEntities(
      props.projectName,
      props.entityName,
      props.targetField,
      query
    )
    if (sequence !== suggestSequence) return
    suggestions.value = found.map(suggestionRecord)
    suggestState.value = found.length ? 'ready' : 'empty'
  } catch (error) {
    if (sequence !== suggestSequence) return
    suggestions.value = []
    suggestState.value = 'error'
    suggestError.value = reconciliationErrorMessage(error, 'The suggestions request failed.')
  }
}

function onSuggestQueryChange() {
  stopSuggestTimer()
  // Earlier results belong to another query, so they are neither shown nor selectable.
  suggestSequence += 1
  suggestions.value = []
  selectedSuggestion.value = null
  suggestError.value = ''
  const longEnough = searchQuery.value.trim().length >= SUGGEST_MIN_LENGTH
  suggestState.value = longEnough ? 'loading' : 'idle'
  if (longEnough) suggestTimer = setTimeout(() => void runSuggest(), SUGGEST_DEBOUNCE_MS)
  props.drafts.setSelectionState(selection.draftState())
}

function onSuggestEnter(event: KeyboardEvent) {
  if (event.altKey || event.isComposing) return
  event.preventDefault()
  void runSuggest()
}

function selectSuggestion(record: SelectionRecord) {
  selectedSuggestion.value = record
}

// ---------- Tabs and the active row ----------

const tab = ref<PaneTab>('candidates')
/** The last tab a target could be chosen on. Info shows what was selected there. */
const chooserTab = ref<ChooserTab>('candidates')
const selectedCandidate = ref<ReconciliationCandidate | null>(null)
const actionError = ref<string | null>(null)
/** A search asked for while the capabilities were still loading. */
let searchWhenReady = false

function clearSelection() {
  selectedCandidate.value = null
  selectedSuggestion.value = null
  selectedRecord.value = null
  actionError.value = null
}

/** Opens a chooser tab afresh: the selection is cleared, and Search or Browse is brought up to date. */
function openChooser(next: ChooserTab) {
  tab.value = next
  chooserTab.value = next
  if (next !== 'candidates') selection.onModeChange(next)
  clearSelection()
}

function showTab(next: PaneTab) {
  // Info, and the way back from it, keep the selection and the results as they are.
  if (next === 'info' || (tab.value === 'info' && next === chooserTab.value)) tab.value = next
  else openChooser(next)
}

function onTabChange(value: unknown) {
  showTab(value as PaneTab)
}

function defaultTab(): ChooserTab {
  if (candidates.value.length) return 'candidates'
  return searchEnabled.value ? 'search' : 'browse'
}

/** A row that already has a decision, or is grouped under another row, opens on Info. */
function opensOnInfo(): boolean {
  const status = props.row?.status
  const decided = Boolean(status) && status !== 'proposed'
  return decided || Boolean(draft.value.decision) || parentKey.value !== null
}

watch(
  () => [props.rowIndex, key.value],
  () => {
    searchWhenReady = false
    selection.invalidateSelection()
    clearSelection()
    // Opening a chooser also loads Browse, or sends a pending search again for this row.
    if (props.row) {
      openChooser(defaultTab())
      if (opensOnInfo()) tab.value = 'info'
    }
  },
  { immediate: true }
)

// Reloaded candidates can leave the selected one out of the list.
watch(candidates, (list) => {
  const current = selectedCandidate.value
  if (current) selectedCandidate.value = list.find((candidate) => candidate.id === current.id) ?? null
})

function runSearch() {
  if (unavailableReason.value) void runSuggest()
  else selection.submitSearch()
}

function searchForLabel() {
  showTab('search')
  searchQuery.value = label.value
  props.drafts.setSelectionState(selection.draftState())
  if (capabilitiesLoading.value) searchWhenReady = true
  else runSearch()
}

watch(capabilityState, (state) => {
  if (state === 'loading') return
  if (chooserTab.value === 'search' && !searchEnabled.value) {
    const onInfo = tab.value === 'info'
    openChooser('browse')
    if (onInfo) tab.value = 'info'
  }
  if (searchWhenReady && chooserTab.value === 'search') runSearch()
  searchWhenReady = false
})

onMounted(() => void selection.loadCapabilities())
onBeforeUnmount(stopSuggestTimer)

const candidateRecords = computed(() =>
  candidates.value.map((candidate) => ({
    ...suggestionRecord(candidate),
    fields: translation.value ? { score_from: candidate.matched_term ?? 'Original label' } : {},
  }))
)

const scoreBands = computed(() => ({
  review: props.entitySpec.review_threshold * 100,
  high: props.entitySpec.auto_accept_threshold * 100,
}))

function selectCandidate(record: SelectionRecord) {
  selectedCandidate.value = candidates.value.find((candidate) => candidate.id === record.id) ?? null
}

// ---------- Decisions ----------

/** What Accept would stage from the open tab, or on Info from the tab the selection was made on. */
const selected = computed<{ candidate: ReconciliationCandidate } | { record: SelectionRecord } | null>(() => {
  if (chooserTab.value === 'candidates') {
    return selectedCandidate.value ? { candidate: selectedCandidate.value } : null
  }
  const record =
    chooserTab.value === 'search' && unavailableReason.value ? selectedSuggestion.value : selectedRecord.value
  return record ? { record } : null
})

// ---------- Info ----------

const MAX_TARGET_ID = 2147483647

function isTargetId(value: unknown): boolean {
  const id = typeof value === 'string' && /^\d+$/.test(value) ? Number(value) : value
  return typeof id === 'number' && Number.isInteger(id) && id >= 0 && id <= MAX_TARGET_ID
}

interface InfoTarget {
  targetId: number | null
  origin: RecordOrigin | null
  /** Why there is no record to compare with. */
  reason: string
}

function target(value: unknown, origin: RecordOrigin, reason: string): InfoTarget {
  if (isTargetId(value)) return { targetId: Number(value), origin, reason: '' }
  return { targetId: null, origin: null, reason }
}

/** The record Info compares with: the selected one, else the staged, saved or active target. */
const infoTarget = computed<InfoTarget>(() => {
  const choice = selected.value
  if (choice) {
    const fromCandidates = 'candidate' in choice
    const record = fromCandidates ? suggestionRecord(choice.candidate) : choice.record
    return target(
      record.target_id,
      fromCandidates ? 'selected candidate' : 'selected record',
      `Candidate ID is not a numeric target ID: ${record.id}`
    )
  }
  const decision = draft.value.decision
  if (decision?.status === 'accepted') {
    return target(
      decision.target_id,
      'staged',
      `The staged target ID is not a non-negative integer: ${decision.target_id}`
    )
  }
  const savedId = props.row?.target_id
  if (savedId !== null && savedId !== undefined) {
    return target(savedId, 'saved', `The saved target ID is not a non-negative integer: ${savedId}`)
  }
  const current = props.currentId?.id
  if (current !== null && current !== undefined && String(current).trim() !== '') {
    return target(current, 'current', `The active ID is not a non-negative integer: ${String(current)}`)
  }
  return { targetId: null, origin: null, reason: '' }
})

// Kept here, not in the Info tab, so records already loaded survive tab changes.
const details = useRecordDetails({
  scope: () => [props.projectName, props.entityName, props.targetField],
  targetId: () => infoTarget.value.targetId,
  active: () =>
    props.row !== null && (tab.value === 'info' || (tab.value === 'candidates' && selectedCandidate.value !== null)),
})

const curationDialog = ref(false)
const pendingDiscard = ref<{ values: CuratedValues; run: () => void } | null>(null)

const curationValues = computed(() => shownCurationValues(draft.value, props.row ?? undefined))
const newFormValues = computed(() => initialCurationValues(draft.value, props.row ?? undefined))
const newFormNotes = computed(() => initialCurationNotes(draft.value, props.row ?? undefined))
const newNamesElsewhere = computed(() =>
  otherNewNames(props.curationOptions?.columns ?? [], props.previewRows, props.drafts.rowDrafts.value, key.value)
)

/** Run `run` now, or after the reviewer confirms that these curated values are removed. */
function confirmingDiscard(values: CuratedValues, run: () => void) {
  if (Object.keys(values).length > 0) pendingDiscard.value = { values, run }
  else run()
}

function confirmDiscard() {
  const pending = pendingDiscard.value
  pendingDiscard.value = null
  pending?.run()
}

function replacingDecision(apply: (rowKey: string) => void) {
  const current = key.value
  if (!current || !decidable.value) return
  confirmingDiscard(curationValuesToDiscard(draft.value, props.row ?? undefined), () =>
    emit('decide', () => apply(current))
  )
}

function accept() {
  const choice = selected.value
  if (!decidable.value || !choice) return
  const record = 'record' in choice ? choice.record : suggestionRecord(choice.candidate)
  if (record.target_id === null) {
    actionError.value = `Candidate ID is not a numeric target ID: ${record.id}`
    return
  }
  actionError.value = null
  replacingDecision((current) => props.drafts.stageAccepted(current, record))
}

function reject() {
  if (children.value.length) return
  replacingDecision((current) => props.drafts.stageRejected(current))
}

function openNew() {
  if (decidable.value) curationDialog.value = true
}

function saveNew(value: { curated_values: CuratedValues; notes: string | null }) {
  const current = key.value
  curationDialog.value = false
  if (current) emit('decide', () => props.drafts.stageNew(current, value.curated_values, value.notes))
}

function clearStaged() {
  const current = key.value
  if (!current) return
  const decision = draft.value.decision
  const values = decision?.status === 'local-only' ? (decision.curated_values ?? {}) : {}
  confirmingDiscard(values, () => props.drafts.clearStaged(current))
}

function onNotes(notes: string) {
  if (key.value) props.drafts.setNotes(key.value, notes)
}

defineExpose({ accept, openNew })
</script>

<style scoped>
.decision-pane,
.decision-pane-body,
.decision-pane-mode {
  display: flex;
  flex-direction: column;
}

.decision-pane {
  min-width: 0;
}

.decision-pane > *,
.decision-pane-body > *,
.decision-pane-mode > * {
  flex: 0 0 auto;
}

/* The body scrolls, so the decision buttons stay in view. */
.decision-pane > .decision-pane-body {
  flex: 1 1 0;
  min-height: 0;
  overflow: auto;
}

.decision-pane-body > .decision-pane-mode,
.decision-pane-mode > .decision-pane-panel {
  flex: 1 0 auto;
}

.decision-pane-mode > .decision-pane-grid {
  position: relative;
  flex: 1 0 0;
  min-height: 220px;
}

/* Candidates tab: the table takes the upper part and the comparison the lower part. */
.decision-pane-mode > .decision-pane-compare {
  flex: 0.8 1 0;
  min-height: 160px;
  overflow: auto;
}

.decision-pane-grid > :deep(.selection-browse-grid) {
  position: absolute;
  inset: 0;
}

.decision-pane-header {
  background-color: rgba(var(--v-theme-on-surface), 0.08);
}

/* A fixed pale blue with dark text, so the reviewed row stands out in both themes. */
.decision-pane-context {
  padding: 4px 12px;
  border-radius: 4px;
  background-color: #bbdefb;
  color: #102a43;
  white-space: normal;
  overflow-wrap: anywhere;
}

.decision-pane-actions {
  gap: 4px;
}

.pane-child-list {
  max-height: 160px;
  overflow-y: auto;
}

@media (max-width: 960px) {
  .decision-pane > .decision-pane-body {
    flex: 1 0 auto;
  }
}
</style>
