import { describe, expect, it } from 'vitest'

import {
  isHiddenWhenReviewed,
  isUnreviewable,
  rowErrors,
  rowKey,
  targetIdFromCandidateId,
  topCandidateScore,
} from '../reconciliationReview'
import type { ReconciliationDecisionStatus, ReconciliationPreviewRow } from '@/types/reconciliation'

const statuses: Array<ReconciliationDecisionStatus | null> = [null, 'proposed', 'accepted', 'rejected', 'local-only']

describe('isHiddenWhenReviewed', () => {
  const cases = statuses.flatMap((status) =>
    [false, true].flatMap((staged) =>
      ['K1', null].flatMap((key) => [[], ['bad row']].map((errors) => ({ status, staged, key, errors })))
    )
  )

  it.each(cases)('status $status, staged $staged, key $key, errors $errors', ({ status, staged, key, errors }) => {
    const hidden = (status === 'accepted' || status === 'rejected') && !staged && key !== null && errors.length === 0

    expect(isHiddenWhenReviewed({ local_key_value: key, status, errors }, staged)).toBe(hidden)
  })

  it('does not hide a row without a status field', () => {
    expect(isHiddenWhenReviewed({ local_key_value: 'K1' }, false)).toBe(false)
  })
})

describe('row rules', () => {
  it('reads the key and errors of a row', () => {
    const row: ReconciliationPreviewRow = { local_key_value: '', errors: ['first', 3 as unknown as string] }

    expect(rowKey(row)).toBeNull()
    expect(rowErrors(row)).toEqual(['first'])
    expect(isUnreviewable(row)).toBe(true)
    expect(isUnreviewable({ local_key_value: 'K1', errors: [] })).toBe(false)
  })

  it.each([
    ['https://w3id.org/sead/id/feature_type/101', 101],
    ['https://w3id.org/sead/id/feature_type/101/', 101],
    ['https://w3id.org/sead/id/feature_type/abc', null],
    ['https://w3id.org/sead/id/feature_type/0', 0],
    ['https://w3id.org/sead/id/feature_type/-1', null],
    ['101', null],
  ])('reads the target ID of %s', (id, expected) => {
    expect(targetIdFromCandidateId(id)).toBe(expected)
  })

  it.each([
    ['no candidates', [], null],
    ['candidates without a score', [{ id: 'a', name: 'a', score: null }], null],
    ['a zero score', [{ id: 'a', name: 'a', score: 0 }], 0],
    [
      'several scores',
      [
        { id: 'a', name: 'a', score: 12 },
        { id: 'b', name: 'b' },
        { id: 'c', name: 'c', score: 88 },
      ],
      88,
    ],
  ])('takes the top score from %s', (_name, candidates, expected) => {
    expect(topCandidateScore({ candidates: candidates as ReconciliationPreviewRow['candidates'] })).toBe(expected)
  })
})
