<template>
  <div
    ref="workspaceRoot"
    class="reconciliation-workspace"
    data-testid="reconciliation-workspace"
    @keydown.capture="handleKeydown"
  >
    <v-alert
      v-if="capabilityState === 'loading'"
      type="info"
      variant="tonal"
      class="mb-4"
      data-testid="workspace-loading"
    >
      <div class="d-flex align-center">
        <v-progress-circular indeterminate size="20" color="primary" class="mr-3" />
        Loading review capabilities from the reconciliation service...
      </div>
    </v-alert>

    <v-alert v-else-if="fallbackMessage" type="warning" variant="tonal" class="mb-4" data-testid="workspace-fallback">
      <v-alert-title>Record review is unavailable</v-alert-title>
      <p class="mb-2">{{ fallbackMessage }}</p>
      <p class="text-caption mb-3">
        The existing review grid, single-row decisions, and manual links remain available.
      </p>
      <v-btn data-testid="workspace-use-legacy" variant="tonal" size="small" @click="emit('fallback')">
        Use the review grid instead
      </v-btn>
    </v-alert>

    <template v-else>
      <v-alert v-if="saveError" type="error" variant="tonal" class="mb-4" data-testid="workspace-save-error">
        {{ saveError }}
      </v-alert>
      <div v-if="saveIssues.length" class="mb-4" data-testid="workspace-save-issues">
        <div v-for="(issue, index) in saveIssues" :key="index" class="text-caption text-error">
          {{ issue.local_key_value ? `${issue.local_key_value}: ` : '' }}{{ issue.message }}
        </div>
      </div>
      <v-alert v-if="saveSummary" type="success" variant="tonal" class="mb-4" data-testid="workspace-save-summary">
        {{ saveSummary }}
      </v-alert>

      <div
        ref="workspaceLayout"
        class="workspace-layout"
        :style="{
          '--queue-width': `${queueWidth}px`,
          '--workspace-height': workspaceHeight === null ? undefined : `${workspaceHeight}px`,
        }"
      >
        <v-card variant="outlined" class="workspace-queue">
          <v-card-title class="text-subtitle-1 d-flex align-center justify-space-between">
            <span>Needs review</span>
            <v-chip size="small" variant="tonal" data-testid="workspace-queue-count">{{ queueRows.length }}</v-chip>
          </v-card-title>
          <v-card-subtitle class="text-caption">
            {{ unsavedCount }} unsaved {{ unsavedCount === 1 ? 'decision' : 'decisions' }} staged
          </v-card-subtitle>
          <v-divider />
          <div class="workspace-grid-fill">
            <ReviewQueueGrid ref="queueGrid" :rows="queueRows" :active-key="activeKey" @select="focusRow" />
          </div>
        </v-card>

        <PaneDivider
          v-model="queueWidth"
          class="workspace-divider"
          data-testid="workspace-divider"
          label="Resize the Needs review pane"
          :min="QUEUE_WIDTH.min"
          :max="QUEUE_WIDTH.max"
        />

        <v-card variant="outlined" class="workspace-pane">
          <v-card-title
            class="workspace-pane-header text-subtitle-1 d-flex align-center justify-space-between"
            data-testid="workspace-pane-header"
          >
            <div class="workspace-pane-heading">
              <div class="workspace-pane-navigation">
                <v-btn data-testid="workspace-previous" variant="text" :disabled="!canGoPrevious" @click="previousRow">
                  Previous
                </v-btn>
                <v-btn data-testid="workspace-next" variant="text" :disabled="!canGoNext" @click="nextRow">Next</v-btn>
              </div>
              <div class="workspace-pane-context">
                <span class="workspace-pane-label font-weight-medium" :tabindex="activeEntry ? 0 : undefined">
                  {{ activeEntry?.label || 'Select a row' }}
                  <v-tooltip v-if="activeEntry" activator="parent" location="bottom">
                    <span data-testid="workspace-target-tooltip">{{ entityName }}.{{ targetField }}</span>
                  </v-tooltip>
                </span>
                <template v-if="activeEntry">
                  <span class="text-caption">
                    key: {{ activeEntry.key ?? 'none' }} ·
                    {{ activeEntry.savedStatus ? `saved ${activeEntry.savedStatus}` : 'no saved decision' }}
                  </span>
                  <span class="text-caption" data-testid="workspace-selection">
                    <template v-if="activeDraft.decision">
                      <v-icon size="x-small" class="mr-1">mdi-circle-edit-outline</v-icon>
                      <strong v-if="activeDraft.decision.status === 'accepted'">
                        Staged target {{ activeDraft.decision.name }} ({{ activeDraft.decision.id }})
                      </strong>
                      <strong v-else-if="activeDraft.decision.status === 'rejected'">Staged Reject</strong>
                      <strong v-else>Staged New (local-only) decision</strong>
                    </template>
                    <template v-else>nothing staged</template>
                  </span>
                </template>
              </div>
            </div>
            <v-tooltip location="bottom">
              <template #activator="{ props: helpButtonProps }">
                <v-btn
                  v-bind="helpButtonProps"
                  icon="mdi-help-circle-outline"
                  variant="text"
                  size="small"
                  data-testid="workspace-open-help"
                  aria-label="Open full help"
                  @click="emit('help')"
                />
              </template>
              Open full help
            </v-tooltip>
          </v-card-title>

          <v-card-text class="workspace-pane-body">
            <v-alert v-if="!activeEntry" type="info" variant="tonal" data-testid="workspace-no-active-row">
              Choose a row in Needs review to search or browse targets.
            </v-alert>

            <template v-else>
              <v-alert v-if="activeEntry.unreviewable" type="warning" variant="tonal" class="mb-4">
                <div class="font-weight-bold">This row cannot be reviewed</div>
                <div class="text-caption">{{ activeEntry.reason }}</div>
                <div class="text-caption">Correct the source data, then search again.</div>
              </v-alert>

              <div v-if="activeRowErrors.length" class="mb-4" data-testid="workspace-row-errors">
                <div class="text-caption text-error" v-for="(message, index) in activeRowErrors" :key="index">
                  {{ message }}
                </div>
              </div>

              <div class="d-flex align-center mb-4">
                <v-tabs
                  v-model="mode"
                  density="compact"
                  bg-color="transparent"
                  class="workspace-mode-tabs"
                  data-testid="workspace-mode-toggle"
                  @update:model-value="onModeChange"
                >
                  <v-tab
                    value="search"
                    data-testid="workspace-mode-search"
                    :disabled="!capabilities?.type.search_supported && !capabilities?.type.identifier_search_supported"
                  >
                    <v-icon start size="small">mdi-magnify</v-icon>
                    Search
                  </v-tab>
                  <v-tab
                    value="browse"
                    data-testid="workspace-mode-browse"
                    :disabled="!capabilities?.type.browse_supported"
                  >
                    <v-icon start size="small">mdi-format-list-bulleted</v-icon>
                    Browse
                  </v-tab>
                </v-tabs>
                <v-tooltip location="top" max-width="320">
                  <template #activator="{ props: helpProps }">
                    <v-btn
                      v-bind="helpProps"
                      icon="mdi-lightbulb-on-outline"
                      variant="text"
                      size="small"
                      class="ml-2"
                      data-testid="workspace-mode-help"
                      :aria-label="`${activeModeHelp.label} help`"
                    />
                  </template>
                  <div class="font-weight-bold mb-1">{{ activeModeHelp.label }}</div>
                  <div v-for="tip in activeModeHelp.tips" :key="tip" class="mb-1">• {{ tip }}</div>
                </v-tooltip>
              </div>

              <div
                v-if="modeAvailabilityHint"
                class="text-caption text-medium-emphasis mb-2"
                data-testid="workspace-mode-unavailable"
              >
                {{ modeAvailabilityHint }}
              </div>

              <RecordSearchPanel v-if="mode === 'search'" :selection="selection" />
              <RecordBrowsePanel v-else :selection="selection" />

              <v-textarea
                :model-value="activeDraft.notes"
                data-testid="workspace-notes"
                label="Notes (optional)"
                rows="2"
                density="compact"
                variant="outlined"
                class="mt-2"
                hide-details
                @update:model-value="updateActiveDraft({ notes: $event })"
              />
              <div v-if="Object.keys(displayedCurationValues).length" class="mt-3" data-testid="workspace-curated-values">
                <div class="text-caption font-weight-medium">Saved or staged New insert values</div>
                <div v-for="(value, column) in displayedCurationValues" :key="column" class="text-caption">
                  {{ column }}: {{ formatCurationValue(value) }}
                </div>
              </div>
            </template>
          </v-card-text>

          <v-card-actions class="flex-wrap px-4 pb-4 workspace-gap" data-testid="workspace-actions">
            <template v-if="activeEntry">
              <v-tooltip location="top" max-width="280">
                <template #activator="{ props: stageProps }">
                  <v-btn
                    v-bind="stageProps"
                    data-testid="workspace-stage-next"
                    variant="elevated"
                    color="primary"
                    :disabled="!selectedRecord || selectedRecord.target_id === null"
                    @click="stageSelected"
                  >
                    Stage selected
                  </v-btn>
                </template>
                Stages the selected target and moves to the next row. Saving is separate.
              </v-tooltip>
              <v-tooltip location="top" max-width="280">
                <template #activator="{ props: newProps }">
                  <v-btn
                    v-bind="newProps"
                    data-testid="workspace-stage-new"
                    variant="tonal"
                    color="primary"
                    @click="stageNew"
                  >
                    {{ activeEntry.savedStatus === 'local-only' || activeDraft.decision?.status === 'local-only' ? 'Edit New values' : 'Stage New' }}
                  </v-btn>
                </template>
                Approves later new-record handling for this row and moves to the next row. It does not create a record.
              </v-tooltip>
              <v-btn data-testid="workspace-skip" variant="text" @click="skipRow">Skip for now</v-btn>
              <v-btn
                data-testid="workspace-clear-draft"
                variant="text"
                :disabled="!activeDraft.decision"
                @click="clearDraft"
              >
                Clear staged
              </v-btn>
            </template>
            <!-- An auto margin keeps Save on the right when the row wraps. -->
            <v-btn
              class="ms-auto"
              data-testid="workspace-save"
              variant="elevated"
              color="primary"
              :loading="saving"
              :disabled="saving || unsavedCount === 0"
              @click="saveDecisions"
            >
              Save decisions ({{ unsavedCount }})
            </v-btn>
          </v-card-actions>
        </v-card>
      </div>

      <v-dialog :model-value="conflict !== null" max-width="640" persistent data-testid="workspace-conflict-dialog">
        <v-card>
          <v-card-title>Saved decisions changed since this workspace loaded</v-card-title>
          <v-card-text>
            <p class="mb-2">
              These rows already have a saved decision that changed after this workspace loaded them. Saving now
              replaces the newer decision for each listed row.
            </p>
            <ul class="mb-2">
              <li v-for="change in conflictChanges" :key="change.key" class="text-caption">
                {{ change.key }}: loaded
                {{
                  change.loaded
                    ? `${change.loaded.status ?? 'none'} / target ${change.loaded.target_id ?? 'none'}`
                    : 'no decision'
                }}, now
                {{
                  change.current
                    ? `${change.current.status ?? 'none'} / target ${change.current.target_id ?? 'none'}`
                    : 'no decision'
                }}
              </li>
            </ul>
            <p class="text-caption mb-2">
              This comparison runs before the save and is advisory. A change made between the comparison and the save is
              still replaced, because the save has no expected-state field.
            </p>
            <p class="text-caption">Your staged decisions stay exactly as they are unless you confirm.</p>
          </v-card-text>
          <v-card-actions>
            <v-btn data-testid="workspace-conflict-cancel" variant="text" @click="cancelConflict"
              >Keep staged decisions</v-btn
            >
            <v-spacer />
            <v-btn
              data-testid="workspace-conflict-confirm"
              variant="elevated"
              color="primary"
              :loading="saving"
              @click="confirmConflict"
            >
              Replace and save once
            </v-btn>
          </v-card-actions>
        </v-card>
      </v-dialog>

      <NewDecisionCurationDialog
        v-model="curationDialog"
        :available="Boolean(props.curationOptions?.available)"
        :unavailable-message="props.curationOptionsError"
        :columns="props.curationOptions?.columns ?? []"
        :source-values="activeEntry?.row.curation_source_values ?? {}"
        :initial-values="newFormValues"
        :initial-notes="newFormNotes"
        :original-label="activeEntry?.label ?? ''"
        :other-new-names="newNamesElsewhere"
        :check-name="props.checkName"
        @save="saveCuratedNew"
      />

      <v-dialog v-model="discardCurationDialog" max-width="640" persistent data-testid="workspace-discard-curation">
        <v-card>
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
            <v-btn data-testid="workspace-discard-cancel" variant="text" @click="cancelDiscardCuration">Cancel</v-btn>
            <v-spacer />
            <v-btn data-testid="workspace-discard-confirm" color="error" variant="tonal" @click="confirmDiscardCuration">
              Replace New decision
            </v-btn>
          </v-card-actions>
        </v-card>
      </v-dialog>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { useReconciliationStore } from '@/stores/reconciliation'
