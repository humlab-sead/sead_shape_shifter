/**
 * Rules about grouped rows, shared by the review grid, the Group under dialog, the decision pane and movement.
 *
 * A group is one parent row with child rows. A child takes its parent's decision and has none of its own.
 */

import { rowErrors, rowKey, sourceValue } from '@/utils/reconciliationReview'
import type { ReconciliationDecisionStatus, ReconciliationPreviewRow, StagedDecision } from '@/types/reconciliation'

export interface GroupIndex {
  /** The preview row of a key, when exactly one row has the key. */
  row(key: string): ReconciliationPreviewRow | undefined
  /** The parent the key is saved under. */
  savedParent(key: string): string | null
  /** The parent the key is staged to be grouped under. */
  stagedParent(key: string): string | null
  /** The saved or staged parent. A row with a staged ungroup keeps its saved parent until saved. */
  parentOf(key: string): string | null
  /** The keys saved under this parent, including keys that are no longer in the source rows. */
  savedChildren(key: string): string[]
  /** The saved and staged children of this parent. */
  children(key: string): string[]
  /** True when the row can be selected to be grouped under another row. */
  canSelect(row: ReconciliationPreviewRow): boolean
  /** True when the selected rows can be grouped under this row. */
  canBeParent(row: ReconciliationPreviewRow, selected: ReadonlySet<string>): boolean
}

/** The status a row will have after saving: its staged decision, else its saved status. */
export function effectiveStatus(
  row: ReconciliationPreviewRow,
  staged: StagedDecision | undefined
): ReconciliationDecisionStatus | null {
  if (staged && staged.status !== 'grouped' && staged.status !== 'ungrouped') return staged.status
  return row.status ?? null
}

export function buildGroupIndex(
  rows: ReconciliationPreviewRow[],
  decisions: Record<string, StagedDecision>
): GroupIndex {
  const byKey = new Map<string, ReconciliationPreviewRow>()
  const repeated = new Set<string>()
  const savedParents = new Map<string, string>()
  const savedChildKeys = new Map<string, Set<string>>()
  const stagedChildKeys = new Map<string, Set<string>>()

  function add(index: Map<string, Set<string>>, parent: string, child: string) {
    const children = index.get(parent)
    if (children) children.add(child)
    else index.set(parent, new Set([child]))
  }

  function addSaved(parent: string, child: string) {
    savedParents.set(child, parent)
    add(savedChildKeys, parent, child)
  }

  for (const row of rows) {
    const key = rowKey(row)
    if (!key) continue
    if (byKey.has(key)) repeated.add(key)
    else byKey.set(key, row)
    if (row.parent_key) addSaved(row.parent_key, key)
    for (const child of row.group_child_keys ?? []) addSaved(key, child)
  }
  for (const key of repeated) byKey.delete(key)

  for (const [key, decision] of Object.entries(decisions)) {
    if (decision.status === 'grouped') add(stagedChildKeys, decision.parent_key, key)
  }

  const savedParent = (key: string) => savedParents.get(key) ?? null
  const stagedParent = (key: string) => {
    const decision = decisions[key]
    return decision?.status === 'grouped' ? decision.parent_key : null
  }
  const parentOf = (key: string) => stagedParent(key) ?? savedParent(key)
  const savedChildren = (key: string) => [...(savedChildKeys.get(key) ?? [])]
  const children = (key: string) => [
    ...new Set([...(savedChildKeys.get(key) ?? []), ...(stagedChildKeys.get(key) ?? [])]),
  ]

  /** The key of a row that can take part in grouping: unique and without errors. */
  function usableKey(row: ReconciliationPreviewRow): string | null {
    const key = rowKey(row)
    return key && byKey.has(key) && rowErrors(row).length === 0 ? key : null
  }

  return {
    row: (key) => byKey.get(key),
    savedParent,
    stagedParent,
    parentOf,
    savedChildren,
    children,
    canSelect(row) {
      const key = usableKey(row)
      return key !== null && parentOf(key) === null && children(key).length === 0
    },
    canBeParent(row, selected) {
      const key = usableKey(row)
      if (key === null || selected.has(key) || parentOf(key) !== null) return false
      return effectiveStatus(row, decisions[key]) !== 'rejected'
    },
  }
}

/** The text that names a row: its search label, else its business key. */
export function rowLabel(row: ReconciliationPreviewRow | undefined, targetField: string, key = ''): string {
  const label = row ? sourceValue(row, targetField) : undefined
  if (typeof label === 'string' && label.trim()) return label
  if (typeof label === 'number') return String(label)
  return (row ? rowKey(row) : null) ?? key
}

/** The columns in which the rows do not all hold the same value. A missing value equals an empty (null) one. */
export function differingColumns(rows: ReconciliationPreviewRow[], columns: string[]): string[] {
  return columns.filter(
    (column) => new Set(rows.map((row) => JSON.stringify(sourceValue(row, column) ?? null))).size > 1
  )
}

/**
 * Move each child directly after its parent, keeping the order of the parents and of one parent's children.
 * A child whose parent is not in the list stays where it is.
 */
export function orderByGroup<T>(items: T[], idOf: (item: T) => string, parentIdOf: (item: T) => string | null): T[] {
  const present = new Set(items.map(idOf))
  const children = new Map<string, T[]>()
  const top: T[] = []
  for (const item of items) {
    const parent = parentIdOf(item)
    if (parent === null || parent === idOf(item) || !present.has(parent)) {
      top.push(item)
      continue
    }
    const siblings = children.get(parent)
    if (siblings) siblings.push(item)
    else children.set(parent, [item])
  }
  if (children.size === 0) return items
  return top.flatMap((item) => [item, ...(children.get(idOf(item)) ?? [])])
}
