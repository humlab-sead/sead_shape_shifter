import { describe, expect, it } from 'vitest'
import { hasCatalogEntry } from '@/utils/reconciliationDecision'

describe('hasCatalogEntry', () => {
  it.each([null, undefined])('is false without a status (%s)', (status) => {
    expect(hasCatalogEntry(status, 'notes')).toBe(false)
  })

  it.each([null, undefined, '', '   '])('is false for a proposed row without notes (%j)', (notes) => {
    expect(hasCatalogEntry('proposed', notes)).toBe(false)
  })

  it('is true for a proposed row with notes', () => {
    expect(hasCatalogEntry('proposed', 'check spelling')).toBe(true)
  })

  it.each(['accepted', 'rejected', 'local-only'] as const)('is true for a %s decision', (status) => {
    expect(hasCatalogEntry(status, '')).toBe(true)
  })
})
