/**
 * Rules about saved reconciliation decisions.
 */

import type { DecisionState, MappingEntityResponse, ReconciliationPreviewRow } from '@/types'
import { rowKey } from '@/utils/reconciliationReview'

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

/** True when the row has a saved decision, saved notes or a mapping sidecar entry that can be removed. */
export function hasRemovableData(row: ReconciliationPreviewRow, mappingData: MappingEntityResponse | null): boolean {
  const key = rowKey(row)
  if (!key) return false
  return (
    hasCatalogEntry(row.status, row.notes) ||
    Boolean(mappingData?.links[key] || mappingData?.local_only_approvals?.[key] || mappingData?.aliases?.[key])
  )
}
