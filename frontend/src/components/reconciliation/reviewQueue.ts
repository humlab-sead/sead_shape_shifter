/** One row in the review workspace's Needs review list. */
export interface ReviewQueueEntry {
  /** Business key, or null when the source row has none. */
  key: string | null
  /** Position of the row in the preview rows. */
  index: number
  label: string
  unreviewable: boolean
  /** Why the row cannot be reviewed, or null when it can. */
  reason: string | null
  savedStatus: string | null
  /** True when the row has a decision that has not been saved. */
  staged: boolean
}

export const QUEUE_WIDTH = { default: 360, min: 220, max: 720 } as const

const QUEUE_WIDTH_STORAGE_KEY = 'shapeshifter.reconciliation.queueWidth'

/** Read the stored Needs review width, or the default when there is no usable value. */
export function readQueueWidth(): number {
  try {
    const stored = Number(localStorage.getItem(QUEUE_WIDTH_STORAGE_KEY) ?? Number.NaN)
    if (Number.isFinite(stored) && stored >= QUEUE_WIDTH.min && stored <= QUEUE_WIDTH.max) return stored
  } catch {
    // Storage can be blocked by the browser; the width then lasts for this visit only.
  }
  return QUEUE_WIDTH.default
}

/** Store the Needs review width in the browser. */
export function storeQueueWidth(width: number): void {
  try {
    localStorage.setItem(QUEUE_WIDTH_STORAGE_KEY, String(width))
  } catch {
    // See readQueueWidth: losing the width is harmless.
  }
}