import {
  activateReviewWorkspaceHelp,
  clearReviewWorkspaceNotices,
  setReviewWorkspaceHelpMode,
  setReviewWorkspaceNotices,
} from '@/composables/useReviewWorkspaceHelp'
import { reconciliationWorkspaceHelp } from './reconciliationHelp'
import { useFillViewportHeight } from '@/composables/useFillViewportHeight'
import PaneDivider from './PaneDivider.vue'
import ReviewQueueGrid from './ReviewQueueGrid.vue'
import RecordBrowsePanel from './RecordBrowsePanel.vue'
import RecordSearchPanel from './RecordSearchPanel.vue'
import { useRecordSelection } from '@/composables/useRecordSelection'
import { QUEUE_WIDTH, readQueueWidth, storeQueueWidth, type ReviewQueueEntry } from './reviewQueue'
import { isHiddenWhenReviewed, isUnreviewable, rowErrors, rowKey } from '@/utils/reconciliationReview'
import {
  buildDecisionDrafts,
  curationValuesToDiscard,
  displayedValuesFor,
  emptyRowDraft,
  expectedCuratedValuesFor,
  formatCurationValue,
  initialCurationNotes,
  initialCurationValues,
  otherNewNames,
  reconciliationErrorMessage,
  saveSummaryText,
  shownCurationValues,
} from '@/utils/reconciliationDrafts'
import type {
  DecisionBatchIssue,
  DecisionBatchResult,
  DecisionState,
  CurationOptionsResponse,
  CuratedValues,
  ReconciliationPreviewRow,
  ReconciliationSelectionDescriptor,
  SelectionRecord,
  WorkspaceDraft,
  WorkspaceRowDraft,
} from '@/types/reconciliation'
import NewDecisionCurationDialog from './NewDecisionCurationDialog.vue'

