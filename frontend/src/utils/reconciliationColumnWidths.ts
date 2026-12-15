/**
 * Column widths of the reconciliation review grid.
 *
 * Widths that the reviewer sets are kept in the browser, per project, entity and target field.
 */

export type ColumnWidths = Record<string, number>

const STORAGE_PREFIX = 'shapeshifter.reconciliation.columnWidths.'

/** The narrowest and widest that auto-sizing makes a column. The reviewer can drag past these. */
export const AUTO_SIZE_LIMITS: Record<string, [number, number]> = {
  local_key_value: [100, 220],
  target_id: [90, 130],
  top_score: [70, 90],
  current_id: [90, 160],
  errors_display: [160, 360],
}
export const SEARCH_LABEL_LIMITS: [number, number] = [160, 320]
export const PROPERTY_LIMITS: [number, number] = [90, 220]

/** The saved widths by column ID; empty when none are saved or they cannot be read. */
export function readColumnWidths(key: string): ColumnWidths {
  try {
    const stored: unknown = JSON.parse(localStorage.getItem(STORAGE_PREFIX + key) ?? '{}')
    if (!stored || typeof stored !== 'object') return {}
    return Object.fromEntries(
      Object.entries(stored).filter(
        (entry): entry is [string, number] => Number.isFinite(entry[1]) && Number(entry[1]) > 0
      )
    )
  } catch {
    // Storage can be blocked or hold something else; the columns are then sized to their content.
    return {}
  }
}

export function saveColumnWidths(key: string, widths: ColumnWidths): void {
  try {
    localStorage.setItem(STORAGE_PREFIX + key, JSON.stringify(widths))
  } catch {
    // The widths then last for this visit only.
  }
}

export function clearColumnWidths(key: string): void {
  try {
    localStorage.removeItem(STORAGE_PREFIX + key)
  } catch {
    // See saveColumnWidths.
  }
}
