import { describe, expect, it } from 'vitest'
import type { MappingEntityResponse, MappingLink, ReconciliationPreviewRow } from '@/types'
import { currentIdOf } from '../reconciliationCurrentId'

const row: ReconciliationPreviewRow = { local_key_value: 'A', site_id: 7 }

function mapping(link?: Partial<MappingLink>): MappingEntityResponse {
  return {
    entity_name: 'site',
    local_key: 'site_code',
    public_id: 'site_id',
    entity_type: 'site',
    links: link ? { A: { target_id: 102, source: 'manual', created_at: '2026-01-01', created_by: 'me', ...link } } : {},
  }
}

describe('currentIdOf', () => {
  it('returns the committed manual link', () => {
    const current = currentIdOf(row, mapping({ committed_at: '2026-01-02' }))

    expect(current.id).toBe(102)
    expect(current.source.label).toBe('Manual')
  })

  it('returns the row ID while a link is not committed', () => {
    const current = currentIdOf(row, mapping({}))

    expect(current.id).toBe(7)
    expect(current.source.label).toBe('Normalized')
  })

  it.each([
    ['2026-01-03', 'Reconciled · verified'],
    [null, 'Reconciled · unverified'],
  ])('labels a reconciled link verified at %s', (verifiedAt, label) => {
    const current = currentIdOf(
      row,
      mapping({ source: 'reconciliation', committed_at: '2026-01-02', verified_at: verifiedAt })
    )

    expect(current.source.label).toBe(label)
  })

  it('labels an imported link', () => {
    expect(currentIdOf(row, mapping({ source: 'import', committed_at: '2026-01-02' })).source.label).toBe('Imported')
  })

  it('has no ID without mapping data', () => {
    const current = currentIdOf(row, null)

    expect(current.id).toBeNull()
    expect(current.source.label).toBe('Unavailable')
  })
})