interface Props {
  projectName: string
  entityName: string
  targetField: string
  serviceType: string | null
  previewRows: ReconciliationPreviewRow[]
  selectionDescriptor: ReconciliationSelectionDescriptor | null
  curationOptions?: CurationOptionsResponse | null
  curationOptionsError?: string | null
  checkName?: (name: string) => Promise<{ coverage: 'complete' | 'limited' | 'unavailable'; duplicate: boolean; message: string }>
}

const props = defineProps<Props>()

type PendingDiscardAction =
  | { kind: 'stage-selected'; record: SelectionRecord; values: CuratedValues }
  | { kind: 'clear-draft'; values: CuratedValues }

const emit = defineEmits<{
  fallback: []
  help: []
  saved: [result: DecisionBatchResult]
}>()

const reconciliationStore = useReconciliationStore()
const workspaceLayout = ref<HTMLElement | null>(null)
// The grids set their own minimum heights, so the layout needs none.
const workspaceHeight = useFillViewportHeight(workspaceLayout, 0)
const workspaceRoot = ref<HTMLDivElement | null>(null)
const queueGrid = ref<InstanceType<typeof ReviewQueueGrid> | null>(null)
const queueWidth = ref(readQueueWidth())
watch(queueWidth, storeQueueWidth)

const activeKey = ref<string | null>(null)
const selection = useRecordSelection({
  scope: () => [props.projectName, props.entityName, props.targetField],
  selectionDescriptor: () => props.selectionDescriptor,
  activeKey: () => activeKey.value,
  onChange: () => persistDraft(),
})
const {
  composing,
  capabilities,
  capabilityState,
  fallbackMessage,
  mode,
  selectedRecord,
  loadCapabilities,
  invalidateSelection,
  clearSearchResults,
  resetBrowse,
  restartPendingSearch,
  onModeChange,
} = selection
const activeModeHelp = computed(() => reconciliationWorkspaceHelp.modes[mode.value])
let releaseWorkspaceHelp: (() => void) | null = null

