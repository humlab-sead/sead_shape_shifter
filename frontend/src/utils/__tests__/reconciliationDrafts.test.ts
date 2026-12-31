import { describe, expect, it } from 'vitest'

import {
  buildDecisionDrafts,
  displayedValuesFor,
  expectedCuratedValuesFor,
  saveSummaryText,
} from '../reconciliationDrafts'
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
  it('sends source values rather than generated translation metadata', () => {
    const displayed = displayedValuesFor({
      site_name: 'härd',
      translation: 'source translation',
      reconciliation_metadata: {
        source_value: 'source metadata',
        translation: { source_language: 'sv', target_language: 'en', terms: ['hearth'] },
      },
    })
    expect(displayed).toEqual({
      site_name: 'härd',
      translation: 'source translation',
      reconciliation_metadata: 'source metadata',
    })
    expect(
      buildDecisionDrafts({ A: { ...draft({ status: 'rejected' }), displayedValues: displayed } })[0]?.displayed_values
    ).toEqual(displayed)
  })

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

describe('group changes', () => {
  it('does not send group fields of a preview row as displayed values', () => {
    expect(
      displayedValuesFor({ local_key_value: 'A', site_name: 'A', parent_key: null, group_child_keys: [] })
    ).toEqual({ site_name: 'A' })
  })

  it('adds the grouped counts and the rows whose notes were removed to the save summary', () => {
    const text = saveSummaryText({
      saved: [{ local_key_value: 'A', status: 'grouped', parent_key: 'P', dropped_notes: 'why' }],
      counts: {
        saved: 1,
        accepted: 0,
        local_only: 0,
        rejected: 0,
        grouped: 1,
        ungrouped: 0,
        specification: { accepted: 0, local_only: 0, proposed: 0, rejected: 0, total: 0 },
      },
    })

    expect(text).toContain('Rows grouped: 1; rows ungrouped: 0.')
    expect(text).toContain('Notes were removed from: A.')
  })
})
