<template>
  <div class="reconciliation-review" data-testid="reconciliation-review" @keydown.capture="handleKeydown">
    <!--
      Shown in the toolbar of the parent when it gives places for them. They then lie outside the review element, so
      each needs the shortcut handler of its own.
    -->
    <div class="review-controls d-flex align-center justify-space-between" :class="{ 'mb-2': !toolbarTarget }">
      <Teleport :to="toolbarTarget ?? 'body'" :disabled="!toolbarTarget">
        <div class="review-save-row d-flex align-center flex-wrap" @keydown.capture="handleKeydown">
          <!-- A disabled primary button keeps its fill in the dark theme, so it is plain until there is work to save. -->
          <v-btn
            data-testid="review-save"
            :variant="unsavedCount ? 'elevated' : 'text'"
            :color="unsavedCount ? 'primary' : undefined"
            size="small"
            :loading="saving"
            :disabled="saving || unsavedCount === 0"
            @click="drafts.save()"
          >
            Save ({{ unsavedCount }})
          </v-btn>
          <v-btn
            data-testid="review-discard"
            variant="text"
            size="small"
            :disabled="saving || unsavedCount === 0"
            @click="discardDialog = true"
          >
            Discard
          </v-btn>
        </div>
      </Teleport>
      <Teleport :to="paneToggleTarget ?? 'body'" :disabled="!paneToggleTarget">
        <div @keydown.capture="handleKeydown">
          <v-btn
            data-testid="review-toggle-pane"
            variant="text"
            size="small"
            :prepend-icon="collapsed ? 'mdi-chevron-left' : 'mdi-chevron-right'"
            :aria-expanded="!collapsed"
            @click="collapsed = !collapsed"
          >
            {{ collapsed ? 'Show decision pane' : 'Hide decision pane' }}
          </v-btn>
        </div>
      </Teleport>
    </div>

    <v-alert v-if="saveError" type="error" variant="tonal" class="mb-2" data-testid="review-save-error">
      {{ saveError }}
    </v-alert>
    <div v-if="saveIssues.length" class="mb-2" data-testid="review-save-issues">
      <div v-for="(issue, index) in saveIssues" :key="index" class="text-caption text-error">
        {{ issue.local_key_value ? `${issue.local_key_value}: ` : '' }}{{ issue.message }}
      </div>
    </div>
    <v-alert
      v-if="restoreNotice"
      type="info"
      variant="tonal"
      density="compact"
      class="mb-2"
      closable
      data-testid="review-restore-notice"
      @click:close="drafts.restoreNotice.value = null"
    >
      {{ restoreNotice }}
    </v-alert>
    <v-alert
      v-if="storageError"
      type="warning"
      variant="tonal"
      density="compact"
      class="mb-2"
      data-testid="review-storage-error"
    >
      {{ storageError }}
    </v-alert>

    <div
      ref="layout"
      class="review-layout"
      :class="{ 'review-layout--collapsed': collapsed }"
      :style="{
        '--pane-width': `${paneWidth}px`,
        '--review-height': layoutHeight === null ? undefined : `${layoutHeight}px`,
      }"
    >
      <div class="review-grid">
        <ReconciliationGrid
          ref="grid"
          :entity-spec="entitySpec"
          :preview-data="previewRows"
          :mapping-data="mappingData"
          :target-field="targetField"
          :width-key="`${projectName}/${entityName}/${targetField}`"
          :loading="loading"
          :staged-decisions="decisions"
          :active-index="activeIndex"
          :can-go-previous="previousIndex !== null"
          :can-go-next="nextIndex !== null"
          @previous="move(previousIndex)"
          @next="move(nextIndex)"
          :grouping-available="curationOptions?.grouping_available ?? false"
          :grouping-unavailable-reason="curationOptions?.grouping_unavailable_reason ?? null"
          @group-under="groupKeys = $event"
          @select="activate"
          @order-changed="order = $event"
        />
      </div>
      <PaneDivider
        v-show="!collapsed"
        v-model="paneWidth"
        class="review-divider"
        data-testid="review-divider"
        side="right"
        label="Resize the decision pane"
        :min="PANE_WIDTH.min"
        :max="PANE_WIDTH.max"
      />
      <ReconciliationDecisionPane
        v-show="!collapsed"
        ref="pane"
        class="review-pane"
        :project-name="projectName"
        :entity-name="entityName"
        :target-field="targetField"
        :row="activeRow"
        :row-index="activeIndex"
        :preview-rows="previewRows"
        :entity-spec="entitySpec"
        :drafts="drafts"
        :selection-descriptor="selectionDescriptor"
        :match-eligibility="matchEligibility"
        :can-go-next="nextIndex !== null"
        :current-id="activeCurrentId"
        :can-remove-saved="activeRow !== null && hasRemovableData(activeRow, mappingData)"
        :remove-disabled="loading"
        :curation-options="curationOptions"
        :curation-options-error="curationOptionsError"
        :check-name="checkName"
        @next="move(nextIndex)"
        @decide="decide"
        @manual-link="emit('manual-link', $event)"
        @remove-saved-entry="emit('remove-saved-entry', $event)"
        @find-candidates="emit('find-candidates')"
      />
    </div>

    <GroupUnderDialog
      v-if="groupKeys"
      :selected-keys="groupKeys"
      :preview-rows="previewRows"
      :row-drafts="drafts.rowDrafts.value"
      :decisions="decisions"
      :target-field="targetField"
      :property-mappings="entitySpec.property_mappings"
      :foreign-key-columns="curationOptions?.group_foreign_key_columns ?? []"
      @confirm="groupSelected"
      @cancel="groupKeys = null"
    />

    <v-dialog v-model="discardDialog" max-width="480">
      <v-card data-testid="review-discard-dialog">
        <v-card-title>Discard unsaved decisions?</v-card-title>
        <v-card-text>
          {{ unsavedCount }} staged {{ unsavedCount === 1 ? 'decision' : 'decisions' }} will be removed. Saved decisions
          stay as they are.
        </v-card-text>
        <v-card-actions>
          <v-btn data-testid="review-discard-cancel" variant="text" @click="discardDialog = false">Cancel</v-btn>
          <v-spacer />
          <v-btn data-testid="review-discard-confirm" color="error" variant="tonal" @click="confirmDiscard">
            Discard
          </v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>

    <v-dialog :model-value="conflict !== null" max-width="640" persistent>
      <v-card data-testid="review-conflict-dialog">
        <v-card-title>Saved decisions changed since these rows were loaded</v-card-title>
        <v-card-text>
          <p class="mb-2">
            These rows have a saved decision that changed after it was loaded here. Saving now replaces the newer
            decision for each listed row.
          </p>
          <ul class="mb-2">
            <li v-for="change in conflictChanges" :key="change.key" class="text-caption">
              {{ change.key }}: loaded {{ describeState(change.loaded) }}, now {{ describeState(change.current) }}
            </li>
          </ul>
          <p class="text-caption mb-2">
            This comparison runs before the save and is advisory. A change made between the comparison and the save is
            still replaced, because the save has no expected-state field.
          </p>
          <p class="text-caption">Your staged decisions stay exactly as they are unless you confirm.</p>
        </v-card-text>
        <v-card-actions>
          <v-btn data-testid="review-conflict-cancel" variant="text" @click="drafts.cancelConflict()">
            Keep staged decisions
          </v-btn>
          <v-spacer />
          <v-btn
            data-testid="review-conflict-confirm"
            variant="elevated"
            color="primary"
            :loading="saving"
            @click="drafts.confirmConflict()"
          >
            Replace and save once
          </v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>
    <v-snackbar v-model="summaryOpen" color="success" timeout="8000" data-testid="review-save-summary">
      {{ saveSummary }}
      <template #actions>
        <v-btn variant="text" data-testid="review-save-summary-close" @click="summaryOpen = false">Close</v-btn>
      </template>
    </v-snackbar>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, ref, shallowRef, watch } from 'vue'