/**
 * Explain a disabled mode instead of leaving two greyed-out buttons.
 *
 * Vuetify disabled buttons ignore pointer events, so a tooltip on the button
 * itself never opens. A caption is always readable.
 */
const modeAvailabilityHint = computed(() => {
  const flags = capabilities.value?.type
  if (!flags) return ''
  const reasons: string[] = []
  if (!flags.search_supported && !flags.identifier_search_supported) {
    reasons.push('Search is unavailable because this target type does not support text or identifier search.')
  }
  if (!flags.browse_supported) {
    reasons.push('Browse is unavailable because this target type cannot list its complete record set.')
  }
  return reasons.join(' ')
})

const saving = ref(false)
const saveError = ref<string | null>(null)
const saveIssues = ref<DecisionBatchIssue[]>([])
const saveSummary = ref<string | null>(null)
const conflict = ref<{ keys: string[]; current: Record<string, DecisionState> } | null>(null)

const rowsByKey = ref<Record<string, WorkspaceRowDraft>>({})
const loadedStates = ref<Record<string, DecisionState>>({})
const curationDialog = ref(false)
const discardCurationDialog = ref(false)
const pendingDiscard = ref<PendingDiscardAction | null>(null)

const activeDraft = computed<WorkspaceRowDraft>(() => {
  const key = activeKey.value
  if (!key) return emptyRowDraft()
  return rowsByKey.value[key] ?? emptyRowDraft()
})

