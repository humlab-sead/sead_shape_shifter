/**
 * Owns the staged decisions of one reconciliation specification: staging, browser draft storage, restore
 * and the batch save.
 */

import { computed, ref, shallowRef, watch } from 'vue'
import { useReconciliationStore } from '@/stores/reconciliation'
import {
  buildDecisionDrafts,
  curationValuesToDiscard,
  displayedValuesFor,
  emptyRowDraft,
  expectedCuratedValuesFor,
  reconciliationErrorMessage,
  saveSummaryText,
} from '@/utils/reconciliationDrafts'
import { rowKey } from '@/utils/reconciliationReview'
import type {
  CuratedValues,
  DecisionBatchIssue,
  DecisionBatchResult,
  DecisionState,
  ReconciliationPreviewRow,
  SelectionRecord,
  StagedDecision,
  WorkspaceDraft,
  WorkspaceRowDraft,
} from '@/types/reconciliation'

/** The Search and Browse settings stored with the drafts. */
export type SelectionDraftState = Pick<
  WorkspaceDraft,
  'mode' | 'searchQuery' | 'browseText' | 'browseFieldFilters' | 'sortField' | 'sortDirection'
>

export interface ReviewDraftOptions {
  projectName: string
  entityName: string
  targetField: string
  /** The preview rows as loaded, without columns added for display. */
  previewRows: () => ReconciliationPreviewRow[]
  /** Called after a batch save succeeded. */
  onSaved?: (result: DecisionBatchResult) => void
}

function defaultSelectionState(): SelectionDraftState {
  return {
    mode: 'search',
    searchQuery: '',
    browseText: '',
    browseFieldFilters: {},
    sortField: 'name',
    sortDirection: 'asc',
  }
}

