/**
 * Builds and reads the decisions staged in the browser before a batch save.
 */

import { sourceColumns } from '@/utils/reconciliationInfo'
import { rowKey, sourceValue } from '@/utils/reconciliationReview'
import type {
  CuratedValues,
  CurationColumnOption,
  DecisionBatchResult,
  DecisionDraftRequest,
  ReconciliationPreviewRow,
  WorkspaceRowDraft,
} from '@/types/reconciliation'

/** Preview columns that carry reconciliation state rather than source data. */
const STATUS_FIELDS = new Set([
  'local_key_value',
  'status',
  'target_id',
  'candidate_id',
  'confidence',
  'notes',
  'candidates',
  'errors',
  'curated_values',
  'curation_source_values',
  'parent_key',
  'group_child_keys',
])

/** A row draft with nothing typed or staged. */
export function emptyRowDraft(): WorkspaceRowDraft {
  return { query: '', notes: '', decision: null, displayedValues: {} }
}

/**
 * The source values of a preview row, which the batch save compares with the current source row.
 * Pass the row as the preview returned it, without columns added for display.
 */
export function displayedValuesFor(row: ReconciliationPreviewRow): Record<string, unknown> {
  const values: Record<string, unknown> = {}
  for (const [column, value] of sourceColumns(row)) {
    if (STATUS_FIELDS.has(column)) continue
    if (value === null || ['string', 'number', 'boolean'].includes(typeof value)) {
      values[column] = value
    }
  }
  return values
}

/**
 * The saved New values a new staged decision expects to replace: those the current staged decision carries,
 * else the saved New values of the row. Undefined when no saved New decision is being replaced.
 */
export function expectedCuratedValuesFor(
  draft: WorkspaceRowDraft | undefined,
  row: ReconciliationPreviewRow
): CuratedValues | undefined {
  if (draft?.decision) return draft.decision.expected_curated_values
  return row.status === 'local-only' ? (row.curated_values ?? {}) : undefined
}

/** The curated New values that replacing this row's New decision would remove. */
export function curationValuesToDiscard(
  draft: WorkspaceRowDraft | undefined,
  row: ReconciliationPreviewRow | undefined
): CuratedValues {
  if (draft?.decision?.status === 'local-only' && Object.keys(draft.decision.curated_values ?? {}).length > 0) {
    return draft.decision.curated_values ?? {}
  }
  return row?.status === 'local-only' ? (row.curated_values ?? {}) : {}
}

/** The staged New values, else the saved New values of the row. */
export function shownCurationValues(
  draft: WorkspaceRowDraft | undefined,
  row: ReconciliationPreviewRow | undefined
): CuratedValues {
  if (draft?.decision?.status === 'local-only') return draft.decision.curated_values ?? {}
  return row?.status === 'local-only' ? (row.curated_values ?? {}) : {}
}

/** The values the New form starts with. */
export function initialCurationValues(
  draft: WorkspaceRowDraft | undefined,
  row: ReconciliationPreviewRow | undefined
): CuratedValues | null {
  if (draft?.decision?.status === 'local-only' && draft.decision.curated_values) return draft.decision.curated_values
  return row?.status === 'local-only' ? (row.curated_values ?? null) : null
}

/** The notes the New form starts with. */
export function initialCurationNotes(
  draft: WorkspaceRowDraft | undefined,
  row: ReconciliationPreviewRow | undefined
): string | null {
  if (draft?.decision?.status === 'local-only') return draft.notes
  return row?.status === 'local-only' ? (row.notes ?? null) : null
}

/** Names used by the other staged and saved New rows, for the duplicate-name warning in the New form. */
export function otherNewNames(
  columns: CurationColumnOption[],
  rows: ReconciliationPreviewRow[],
  drafts: Record<string, WorkspaceRowDraft>,
  activeKey: string | null
): string[] {
  const nameColumn = columns.find((column) => column.is_name)
  if (!nameColumn) return []
  const names: string[] = []
  const presentKeys = new Set<string>()
  for (const row of rows) {
    const key = rowKey(row)
    if (!key) continue
    presentKeys.add(key)
    if (key === activeKey) continue
    const draft = drafts[key]
    const isNew = draft?.decision ? draft.decision.status === 'local-only' : row.status === 'local-only'
    if (!isNew) continue
    const staged = draft?.decision?.status === 'local-only' ? draft : null
    const values = draft?.decision?.status === 'local-only' ? draft.decision.curated_values : row.curated_values
    const value =
      values && Object.prototype.hasOwnProperty.call(values, nameColumn.name)
        ? values[nameColumn.name]
        : staged
          ? staged.displayedValues[nameColumn.name]
          : (row.curation_source_values?.[nameColumn.name] ?? sourceValue(row, nameColumn.name))
    if (typeof value === 'string' && value !== '') names.push(value)
  }
  for (const [key, draft] of Object.entries(drafts)) {
    if (key === activeKey || draft.decision?.status !== 'local-only' || presentKeys.has(key)) continue
    const value = draft.decision.curated_values?.[nameColumn.name] ?? draft.displayedValues[nameColumn.name]
    if (typeof value === 'string' && value !== '') names.push(value)
  }
  return names
}

