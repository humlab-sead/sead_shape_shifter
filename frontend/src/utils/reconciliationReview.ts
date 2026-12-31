/**
 * Rules about the rows a reviewer sees in the reconciliation views.
 */

import type { ReconciliationPreviewRow } from '@/types/reconciliation'

/** Row errors reported by the preview, or an empty list. */
export function rowErrors(row: ReconciliationPreviewRow): string[] {
  return Array.isArray(row.errors) ? row.errors.filter((message): message is string => typeof message === 'string') : []
}

/** The row's business key, or null when the row has none. */
export function rowKey(row: ReconciliationPreviewRow): string | null {
  return typeof row.local_key_value === 'string' && row.local_key_value ? row.local_key_value : null
}

/** Returns the source value even when its column name is used for preview metadata. */
export function sourceValue(row: ReconciliationPreviewRow, column: string): unknown {
  if (
    column === 'reconciliation_metadata' &&
    row.reconciliation_metadata &&
    typeof row.reconciliation_metadata === 'object' &&
    !Array.isArray(row.reconciliation_metadata)
  ) {
    return row.reconciliation_metadata.source_value
  }
  return row[column]
}

/** True when the row has no business key or the preview reports errors for it. */
export function isUnreviewable(row: ReconciliationPreviewRow): boolean {
  return rowKey(row) === null || rowErrors(row).length > 0
}

/**
 * True when the "To review" filter leaves the row out: the row can be reviewed, its saved status is accepted or
 * rejected, and nothing is staged for it.
 */
export function isHiddenWhenReviewed(row: ReconciliationPreviewRow, staged: boolean): boolean {
  if (staged || isUnreviewable(row)) return false
  return row.status === 'accepted' || row.status === 'rejected'
}

/** The target ID at the end of a candidate URI, or null when the URI does not end in a number. */
export function targetIdFromCandidateId(id: string): number | null {
  const match = id.match(/\/(\d+)\/?$/)
  if (!match?.[1]) return null
  const targetId = Number(match[1])
  return Number.isSafeInteger(targetId) ? targetId : null
}

/** The highest numeric score among the row's cached candidates, or null when none has a score. */
export function topCandidateScore(row: ReconciliationPreviewRow): number | null {
  const scores = (row.candidates ?? [])
    .map((candidate) => candidate.score)
    .filter((score): score is number => typeof score === 'number' && Number.isFinite(score))
  return scores.length ? scores.reduce((top, score) => Math.max(top, score)) : null
}
