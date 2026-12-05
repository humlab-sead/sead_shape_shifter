export interface ReconciliationHelpItem {
  label: string
  description: string
  icon?: string
}

export const RECONCILIATION_STATUS_PRESENTATION = {
  proposed: { icon: 'mdi-lightbulb-outline', color: 'blue', backgroundClass: 'bg-blue-lighten-5' },
  accepted: { icon: 'mdi-check-circle-outline', color: 'green', backgroundClass: 'bg-green-lighten-5' },
  rejected: { icon: 'mdi-close-circle-outline', color: 'grey', backgroundClass: 'bg-grey-lighten-5' },
  local: { icon: 'mdi-home-outline', color: 'purple', backgroundClass: 'bg-purple-lighten-5' },
  unresolved: { icon: 'mdi-help-circle-outline', color: 'amber', backgroundClass: 'bg-amber-lighten-5' },
  errors: { icon: 'mdi-alert-circle-outline', color: 'red', backgroundClass: 'bg-red-lighten-5' },
} as const

const RECONCILIATION_STATUS_KEYS: Partial<Record<string, keyof typeof RECONCILIATION_STATUS_PRESENTATION>> = {
  Proposed: 'proposed',
  Accepted: 'accepted',
  'Accepted · re-accept candidate': 'accepted',
  Rejected: 'rejected',
  New: 'local',
  Unresolved: 'unresolved',
  Unreviewable: 'unresolved',
  'Needs attention': 'errors',
}

export function getReconciliationStatusPresentation(label: string) {
  const key = RECONCILIATION_STATUS_KEYS[label]
  return key ? RECONCILIATION_STATUS_PRESENTATION[key] : undefined
}

interface ReconciliationHelpContent {
  title: string
  description: string
  quickTips: string[]
  workflow: ReconciliationHelpItem[]
  columns: ReconciliationHelpItem[]
  controls: ReconciliationHelpItem[]
  rowActions: ReconciliationHelpItem[]
}

export const reconciliationHelp: ReconciliationHelpContent = {
  title: 'Reconcile & Review',
  description:
    'Review normalized rows in one view: choose a row in the grid, decide it in the decision pane, save the staged decisions together, and export selected results.',
  quickTips: [
    'Find Candidates proposes matches; it does not accept a candidate for you.',
    'The search label finds candidates. The encoded business key identifies the row and stores your review choice.',
    'Hide reviewed is on when the view opens. It hides rows saved as accepted or rejected that have nothing staged.',
    'Accept, New and Reject stage a decision. Nothing is written to the catalog until you select Save.',
    'Accepting a candidate does not change the current ID until you use Export to Mapping. Manual links are saved directly and are not checked against SEAD.',
    'Shortcuts: Alt+Right and Alt+Left move between rows, Alt+Down skips, Alt+Enter accepts the selected record, and Alt+Backspace opens New. Typing never triggers a decision.',
    'New curated values affect only an approved change-request insert, not normalized rows or identity keys.',
    'Use source is not an override; Set NULL is explicit. Without curation options, New still saves without overrides.',
    'Name checks are advisory: Browse can check a complete list, while ranked Search checks only bounded results. A Search miss is not proof of uniqueness.',
    'After changing exported New values, export again before submission. The ingester rejects approvals that no longer match the saved decision.',
  ],
  workflow: [
    {
      label: '1. Find Candidates',
      description:
        'Search normalized rows for possible target records. This step is optional: you can also search or browse for a record in the decision pane.',
    },
    {
      label: '2. Review and stage',
      description:
        'Select a row. Accept a record from the Candidates, Search or Browse tab, mark the row New and review its insert values, reject it, or add a manual link.',
    },
    {
      label: '3. Save',
      description:
        'Save writes every staged decision in one batch. Discard removes the staged decisions without changing the catalog.',
    },
    {
      label: '4. Export to Mapping',
      description:
        'Export accepted candidates and New decisions. Accepted candidates are checked against SEAD, and curated New values are saved with the committed approval.',
    },
  ],
  columns: [
    {
      label: 'Search label',
      description: 'The configured field value sent to candidate search. It is not the row identity.',
    },
    {
      label: 'Business key',
      description: 'The encoded key built from the entity keys. It identifies the row and stores its decision.',
    },
    {
      label: 'Other mapped columns',
      description: 'Additional normalized values used by the reconciliation specification; these vary by entity.',
    },
    {
      label: 'Selected target ID',
      description:
        'The target ID of the staged accepted record, otherwise of the saved decision. It does not become the current ID until exported.',
    },
    {
      label: 'Score',
      description:
        'The highest score among the cached candidates of the row, as a percentage. Blank when no cached candidate has a score. It does not approve a match.',
    },
    {
      label: 'Review status',
      description:
        'Proposed, Accepted, Rejected, or New, or the staged decision with an unsaved marker. New means the row has no mapping to an existing target. Unresolved, Needs attention, and Unreviewable indicate missing candidates or review choices, row errors, or a missing business key.',
    },
    {
      label: 'Current ID',
      description:
        'The ID currently used by normalization. Its badge shows whether it comes from the normalized row or a committed mapping, and whether a reconciliation mapping was verified.',
    },
    {
      label: 'Row errors',
      description:
        'Problems reported for this row. A decision can still be staged, but the save refuses a batch that includes a row with a source error.',
    },
    {
      label: 'Actions',
      description: 'The Clear button, shown for rows that have a saved decision, saved notes or a sidecar mapping.',
    },
  ],
  controls: [
    {
      label: 'Find Candidates',
      description:
        'Search all normalized rows and create or refresh proposed candidates. Existing review choices are preserved. With staged decisions you are first asked to save or discard them.',
    },
    {
      label: 'Hide reviewed',
      description: 'Hide rows saved as accepted or rejected that have nothing staged. Turn it off to see every row.',
    },
    {
      label: 'Status filters and row search',
      description: 'Filter by review status or errors, or search the grid to find specific rows.',
    },
    {
      label: 'Candidates, Search and Browse',
      description:
        'The decision pane tabs. Candidates lists the cached matches. Search finds records by text or id: 42. Browse lists the complete target list. When record search is unavailable, Search shows suggestions with the reason and Browse is disabled.',
    },
    {
      label: 'Accept, Reject, Skip and Clear staged',
      description:
        'Accept stages the selected record and Reject stages a rejection; both move to the next row. Skip moves on without staging. Clear staged removes the unsaved decision of the row.',
    },
    {
      label: 'New insert values',
      description:
        'New… (or Edit New values) opens the form that overrides eligible target columns. The form excludes IDs, foreign keys, generated columns, and system_id. Unique-set checks during export and change-request generation block duplicates.',
    },
    {
      label: 'Save and Discard',
      description:
        'Save writes all staged decisions in one batch; a refused batch keeps them all staged. Discard removes them. Staged decisions are kept in this browser, so a reload restores them.',
    },
    {
      label: 'Manual link and Add Manual Link',
      description:
        'Enter an encoded business key and positive target ID. This saves a trusted manual link directly, without checking the ID against SEAD.',
    },
    {
      label: 'Export to Mapping',
      description:
        'Check and export accepted candidates; export New approvals separately. Re-export after changing New values. Saving a decision does not export a link. A failed check leaves accepted links unexported. Manual and unowned links are protected.',
    },
    {
      label: 'Preview',
      description:
        'Temporarily unavailable while the preview is updated to show the source values used to find candidates.',
    },
  ],
  rowActions: [
    {
      label: 'Clear',
      icon: 'mdi-delete-outline',
      description:
        'Open the Remove saved row data dialog to clear the saved decision, delete the sidecar mapping, or both. The change is written immediately; it is not staged.',
    },
  ],
}

