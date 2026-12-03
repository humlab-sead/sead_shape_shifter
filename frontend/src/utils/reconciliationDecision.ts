/**
 * Rules about saved reconciliation decisions.
 */

import type { DecisionState, ReconciliationPreviewRow } from '@/types'

/**
 * Whether a row state with this status and notes has an entry in the reconciliation catalog.
 *
 * The catalog does not keep `proposed` entries without notes. A `proposed` row without
 * notes is a row with cached candidates that nobody has decided on.
 */
export function hasCatalogEntry(
  status: DecisionState['status'] | ReconciliationPreviewRow['status'],
  notes: string | null | undefined
): boolean {
  if (status === null || status === undefined) return false
  return status !== 'proposed' || Boolean(notes?.trim())
}