import { useFillViewportHeight } from '@/composables/useFillViewportHeight'
import { useReviewDrafts } from '@/composables/useReviewDrafts'
import { currentIdOf } from '@/utils/reconciliationCurrentId'
import { hasRemovableData } from '@/utils/reconciliationDecision'
import { buildGroupIndex } from '@/utils/reconciliationGroups'
import { rowKey } from '@/utils/reconciliationReview'
import type {
  CurationOptionsResponse,
  DecisionState,
  EntityResolutionSet,
  MappingEntityResponse,
  ReconciliationCompatibility,
  ReconciliationPreviewRow,
  ReconciliationSelectionDescriptor,
} from '@/types/reconciliation'
import GroupUnderDialog from './GroupUnderDialog.vue'
import PaneDivider from './PaneDivider.vue'
import ReconciliationDecisionPane from './ReconciliationDecisionPane.vue'
import ReconciliationGrid from './ReconciliationGrid.vue'

interface Props {
  projectName: string
  entityName: string
  targetField: string
  previewRows: ReconciliationPreviewRow[]
  mappingData: MappingEntityResponse | null
  entitySpec: EntityResolutionSet
  selectionDescriptor: ReconciliationSelectionDescriptor | null
  matchEligibility: ReconciliationCompatibility
  loading?: boolean
  /** Element of the parent's toolbar that shows the save controls. */
  toolbarTarget?: HTMLElement | null
  /** Element of the parent's toolbar that shows the control hiding the decision pane. */
  paneToggleTarget?: HTMLElement | null
  curationOptions?: CurationOptionsResponse | null
  curationOptionsError?: string | null
  checkName?: (
    name: string
  ) => Promise<{ coverage: 'complete' | 'limited' | 'unavailable'; duplicate: boolean; message: string }>
}

