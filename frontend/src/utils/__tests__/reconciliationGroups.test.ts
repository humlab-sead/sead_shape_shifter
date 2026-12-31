import { describe, expect, it } from 'vitest'
import { buildGroupIndex, differingColumns, effectiveStatus, orderByGroup, rowLabel } from '../reconciliationGroups'
import type { ReconciliationPreviewRow, StagedDecision } from '@/types/reconciliation'

function row(key: string | null, extra: Partial<ReconciliationPreviewRow> = {}): ReconciliationPreviewRow {
  return { local_key_value: key, site_name: `Site ${key}`, status: null, errors: [], ...extra }
}

const rows: ReconciliationPreviewRow[] = [
  row('P', { group_child_keys: ['C', 'gone'] }),
  row('C', { parent_key: 'P' }),
  row('A'),
  row('B'),
  row('R', { status: 'rejected' }),
  row('E', { errors: ['bad'] }),
  row('D'),
  row('D'),
  row(null),
]

describe('buildGroupIndex', () => {
  it('reads saved parents and children, including a child missing from the rows', () => {
    const groups = buildGroupIndex(rows, {})

    expect(groups.savedParent('C')).toBe('P')
    expect(groups.savedParent('gone')).toBe('P')
    expect(groups.savedChildren('P')).toEqual(['C', 'gone'])
    expect(groups.parentOf('A')).toBeNull()
  })

  it('adds staged children and keeps a staged ungroup under its parent until saved', () => {
    const decisions: Record<string, StagedDecision> = {
      A: { status: 'grouped', parent_key: 'B' },
      C: { status: 'ungrouped', parent_key: 'P' },
    }
    const groups = buildGroupIndex(rows, decisions)

    expect(groups.stagedParent('A')).toBe('B')
    expect(groups.parentOf('A')).toBe('B')
    expect(groups.children('B')).toEqual(['A'])
    expect(groups.savedChildren('B')).toEqual([])
    expect(groups.parentOf('C')).toBe('P')
  })

  it('offers for selection only rows with a unique key, no errors and no group', () => {
    const groups = buildGroupIndex(rows, { A: { status: 'grouped', parent_key: 'B' } })

    expect(rows.filter((item) => groups.canSelect(item)).map((item) => item.local_key_value)).toEqual(['R'])
  })

  it('offers as parents rows that are not selected, grouped or rejected', () => {
    const groups = buildGroupIndex(rows, {})
    const selected = new Set(['A'])

    expect(rows.filter((item) => groups.canBeParent(item, selected)).map((item) => item.local_key_value)).toEqual([
      'P',
      'B',
    ])
  })

  it('judges a parent by the status it will have after saving', () => {
    const groups = buildGroupIndex(rows, { B: { status: 'rejected' }, R: { status: 'local-only' } })
    const keys = rows.filter((item) => groups.canBeParent(item, new Set())).map((item) => item.local_key_value)

    expect(keys).toContain('R')
    expect(keys).not.toContain('B')
    expect(effectiveStatus(row('X', { status: 'accepted' }), { status: 'grouped', parent_key: 'P' })).toBe('accepted')
  })
})

describe('group helpers', () => {
  it('uses the original metadata-named source column for labels and grouping comparisons', () => {
    const a = row('A', { reconciliation_metadata: { source_value: 'First' } })
    const b = row('B', { reconciliation_metadata: { source_value: 'Second' } })

    expect(rowLabel(a, 'reconciliation_metadata')).toBe('First')
    expect(differingColumns([a, b], ['reconciliation_metadata'])).toEqual(['reconciliation_metadata'])
  })

  it('names a row by its label, else its key', () => {
    expect(rowLabel(row('A'), 'site_name')).toBe('Site A')
    expect(rowLabel(row('A', { site_name: '' }), 'site_name')).toBe('A')
    expect(rowLabel(undefined, 'site_name', 'gone')).toBe('gone')
  })

  it('reports differing columns, treating a missing value as an empty one', () => {
    const members = [row('A', { method_id: 1, note: null }), row('B', { method_id: 2 })]

    expect(differingColumns(members, ['method_id', 'note'])).toEqual(['method_id'])
  })

  it('puts children directly after their parent and leaves orphans in place', () => {
    const parents: Record<string, string> = { a: 'c', b: 'c', d: 'missing' }

    expect(
      orderByGroup(
        ['a', 'b', 'c', 'd', 'e'],
        (id) => id,
        (id) => parents[id] ?? null
      )
    ).toEqual(['c', 'a', 'b', 'd', 'e'])
  })
})