export interface ReconciliationWorkspaceHelpContent {
  title: string
  description: string
  modes: Record<'search' | 'browse', { label: string; tips: string[] }>
  saving: { label: string; tips: string[] }
  shortcuts: Array<{ keys: string; action: string }>
}

/**
 * Sidebar help shown while the review workspace is open.
 *
 * Mode tips switch with the Search/Browse toggle; the saving notes and
 * shortcuts are always available.
 */
export const reconciliationWorkspaceHelp: ReconciliationWorkspaceHelpContent = {
  title: 'Review workspace',
  description:
    'Review rows one at a time, search or browse the target records, and stage decisions to save in one batch.',
  modes: {
    search: {
      label: 'Search',
      tips: [
        'Enter searches immediately. Typing without Enter waits for a short pause before the ranked search runs.',
        'Use id: 42 for an exact identifier lookup instead of a ranked search.',
        'Ranked results are limited suggestions, not proof that no match exists.',
        'Select a result, then stage it with the button or Alt+Enter.',
      ],
    },
    browse: {
      label: 'Browse',
      tips: [
        'Browse loads the complete target list for this type once, then filters and sorts it in the browser.',
        'A list larger than the configured row or size limit is not shown in part; use Search instead.',
        'Select a record, then stage it with the button or Alt+Enter.',
      ],
    },
  },
  saving: {
    label: 'Saving and export',
    tips: [
      'Saving a decision stores the choice; it does not export a link.',
      'Export checks accepted candidates against SEAD and records New decisions separately.',
      'New values are part of the approval. Edit them with the New filter and export again before submission.',
      'A failed batch save keeps staged decisions and curated values so you can correct and retry them.',
      'A failed export check leaves accepted links unexported. Manual and unowned links are protected.',
      'After a workspace opens, valid New-only saves and exports still work if the service becomes unavailable.',
    ],
  },
  shortcuts: [
    { keys: 'Alt+Enter', action: 'Stage the selected record' },
    { keys: 'Alt+Right / Alt+Left', action: 'Move to the next or previous row' },
    { keys: 'Alt+Down', action: 'Skip the current row' },
    { keys: 'Alt+Backspace', action: 'Stage New for the current row' },
  ],
}
