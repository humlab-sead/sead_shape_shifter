import { describe, expect, it } from 'vitest'

import { buildDecisionDrafts, displayedValuesFor, expectedCuratedValuesFor } from '../reconciliationDrafts'
import type { ReconciliationPreviewRow, StagedDecision, WorkspaceRowDraft } from '@/types/reconciliation'

function draft(decision: StagedDecision | null, notes = ''): WorkspaceRowDraft {
  return { query: '', notes, decision, displayedValues: { site_name: 'Alpha' } }
}

describe('buildDecisionDrafts', () => {
  it('builds one request per staged status and skips rows with nothing staged', () => {
    const requests = buildDecisionDrafts({
      A: draft({ status: 'accepted', id: 'uri/101', target_id: 101, name: 'Alpha' }, '  kept  '),
      B: draft({ status: 'local-only' }),
      C: draft({ status: 'rejected', expected_curated_values: { site_name: 'Old' } }, '   '),
      D: draft(null, 'notes only'),
    })

    const base = { displayed_values: { site_name: 'Alpha' } }
    expect(requests).toEqual([
      { ...base, local_key_value: 'A', status: 'accepted', target_id: 101, candidate_id: 'uri/101', notes: 'kept' },
      {
        ...base,
        local_key_value: 'B',
        status: 'local-only',
        target_id: null,
        candidate_id: null,
        notes: null,
        curated_values: {},
      },
      {
        ...base,
        local_key_value: 'C',
        status: 'rejected',
        target_id: null,
        candidate_id: null,
        notes: null,
        expected_curated_values: { site_name: 'Old' },
      },
    ])
    expect(requests[2]).not.toHaveProperty('curated_values')
  })
})

describe('displayedValuesFor', () => {
  it('keeps scalar source columns and drops reconciliation columns', () => {
    const row: ReconciliationPreviewRow = {
      local_key_value: 'A',
      status: 'accepted',
      target_id: 1,
      candidate_id: 'x',
      confidence: 1,
      notes: 'n',
      candidates: [],
      errors: [],
      site_name: 'Alpha',
      depth: 0,
      checked: false,
      empty: null,
      curation_source_values: { site_name: 'Alpha' },
    }

    expect(displayedValuesFor(row)).toEqual({ site_name: 'Alpha', depth: 0, checked: false, empty: null })
  })
})

describe('expectedCuratedValuesFor', () => {
  const savedNew: ReconciliationPreviewRow = { status: 'local-only', curated_values: { site_name: 'Saved' } }

  it('takes the saved New values when nothing is staged', () => {
    expect(expectedCuratedValuesFor(undefined, savedNew)).toEqual({ site_name: 'Saved' })
    expect(expectedCuratedValuesFor(draft(null), { status: 'local-only' })).toEqual({})
    expect(expectedCuratedValuesFor(undefined, { status: 'accepted' })).toBeUndefined()
  })

  it('keeps the value the staged decision carries', () => {
    const staged = draft({ status: 'rejected', expected_curated_values: { site_name: 'Loaded' } })

    expect(expectedCuratedValuesFor(staged, savedNew)).toEqual({ site_name: 'Loaded' })
    expect(expectedCuratedValuesFor(draft({ status: 'rejected' }), savedNew)).toBeUndefined()
  })
})

describe('preview fields that are not source columns', () => {
  const previewRow = {
    local_key_value: 'K1',
    site_name: 'Label 1',
    site_id: null,
    status: null,
    curated_values: null,
    curation_source_values: {},
  }

  it('leaves them out of the displayed values', () => {
    expect(displayedValuesFor(previewRow)).toEqual({ site_name: 'Label 1', site_id: null })
  })

  it('leaves them out of the batch request for a draft stored with them', () => {
    const requests = buildDecisionDrafts({
      K1: {
        query: '',
        notes: '',
        decision: { status: 'rejected' },
        displayedValues: { site_name: 'Label 1', curated_values: null },
      },
    })

    expect(requests[0]?.displayed_values).toEqual({ site_name: 'Label 1' })
  })
})