// ---------- Queue and row state ----------

function updateActiveDraft(change: Partial<WorkspaceRowDraft>) {
  const key = activeKey.value
  if (!key) return
  rowsByKey.value = { ...rowsByKey.value, [key]: { ...(rowsByKey.value[key] ?? emptyRowDraft()), ...change } }
  persistDraft()
}

function rowLabel(row: ReconciliationPreviewRow): string {
  const value = row[props.targetField]
  return value === null || value === undefined ? '' : String(value)
}

const activeRowErrors = computed(() => (activeEntry.value ? rowErrors(activeEntry.value.row) : []))

const queueRows = computed<ReviewQueueEntry[]>(() => {
  return props.previewRows
    .map((row, index) => {
      const key = rowKey(row)
      const errors = rowErrors(row)
      const status = typeof row.status === 'string' ? row.status : null
      return {
        key,
        index,
        label: rowLabel(row),
        unreviewable: isUnreviewable(row),
        reason: key === null ? 'No business key' : errors.length ? (errors[0] ?? 'Row has errors') : null,
        savedStatus: status && status !== 'proposed' ? status : null,
        staged: Boolean(key && rowsByKey.value[key]?.decision),
      }
    })
    .filter((entry) => !isHiddenWhenReviewed(props.previewRows[entry.index]!, entry.staged))
})

interface ActiveEntry extends ReviewQueueEntry {
  row: ReconciliationPreviewRow
}

const activeEntry = computed<ActiveEntry | null>(() => {
  const key = activeKey.value
  if (!key) return null
  const entry = queueRows.value.find((candidate) => candidate.key === key)
  const row = props.previewRows[entry?.index ?? -1]
  if (!entry || !row) return null
  return { ...entry, row }
})

const newFormValues = computed(() => initialCurationValues(activeDraft.value, activeEntry.value?.row))

const newFormNotes = computed(() => initialCurationNotes(activeDraft.value, activeEntry.value?.row))

const displayedCurationValues = computed(() => shownCurationValues(activeDraft.value, activeEntry.value?.row))

const newNamesElsewhere = computed(() =>
  otherNewNames(props.curationOptions?.columns ?? [], props.previewRows, rowsByKey.value, activeKey.value)
)

const reviewableQueue = computed(() => queueRows.value.filter((entry) => !entry.unreviewable && entry.key !== null))

const activeQueueIndex = computed(() => reviewableQueue.value.findIndex((entry) => entry.key === activeKey.value))
const canGoPrevious = computed(() => activeQueueIndex.value > 0)
const canGoNext = computed(
  () => activeQueueIndex.value >= 0 && activeQueueIndex.value < reviewableQueue.value.length - 1
)

const unsavedCount = computed(() => Object.values(rowsByKey.value).filter((draft) => draft.decision !== null).length)