const props = withDefaults(defineProps<Props>(), {
  loading: false,
  toolbarTarget: null,
  paneToggleTarget: null,
  curationOptions: null,
  curationOptionsError: null,
  checkName: undefined,
})

const emit = defineEmits<{
  'manual-link': [row: ReconciliationPreviewRow]
  'remove-saved-entry': [row: ReconciliationPreviewRow]
  'find-candidates': []
}>()

const PANE_WIDTH = { default: 480, min: 360, max: 900 } as const
const PANE_WIDTH_STORAGE_KEY = 'shapeshifter.reconciliation.paneWidth'

function readPaneWidth(): number {
  try {
    const stored = Number(localStorage.getItem(PANE_WIDTH_STORAGE_KEY) ?? Number.NaN)
    if (Number.isFinite(stored) && stored >= PANE_WIDTH.min && stored <= PANE_WIDTH.max) return stored
  } catch {
    // Storage can be blocked by the browser; the width then lasts for this visit only.
  }
  return PANE_WIDTH.default
}

const paneWidth = ref(readPaneWidth())
watch(paneWidth, (width) => {
  try {
    localStorage.setItem(PANE_WIDTH_STORAGE_KEY, String(width))
  } catch {
    // See readPaneWidth: losing the width is harmless.
  }
})

const layout = ref<HTMLElement | null>(null)
const layoutHeight = useFillViewportHeight(layout, 0)
const grid = ref<InstanceType<typeof ReconciliationGrid> | null>(null)
const pane = ref<InstanceType<typeof ReconciliationDecisionPane> | null>(null)
const collapsed = ref(false)
const discardDialog = ref(false)

const drafts = useReviewDrafts({
  projectName: props.projectName,
  entityName: props.entityName,
  targetField: props.targetField,
  previewRows: () => props.previewRows,
  onSaved: () => void leaveHiddenRow(),
})
const { decisions, unsavedCount, saving, saveError, saveIssues, saveSummary, restoreNotice, storageError } = drafts
// The save summary is a timed message at the bottom of the view; it can also be closed by hand.
const summaryOpen = ref(false)
watch(saveSummary, (text) => {
  summaryOpen.value = Boolean(text)
})
const { conflict, conflictChanges } = drafts

// ---------- The active row ----------

/** The row being reviewed: its business key when it has one, and its position in the preview rows. */
const active = shallowRef<{ key: string | null; index: number } | null>(null)

const activeIndex = computed<number | null>(() => {
  const current = active.value
  if (!current) return null
  const row = props.previewRows[current.index]
  if (row && rowKey(row) === current.key) return current.index
  // Reloaded preview rows can move a row; a row without a key cannot be found again.
  if (!current.key) return null
  const found = props.previewRows.findIndex((candidate) => rowKey(candidate) === current.key)
  return found < 0 ? null : found
})

const activeRow = computed(() => (activeIndex.value === null ? null : (props.previewRows[activeIndex.value] ?? null)))
const activeCurrentId = computed(() => (activeRow.value ? currentIdOf(activeRow.value, props.mappingData) : null))

function activate(index: number) {
  const row = props.previewRows[index]
  if (!row) return
  active.value = { key: rowKey(row), index }
  drafts.setFocusedKey(rowKey(row))
}

if (drafts.focusedKey.value) {
  const index = props.previewRows.findIndex((row) => rowKey(row) === drafts.focusedKey.value)
  if (index >= 0) active.value = { key: drafts.focusedKey.value, index }
}

// ---------- Movement in the order the grid shows ----------