export function useReviewDrafts(options: ReviewDraftOptions) {
  const store = useReconciliationStore()
  const { projectName, entityName, targetField } = options

  const rowDrafts = shallowRef<Record<string, WorkspaceRowDraft>>({})
  /** Staged decisions by key. The object is replaced only when a decision changes. */
  const decisions = shallowRef<Record<string, StagedDecision>>({})
  const focusedKey = ref<string | null>(null)
  const selectionState = shallowRef<SelectionDraftState>(defaultSelectionState())

  const saving = ref(false)
  const saveError = ref<string | null>(null)
  const saveIssues = ref<DecisionBatchIssue[]>([])
  const saveSummary = ref<string | null>(null)
  const restoreNotice = ref<string | null>(null)
  const storageError = ref<string | null>(null)
  /** Changed saved decisions found before a save, with the row drafts that were compared. */
  const conflict = shallowRef<{
    keys: string[]
    current: Record<string, DecisionState>
    checked: Record<string, WorkspaceRowDraft>
  } | null>(null)

  /** The saved decisions as last seen, compared with the catalog before a save. */
  let baseline = savedStates(options.previewRows())

  const unsavedCount = computed(() => Object.keys(decisions.value).length)

  const conflictChanges = computed(() => {
    const current = conflict.value
    if (!current) return []
    return current.keys.map((key) => ({ key, loaded: baseline[key] ?? null, current: current.current[key] ?? null }))
  })

  function savedStates(rows: ReconciliationPreviewRow[]): Record<string, DecisionState> {
    const states = store.decisionStatesFromPreview(rows)
    // A row patched after a save holds '' where the catalog holds no notes.
    for (const state of Object.values(states)) state.notes = state.notes || null
    return states
  }

  function findRow(key: string): ReconciliationPreviewRow | undefined {
    return options.previewRows().find((row) => rowKey(row) === key)
  }

  function setRows(next: Record<string, WorkspaceRowDraft>) {
    rowDrafts.value = next
    const staged: Record<string, StagedDecision> = {}
    for (const [key, draft] of Object.entries(next)) {
      if (draft.decision) staged[key] = draft.decision
    }
    const previous = decisions.value
    const keys = Object.keys(staged)
    const unchanged = keys.length === Object.keys(previous).length && keys.every((key) => previous[key] === staged[key])
    if (!unchanged) decisions.value = staged
  }

  function persist() {
    const stored = store.saveWorkspaceDraft(projectName, entityName, targetField, {
      focusedKey: focusedKey.value,
      ...selectionState.value,
      rows: JSON.parse(JSON.stringify(rowDrafts.value)) as Record<string, WorkspaceRowDraft>,
    })
    storageError.value = stored
      ? null
      : 'This browser could not store the draft, so the staged decisions are not durable. Save them before reloading or leaving this page.'
  }

  function update(key: string, change: Partial<WorkspaceRowDraft>) {
    setRows({ ...rowDrafts.value, [key]: { ...(rowDrafts.value[key] ?? emptyRowDraft()), ...change } })
    persist()
  }

  function setFocusedKey(key: string | null) {
    focusedKey.value = key
    persist()
  }

  function setSelectionState(state: SelectionDraftState) {
    selectionState.value = state
    persist()
  }

  function stage(
    key: string,
    build: (expected: { expected_curated_values?: CuratedValues }) => StagedDecision,
    notes?: string
  ) {
    const row = findRow(key)
    if (!row) return
    const expected = expectedCuratedValuesFor(rowDrafts.value[key], row)
    update(key, {
      decision: build(expected === undefined ? {} : { expected_curated_values: expected }),
      displayedValues: displayedValuesFor(row),
      ...(notes === undefined ? {} : { notes }),
    })
  }

  function stageAccepted(key: string, record: SelectionRecord) {
    const targetId = record.target_id
    if (targetId === null) return
    stage(key, (expected) => ({
      status: 'accepted',
      id: record.id,
      target_id: targetId,
      name: record.name,
      ...expected,
    }))
  }

  function stageNew(key: string, values: CuratedValues, notes: string | null) {
    stage(key, (expected) => ({ status: 'local-only', curated_values: values, ...expected }), notes ?? '')
  }

  function stageRejected(key: string) {
    stage(key, (expected) => ({ status: 'rejected', ...expected }))
  }

  /** Stage the rows to be grouped under one parent. The browser draft is written once for all of them. */
  function stageGrouped(keys: string[], parentKey: string) {
    const rows = new Map(options.previewRows().map((row) => [rowKey(row), row]))
    const next = { ...rowDrafts.value }
    for (const key of keys) {
      const row = rows.get(key)
      if (!row) continue
      const expected = expectedCuratedValuesFor(next[key], row)
      next[key] = {
        ...(next[key] ?? emptyRowDraft()),
        decision: {
          status: 'grouped',
          parent_key: parentKey,
          ...(expected === undefined ? {} : { expected_curated_values: expected }),
        },
        displayedValues: displayedValuesFor(row),
      }
    }
    setRows(next)
    persist()
  }

  /** Stage a saved child to leave its group. The child need not be in the source rows any more. */
  function stageUngrouped(key: string, parentKey: string) {
    const row = findRow(key)
    update(key, {
      decision: { status: 'ungrouped', parent_key: parentKey },
      displayedValues: row ? displayedValuesFor(row) : {},
    })
  }

  function setNotes(key: string, notes: string) {
    update(key, { notes })
  }

  function clearStaged(key: string) {
    if (rowDrafts.value[key]?.decision) update(key, { decision: null })
  }

  function discardAll() {
    const next: Record<string, WorkspaceRowDraft> = {}
    for (const [key, draft] of Object.entries(rowDrafts.value)) {
      next[key] = draft.decision ? { ...draft, decision: null } : draft
    }
    setRows(next)
    saveError.value = null
    saveIssues.value = []
    conflict.value = null
    restoreNotice.value = null
    persist()
  }

  function valuesToDiscard(key: string): CuratedValues {
    return curationValuesToDiscard(rowDrafts.value[key], findRow(key))
  }

  /** The saved decision of this key was removed outside the batch save. */
  function decisionCleared(key: string) {
    delete baseline[key]
    const decision = rowDrafts.value[key]?.decision
    if (!decision) return
    const kept = { ...decision }
    delete kept.expected_curated_values
    update(key, { decision: kept })
  }

  /**
   * Saves the decisions staged when called; rows staged afterwards stay staged. Resolves to true only
   * when the batch was saved.
   */
  async function save(): Promise<boolean> {
    // `rowDrafts` is replaced on every change, so this object stays as it is now.
    const checked = rowDrafts.value
    const keys = Object.keys(decisions.value)
    if (saving.value || keys.length === 0) return false
    saveError.value = null
    saveIssues.value = []
    saveSummary.value = null

    saving.value = true
    try {
      const current = await store.fetchSavedDecisionStates(projectName, entityName, targetField)
      const changed = store.changedDecisionKeys(baseline, current, keys)
      if (changed.length > 0) {
        conflict.value = { keys: changed, current, checked }
        return false
      }
    } catch (error) {
      saveError.value =
        `Saved decisions could not be compared before saving, so nothing was saved: ` +
        reconciliationErrorMessage(error, 'the catalog could not be read')
      return false
    } finally {
      saving.value = false
    }

    return submitBatch(checked)
  }

  async function submitBatch(checked: Record<string, WorkspaceRowDraft>): Promise<boolean> {
    if (saving.value) return false
    const requests = buildDecisionDrafts(checked)
    if (requests.length === 0) {
      conflict.value = null
      return false
    }

    saving.value = true
    try {
      const result = await store.saveDecisionBatch(projectName, entityName, targetField, requests)
      applySavedResult(result, checked)
      conflict.value = null
      return true
    } catch (error) {
      // Every draft stays staged so the reviewer can correct the reported rows.
      saveError.value = reconciliationErrorMessage(error, 'The decision batch was not saved.')
      saveIssues.value = store.getDecisionBatchIssues(error)
      conflict.value = null
      return false
    } finally {
      saving.value = false
    }
  }

  /** The decision with the New values it now expects to replace: those of the decision just saved. */
  function afterSave(decision: StagedDecision, saved: DecisionBatchResult['saved'][number]): StagedDecision {
    const kept = { ...decision }
    delete kept.expected_curated_values
    return saved.status === 'local-only' ? { ...kept, expected_curated_values: saved.curated_values ?? {} } : kept
  }

  function applySavedResult(result: DecisionBatchResult, submitted: Record<string, WorkspaceRowDraft>) {
    const next = { ...rowDrafts.value }
    for (const saved of result.saved) {
      const key = saved.local_key_value
      const draft = next[key]
      const sent = submitted[key]
      if (draft?.decision) {
        // A decision or notes changed while the batch was being saved stay staged.
        const unchanged =
          draft.decision === sent?.decision && (saved.status === 'grouped' || draft.notes === sent.notes)
        next[key] = unchanged
          ? { ...draft, decision: null, ...(saved.status === 'grouped' ? { notes: '' } : {}) }
          : { ...draft, decision: afterSave(draft.decision, saved) }
      }
      // A grouped or ungrouped row has no saved decision of its own.
      if (saved.status === 'grouped' || saved.status === 'ungrouped') {
        delete baseline[key]
        continue
      }
      baseline[key] = {
        status: saved.status,
        target_id: saved.target_id ?? null,
        candidate_id: saved.candidate_id ?? null,
        notes: saved.notes || null,
        curated_values: saved.curated_values ?? null,
      }
    }
    setRows(next)
    saveSummary.value = saveSummaryText(result)
    restoreNotice.value = null
    persist()
    options.onSaved?.(result)
  }

  function cancelConflict() {
    conflict.value = null
  }

  /** Saves the drafts that were compared when the conflict was found. */
  async function confirmConflict(): Promise<boolean> {
    return conflict.value ? submitBatch(conflict.value.checked) : false
  }

  function restore() {
    const { status, draft } = store.loadWorkspaceDraft(projectName, entityName, targetField)
    if (status === 'invalid') {
      restoreNotice.value =
        'The stored draft for this specification could not be read and was cleared. Nothing was reused from another specification.'
      return
    }
    if (!draft) return

    const { focusedKey: storedKey, rows, ...selection } = draft
    selectionState.value = selection
    const presentKeys = new Set(options.previewRows().map(rowKey))
    // A staged ungroup can belong to a child that is no longer in the source rows.
    const restored = Object.fromEntries(
      Object.entries(rows).filter(([key, row]) => presentKeys.has(key) || row.decision?.status === 'ungrouped')
    )
    setRows(restored)
    focusedKey.value = storedKey && presentKeys.has(storedKey) ? storedKey : null

    const count = unsavedCount.value
    if (count > 0) {
      restoreNotice.value = `Restored ${count} unsaved ${count === 1 ? 'decision' : 'decisions'}. No target selection or result list was restored.`
    }
  }

  restore()

  // Reloaded preview rows carry the saved decisions as they are now. A staged key keeps the state its
  // decision was made against, so a change to it is still reported before the save.
  watch(options.previewRows, (rows) => {
    const next = savedStates(rows)
    for (const key of Object.keys(decisions.value)) {
      const previous = baseline[key]
      if (previous) next[key] = previous
      else delete next[key]
    }
    baseline = next
  })

  return {
    rowDrafts,
    decisions,
    unsavedCount,
    focusedKey,
    selectionState,
    setFocusedKey,
    setSelectionState,
    stageAccepted,
    stageNew,
    stageRejected,
    stageGrouped,
    stageUngrouped,
    setNotes,
    clearStaged,
    discardAll,
    valuesToDiscard,
    decisionCleared,
    save,
    confirmConflict,
    cancelConflict,
    conflict,
    conflictChanges,
    saving,
    saveError,
    saveIssues,
    saveSummary,
    restoreNotice,
    storageError,
  }
}

export type ReviewDrafts = ReturnType<typeof useReviewDrafts>
