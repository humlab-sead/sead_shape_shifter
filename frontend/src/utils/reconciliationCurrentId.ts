import type { MappingEntityResponse, MappingLink, ReconciliationPreviewRow } from '@/types'

/** How a row got its current ID, as shown to the reviewer. */
export interface CurrentIdSource {
  label: string
  description: string
  icon: string
  verificationIcon?: string
  verificationColor?: 'success' | 'warning'
}

function currentIdSource(link: MappingLink | undefined, mappingAvailable: boolean): CurrentIdSource {
  if (!mappingAvailable) {
    return {
      label: 'Unavailable',
      description: 'The mapping sidecar could not be loaded, so the current ID cannot be confirmed.',
      icon: 'mdi-database-off-outline',
    }
  }
  if (!link?.committed_at) {
    return {
      label: 'Normalized',
      description: 'No committed mapping link overrides the normalized row ID.',
      icon: 'mdi-table-row',
    }
  }
  if (link.source === 'manual') {
    return {
      label: 'Manual',
      description: 'This trusted manual link was not checked.',
      icon: 'mdi-pencil-outline',
    }
  }
  if (link.source === 'reconciliation') {
    return link.verified_at
      ? {
          label: 'Reconciled · verified',
          description: `Verified at ${link.verified_at}.`,
          icon: 'mdi-link-variant',
          verificationIcon: 'mdi-check-circle-outline',
          verificationColor: 'success',
        }
      : {
          label: 'Reconciled · unverified',
          description: 'This reconciled link has not been verified.',
          icon: 'mdi-link-variant',
          verificationIcon: 'mdi-help-circle-outline',
          verificationColor: 'warning',
        }
  }
  return {
    label: 'Imported',
    description: 'This imported mapping was not checked.',
    icon: 'mdi-database-import-outline',
  }
}

/**
 * Returns the ID a row has now and where it comes from: a committed mapping link, else the row's
 * own public ID. Without mapping data the ID cannot be confirmed, so none is returned.
 */
export function currentIdOf(
  row: ReconciliationPreviewRow,
  mappingData: MappingEntityResponse | null
): { id: unknown; source: CurrentIdSource } {
  const sidecarLink = row.local_key_value ? mappingData?.links[row.local_key_value] : undefined
  const committedLink = sidecarLink?.committed_at ? sidecarLink : undefined
  const id = mappingData ? (committedLink?.target_id ?? row[mappingData.public_id]) : null
  return { id, source: currentIdSource(committedLink, Boolean(mappingData)) }
}