/** The batch save request for every row with a staged decision. */
export function buildDecisionDrafts(rows: Record<string, WorkspaceRowDraft>): DecisionDraftRequest[] {
  const requests: DecisionDraftRequest[] = []
  for (const [key, draft] of Object.entries(rows)) {
    const decision = draft.decision
    if (!decision) continue
    const notes = draft.notes.trim() || null
    const expected =
      decision.expected_curated_values === undefined
        ? {}
        : { expected_curated_values: decision.expected_curated_values }
    // A draft stored in the browser may still list reconciliation fields, which the server rejects.
    const displayed = Object.fromEntries(
      Object.entries(draft.displayedValues).filter(([column]) => !STATUS_FIELDS.has(column))
    )
    const base = { local_key_value: key, displayed_values: displayed }
    if (decision.status === 'grouped' || decision.status === 'ungrouped') {
      // A grouped row has no decision entry, so notes are not sent.
      requests.push({ ...base, status: decision.status, parent_key: decision.parent_key, ...expected })
    } else if (decision.status === 'accepted') {
      requests.push({
        ...base,
        status: 'accepted',
        target_id: decision.target_id,
        candidate_id: decision.id,
        notes,
        ...expected,
      })
    } else if (decision.status === 'rejected') {
      requests.push({ ...base, status: 'rejected', target_id: null, candidate_id: null, notes, ...expected })
    } else {
      requests.push({
        ...base,
        status: 'local-only',
        target_id: null,
        candidate_id: null,
        notes,
        curated_values: decision.curated_values ?? {},
        ...expected,
      })
    }
  }
  return requests
}

/** The message shown after a batch save. */
export function saveSummaryText(result: DecisionBatchResult): string {
  const { saved, accepted, local_only: added, rejected = 0, specification } = result.counts
  const { grouped = 0, ungrouped = 0 } = result.counts
  const groupText = grouped || ungrouped ? ` Rows grouped: ${grouped}; rows ungrouped: ${ungrouped}.` : ''
  const dropped = result.saved.filter((decision) => decision.dropped_notes).map((decision) => decision.local_key_value)
  const droppedText = dropped.length ? ` Notes were removed from: ${dropped.join(', ')}.` : ''
  return (
    `Saved ${saved} ${saved === 1 ? 'decision' : 'decisions'}: ` +
    `${accepted} accepted, ${added} New and ${rejected} rejected.${groupText}${droppedText} ` +
    `${specification.total} decisions are stored for this specification.`
  )
}

/** The text shown for a New value. */
export function formatCurationValue(value: unknown): string {
  return value === null ? 'NULL' : String(value)
}

function errorDetail(error: unknown): unknown {
  if (typeof error !== 'object' || error === null || !('response' in error)) return undefined
  return (error as { response?: { data?: { detail?: unknown } } }).response?.data?.detail
}

/** The `error_code` of a failed reconciliation request, or null. */
export function reconciliationErrorCode(error: unknown): string | null {
  const detail = errorDetail(error)
  if (typeof detail !== 'object' || detail === null || !('error_code' in detail)) return null
  const code = (detail as { error_code?: unknown }).error_code
  return typeof code === 'string' ? code : null
}

/** The server's message for a failed reconciliation request, else the error's own message, else `fallback`. */
export function reconciliationErrorMessage(error: unknown, fallback: string): string {
  const detail = errorDetail(error)
  if (typeof detail === 'string') return detail
  if (typeof detail === 'object' && detail !== null && 'message' in detail) {
    const message = (detail as { message?: unknown }).message
    if (typeof message === 'string') return message
  }
  if (error instanceof Error && error.message) return error.message
  return fallback
}