const stagedKeys = computed(() =>
  Object.entries(rowsByKey.value)
    .filter(([, draft]) => draft.decision !== null)
    .map(([key]) => key)
)

function focusRow(entry: ReviewQueueEntry) {
  if (entry.unreviewable || !entry.key) return
  if (entry.key !== activeKey.value) {
    activeKey.value = entry.key
    invalidateSelection()
    if (mode.value === 'search') restartPendingSearch()
  }
  persistDraft()
  void nextTick(() => {
    if (entry.key && activeKey.value === entry.key) queueGrid.value?.focusRow(entry.key)
  })
}

function nextRow() {
  const next = reviewableQueue.value[activeQueueIndex.value + 1]
  if (next?.key) focusRow(next)
}

function previousRow() {
  const previous = reviewableQueue.value[activeQueueIndex.value - 1]
  if (previous?.key) focusRow(previous)
}

/** Advance without staging anything; any draft already staged for this row stays. */
function skipRow() {
  nextRow()
}

function stageSelected() {
  const entry = activeEntry.value
  if (!entry || entry.unreviewable) return
  const record = selectedRecord.value
  if (!record || record.target_id === null) return
  const values = curationValuesToDiscard(activeDraft.value, entry.row)
  if (Object.keys(values).length > 0) {
    pendingDiscard.value = { kind: 'stage-selected', record, values }
    discardCurationDialog.value = true
    return
  }
  stageSelectedNow(record)
}

function stageSelectedNow(record: SelectionRecord) {
  const entry = activeEntry.value
  if (!entry || entry.unreviewable || record.target_id === null) return
  const expectedValues = expectedCuratedValuesFor(activeDraft.value, entry.row)
  updateActiveDraft({
    decision: {
      status: 'accepted',
      id: record.id,
      target_id: record.target_id,
      name: record.name,
      ...(expectedValues === undefined ? {} : { expected_curated_values: expectedValues }),
    },
    displayedValues: displayedValuesFor(entry.row),
  })
  nextRow()
}

function stageNew() {
  const entry = activeEntry.value
  if (!entry || entry.unreviewable) return
  curationDialog.value = true
}

function saveCuratedNew(value: { curated_values: CuratedValues; notes: string | null }) {
  const entry = activeEntry.value
  if (!entry || entry.unreviewable) return
  const expectedValues = expectedCuratedValuesFor(activeDraft.value, entry.row)
  updateActiveDraft({
    decision: {
      status: 'local-only',
      curated_values: value.curated_values,
      ...(expectedValues === undefined ? {} : { expected_curated_values: expectedValues }),
    },
    notes: value.notes ?? '',
    displayedValues: displayedValuesFor(entry.row),
  })
  curationDialog.value = false
  nextRow()
}

function clearDraft() {
  const values = activeDraft.value.decision?.status === 'local-only' ? activeDraft.value.decision.curated_values ?? {} : {}
  if (Object.keys(values).length > 0) {
    pendingDiscard.value = { kind: 'clear-draft', values }
    discardCurationDialog.value = true
    return
  }
  clearDraftNow()
}

function clearDraftNow() {
  updateActiveDraft({ decision: null })
}

function cancelDiscardCuration() {
  discardCurationDialog.value = false
  pendingDiscard.value = null
}

function confirmDiscardCuration() {
  const pending = pendingDiscard.value
  if (!pending) return
  discardCurationDialog.value = false
  pendingDiscard.value = null
  if (pending.kind === 'stage-selected') stageSelectedNow(pending.record)
  else clearDraftNow()
}

// ---------- Draft persistence ----------

function currentDraft(): WorkspaceDraft {
  return {
    focusedKey: activeKey.value,
    ...selection.draftState(),
    rows: JSON.parse(JSON.stringify(rowsByKey.value)) as Record<string, WorkspaceRowDraft>,
  }
}

function persistDraft() {
  const stored = reconciliationStore.saveWorkspaceDraft(
    props.projectName,
    props.entityName,
    props.targetField,
    currentDraft()
  )
  setReviewWorkspaceNotices({
    storageError: stored
      ? null
      : 'This browser could not store the draft, so the staged decisions are not durable. Save them before reloading or leaving this page.',
  })
}