/** Preview positions in the order the grid last reported. */
const order = shallowRef<number[]>([])

const groups = computed(() => buildGroupIndex(props.previewRows, decisions.value))

/** True for a row that movement stops at: it has a key and is not grouped under another row. */
function hasKey(index: number): boolean {
  const row = props.previewRows[index]
  const key = row ? rowKey(row) : null
  return Boolean(key && !groups.value.parentOf(key))
}

const activePosition = computed(() => (activeIndex.value === null ? -1 : order.value.indexOf(activeIndex.value)))

/** The next displayed row with a key; the first one when the active row is not displayed. */
const nextIndex = computed(() => order.value.slice(activePosition.value + 1).find(hasKey) ?? null)

const previousIndex = computed(() =>
  activePosition.value < 0 ? null : (order.value.slice(0, activePosition.value).reverse().find(hasKey) ?? null)
)

function move(index: number | null) {
  if (index === null) return
  activate(index)
  void nextTick(() => grid.value?.focusRow(index))
}

function decide(apply: () => void) {
  // Staging can re-sort the grid, so the next row is chosen first.
  const next = nextIndex.value
  apply()
  move(next)
}

/** After a save, the row that was being reviewed can be hidden; review the first displayed row instead. */
async function leaveHiddenRow() {
  await nextTick()
  // ag-Grid applies new row data on a timer.
  await new Promise((resolve) => setTimeout(resolve, 0))
  const shown = grid.value?.displayedIndexes()
  if (!shown || activeIndex.value === null || shown.includes(activeIndex.value)) return
  order.value = shown
  const first = shown.find(hasKey) ?? shown[0]
  if (first === undefined) {
    active.value = null
    drafts.setFocusedKey(null)
  } else activate(first)
}

// ---------- Grouping ----------

/** The keys of the selected rows while the Group under dialog is open. */
const groupKeys = shallowRef<string[] | null>(null)

function groupSelected(parentKey: string) {
  const keys = groupKeys.value
  groupKeys.value = null
  if (!keys) return
  // The parent may be one of the selected rows; it keeps its own decision.
  drafts.stageGrouped(
    keys.filter((key) => key !== parentKey),
    parentKey
  )
  grid.value?.clearSelection()
}

// ---------- Keyboard ----------

function isTextEntry(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false
  // The status filter keeps the focus after a choice, and nothing is typed in it.
  if (target.closest('.status-filter-select')) return false
  return target.isContentEditable || Boolean(target.closest('input, textarea, [contenteditable="true"]'))
}

function handleKeydown(event: KeyboardEvent) {
  if (event.isComposing || !event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return
  if (isTextEntry(event.target)) return

  const actions: Record<string, () => void> = {
    ArrowRight: () => move(nextIndex.value),
    ArrowLeft: () => move(previousIndex.value),
    ArrowDown: () => move(nextIndex.value),
    // The pane's decisions are not taken while it cannot be seen.
    ...(collapsed.value ? {} : { Enter: () => pane.value?.accept(), Backspace: () => pane.value?.openNew() }),
  }
  const action = actions[event.key]
  if (!action) return
  event.preventDefault()
  event.stopPropagation()
  action()
}

function confirmDiscard() {
  discardDialog.value = false
  drafts.discardAll()
}

function describeState(state: DecisionState | null): string {
  return state ? `${state.status ?? 'none'} / target ${state.target_id ?? 'none'}` : 'no decision'
}

defineExpose({
  unsavedCount,
  saving,
  save: drafts.save,
  discardAll: drafts.discardAll,
  decisionCleared: drafts.decisionCleared,
})
</script>

<style scoped>
.review-save-row {
  gap: 8px;
}

.review-layout {
  display: grid;
  /* The second limit keeps room for the grid in a narrow window. */
  grid-template-columns: minmax(0, 1fr) 16px min(var(--pane-width), calc(100% - 336px));
  align-items: stretch;
}

.review-layout--collapsed {
  grid-template-columns: minmax(0, 1fr);
}

.review-grid {
  min-width: 0;
}

.review-divider {
  align-self: stretch;
}

.review-pane {
  /* The pane scrolls inside the window instead of lengthening the page. */
  height: var(--review-height, 600px);
  min-height: 480px;
}

@media (max-width: 960px) {
  .review-layout {
    grid-template-columns: minmax(0, 1fr);
    row-gap: 16px;
  }

  .review-divider {
    display: none !important;
  }

  .review-pane {
    height: auto;
    min-height: 0;
  }
}
</style>