function restoreDraft() {
  const { status, draft } = reconciliationStore.loadWorkspaceDraft(
    props.projectName,
    props.entityName,
    props.targetField
  )

  if (status === 'invalid') {
    setReviewWorkspaceNotices({
      restoreNotice:
        'The stored draft for this specification could not be read and was cleared. Nothing was reused from another specification.',
    })
    return
  }
  if (!draft) return

  selection.restoreState(draft)

  const presentKeys = new Set(
    props.previewRows.map((row) => row.local_key_value).filter((key): key is string => typeof key === 'string')
  )
  const restored: Record<string, WorkspaceRowDraft> = {}
  for (const [key, row] of Object.entries(draft.rows)) {
    if (presentKeys.has(key)) restored[key] = row
  }
  rowsByKey.value = restored

  const restoredCount = Object.values(restored).filter((row) => row.decision !== null).length
  if (restoredCount > 0) {
    setReviewWorkspaceNotices({
      restoreNotice: `Restored ${restoredCount} unsaved ${restoredCount === 1 ? 'decision' : 'decisions'}. No target selection or result list was restored.`,
    })
  }

  if (draft.focusedKey && reviewableQueue.value.some((entry) => entry.key === draft.focusedKey)) {
    activeKey.value = draft.focusedKey
  }
}

// ---------- Capabilities ----------

// ---------- Batch save with an advisory stale-view comparison ----------

const conflictChanges = computed(() => {
  if (!conflict.value) return []
  return conflict.value.keys.map((key) => ({
    key,
    loaded: loadedStates.value[key] ?? null,
    current: conflict.value?.current[key] ?? null,
  }))
})

async function saveDecisions() {
  if (saving.value || stagedKeys.value.length === 0) return
  saveError.value = null
  saveIssues.value = []
  saveSummary.value = null

  saving.value = true
  try {
    const current = await reconciliationStore.fetchSavedDecisionStates(
      props.projectName,
      props.entityName,
      props.targetField
    )
    const changed = reconciliationStore.changedDecisionKeys(loadedStates.value, current, stagedKeys.value)
    if (changed.length > 0) {
      conflict.value = { keys: changed, current }
      return
    }
  } catch (error) {
    saveError.value =
      `Saved decisions could not be compared before saving, so nothing was saved: ` +
      reconciliationErrorMessage(error, 'the catalog could not be read')
    return
  } finally {
    saving.value = false
  }

  await submitBatch()
}

async function submitBatch() {
  const drafts = buildDecisionDrafts(rowsByKey.value)
  if (saving.value) return
  if (drafts.length === 0) {
    conflict.value = null
    return
  }

  saving.value = true
  try {
    const result = await reconciliationStore.saveDecisionBatch(
      props.projectName,
      props.entityName,
      props.targetField,
      drafts
    )
    applySavedResult(result)
    conflict.value = null
  } catch (error) {
    saveError.value = reconciliationErrorMessage(error, 'The decision batch was not saved.')
    saveIssues.value = reconciliationStore.getDecisionBatchIssues(error)
    // Every draft stays staged so the reviewer can correct the reported rows.
  } finally {
    saving.value = false
  }
}

function applySavedResult(result: DecisionBatchResult) {
  const savedKeys = new Set(result.saved.map((saved) => saved.local_key_value))
  const nextRows = { ...rowsByKey.value }
  for (const key of savedKeys) {
    const draft = nextRows[key]
    if (draft) nextRows[key] = { ...draft, decision: null }
  }
  rowsByKey.value = nextRows

  const baseline = { ...loadedStates.value }
  for (const saved of result.saved) {
    baseline[saved.local_key_value] = {
      status: saved.status,
      target_id: saved.target_id ?? null,
      candidate_id: saved.candidate_id ?? null,
      notes: saved.notes ?? null,
    }
  }
  loadedStates.value = baseline

  saveSummary.value = saveSummaryText(result)

  persistDraft()

  const remaining = queueRows.value.find((entry) => !entry.unreviewable && entry.key && !savedKeys.has(entry.key))
  if (remaining?.key) {
    activeKey.value = remaining.key
  } else if (activeKey.value && savedKeys.has(activeKey.value)) {
    activeKey.value = null
  }

  emit('saved', result)
}

function cancelConflict() {
  conflict.value = null
}

async function confirmConflict() {
  await submitBatch()
}

// ---------- Keyboard and lifecycle ----------

function handleKeydown(event: KeyboardEvent) {
  if (event.isComposing || composing.value) return
  if (!event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return

  const actions: Record<string, () => void> = {
    ArrowRight: nextRow,
    ArrowLeft: previousRow,
    ArrowDown: skipRow,
    Enter: stageSelected,
    Backspace: stageNew,
  }
  const action = actions[event.key]
  if (!action) return
  event.preventDefault()
  action()
}

onMounted(async () => {
  releaseWorkspaceHelp = activateReviewWorkspaceHelp(mode.value)
  clearReviewWorkspaceNotices()
  loadedStates.value = reconciliationStore.decisionStatesFromPreview(props.previewRows)
  restoreDraft()
  await loadCapabilities()
})

onUnmounted(() => {
  clearReviewWorkspaceNotices()
  releaseWorkspaceHelp?.()
  releaseWorkspaceHelp = null
})

watch(mode, (next) => setReviewWorkspaceHelpMode(next))

watch(
  () => [props.projectName, props.entityName, props.targetField],
  () => {
    // A different specification is a different scope: drop in-memory state and reload.
    clearReviewWorkspaceNotices()
    rowsByKey.value = {}
    loadedStates.value = reconciliationStore.decisionStatesFromPreview(props.previewRows)
    activeKey.value = null
    invalidateSelection()
    clearSearchResults()
    resetBrowse()
    void loadCapabilities()
  }
)
</script>

<style scoped>
.workspace-pane-header {
  background-color: rgba(var(--v-theme-on-surface), 0.08);
}

.workspace-layout {
  /* A minimum, not a fixed height: in a short window the grids keep their own minimum and the page scrolls. */
  min-height: var(--workspace-height, 600px);
  display: grid;
  /* The second limit keeps room for the target pane in a narrow window. */
  grid-template-columns: max(220px, min(var(--queue-width), calc(100% - 436px))) 16px minmax(0, 1fr);
  align-items: stretch;
}

.workspace-queue,
.workspace-pane,
.workspace-pane-body {
  display: flex;
  flex-direction: column;
}

.workspace-queue > *,
.workspace-pane > *,
.workspace-pane-body > * {
  flex: 0 0 auto;
}

.workspace-pane > .workspace-pane-body,
.workspace-pane-body > .workspace-mode-body {
  flex: 1 0 auto;
}

/*
 * Takes the height left in its pane. The grid inside is positioned absolutely, so its number of rows does not
 * affect the pane height.
 */
.workspace-queue > .workspace-grid-fill {
  position: relative;
  flex: 1 0 0;
  min-height: 180px;
}

.workspace-grid-fill > :deep(.review-queue-grid) {
  position: absolute;
  inset: 0;
}

.workspace-divider {
  align-self: stretch;
}

.workspace-pane-heading {
  display: flex;
  flex: 1 1 auto;
  align-items: baseline;
  flex-wrap: wrap;
  column-gap: 12px;
  row-gap: 4px;
  min-width: 0;
}

.workspace-pane-navigation {
  display: flex;
  flex: 0 0 auto;
  align-items: center;
}

/* A fixed pale blue with dark text, so the reviewed row stands out in both themes. */
.workspace-pane-context {
  display: flex;
  flex: 1 1 0;
  align-items: baseline;
  flex-wrap: wrap;
  column-gap: 12px;
  min-width: 0;
  padding: 4px 12px;
  border-radius: 4px;
  background-color: #bbdefb;
  color: #102a43;
  white-space: normal;
  overflow-wrap: anywhere;
}

.workspace-pane-label {
  font-size: 1.125rem;
  line-height: 1.5;
}

/* Keep the mode tabs compact instead of stretching across the pane. */
.workspace-mode-tabs {
  flex: 0 1 auto;
  min-width: 0;
}

/* Vuetify has no base gap utility, so `gap-2` alone leaves rows flush. */
.workspace-gap {
  gap: 8px;
}

@media (max-width: 960px) {
  .workspace-queue > .workspace-grid-fill {
    min-height: 320px;
  }

  .workspace-layout {
    min-height: 0;
    grid-template-columns: minmax(0, 1fr);
    row-gap: 16px;
  }

  .workspace-divider {
    display: none;
  }
}
</style>
