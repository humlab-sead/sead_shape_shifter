import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { effectScope, nextTick, ref } from 'vue'

import { useReviewDrafts } from '../useReviewDrafts'
import type {
  DecisionDraftRequest,
  DecisionState,
  EntityResolutionCatalog,
  ReconciliationPreviewRow,
  SelectionRecord,
} from '@/types/reconciliation'

const mocks = vi.hoisted(() => ({
  get: vi.fn(),
  saveDecisionBatch: vi.fn(),
}))

vi.mock('@/api/client', () => ({ apiClient: { get: mocks.get } }))
vi.mock('@/api/reconciliation', () => ({
  reconciliationSpecApi: {},
  reconciliationServiceApi: { saveDecisionBatch: mocks.saveDecisionBatch },
}))

// Node's own localStorage hides jsdom's, so tests provide one.
const storage = new Map<string, string>()
let storageFails = false
vi.stubGlobal('localStorage', {
  getItem: (key: string) => storage.get(key) ?? null,
  setItem: (key: string, value: string) => {
    if (storageFails) throw new Error('QuotaExceededError')
    storage.set(key, value)
  },
  removeItem: (key: string) => void storage.delete(key),
  clear: () => storage.clear(),
})

const record: SelectionRecord = { id: 'uri/101', target_id: 101, type: 'feature_type', name: 'Bronze', fields: {} }

function previewRows(): ReconciliationPreviewRow[] {
  return ['A', 'B', 'C'].map((key) => ({ local_key_value: key, site_name: key, status: null, errors: [] }))
}

/** Serve the saved decisions the pre-save comparison reads. */
function catalog(states: Record<string, Partial<DecisionState>> = {}) {
  mocks.get.mockResolvedValue({
    data: {
      version: '3.0',
      service_url: '',
      entities: {
        site: {
          site_name: {
            mapping: Object.entries(states).map(([key, state]) => ({ local_key_value: key, ...state })),
          },
        },
      },
    } as unknown as EntityResolutionCatalog,
  })
}

function batchSucceeds() {
  mocks.saveDecisionBatch.mockImplementation(async (_p, _e, _f, request: { drafts: DecisionDraftRequest[] }) => ({
    saved: request.drafts.map((draft) => ({
      local_key_value: draft.local_key_value,
      status: draft.status,
      target_id: draft.target_id,
      candidate_id: draft.candidate_id,
      notes: draft.notes,
      curated_values: draft.curated_values ?? null,
    })),
    counts: {
      saved: request.drafts.length,
      accepted: 0,
      local_only: 0,
      rejected: 0,
      specification: { accepted: 0, local_only: 0, proposed: 0, rejected: 0, total: request.drafts.length },
    },
  }))
}

function create(initial = previewRows(), projectName = 'project') {
  const rows = ref(initial)
  const onSaved = vi.fn()
  const drafts = effectScope().run(() =>
    useReviewDrafts({
      projectName,
      entityName: 'site',
      targetField: 'site_name',
      previewRows: () => rows.value,
      onSaved,
    })
  )!
  return { drafts, rows, onSaved }
}

function submitted(call = 0): DecisionDraftRequest[] {
  return mocks.saveDecisionBatch.mock.calls[call]![3].drafts
}

/** Holds back the next call of a mock until `release` is called, then answers as it would have. */
function holdNext(mock: typeof mocks.get) {
  const answer = mock.getMockImplementation()!
  let release!: () => void
  const released = new Promise<void>((resolve) => (release = resolve))
  mock.mockImplementationOnce(async (...args: unknown[]) => {
    await released
    return answer(...args)
  })
  return release
}

describe('useReviewDrafts', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    storage.clear()
    storageFails = false
    setActivePinia(createPinia())
    catalog()
    batchSucceeds()
  })

  it('stages every status and saves them in one batch', async () => {
    const { drafts, onSaved } = create()

    drafts.stageAccepted('A', record)
    drafts.stageNew('B', { site_name: 'New B' }, 'why')
    drafts.stageRejected('C')
    expect(drafts.unsavedCount.value).toBe(3)

    await expect(drafts.save()).resolves.toBe(true)

    expect(mocks.saveDecisionBatch).toHaveBeenCalledTimes(1)
    expect(submitted().map((draft) => [draft.local_key_value, draft.status, draft.notes])).toEqual([
      ['A', 'accepted', null],
      ['B', 'local-only', 'why'],
      ['C', 'rejected', null],
    ])
    expect(submitted()[0]!.displayed_values).toEqual({ site_name: 'A' })
    expect(drafts.unsavedCount.value).toBe(0)
    expect(drafts.saveSummary.value).toContain('Saved 3 decisions')
    expect(onSaved).toHaveBeenCalledTimes(1)
  })

  it('keeps the decisions object while only notes or search settings change', () => {
    const { drafts } = create()
    drafts.stageRejected('A')
    const before = drafts.decisions.value

    drafts.setNotes('A', 'typing')
    drafts.setNotes('B', 'typing')
    drafts.setSelectionState({ ...drafts.selectionState.value, searchQuery: 'x' })

    expect(drafts.decisions.value).toBe(before)
    drafts.clearStaged('A')
    expect(drafts.decisions.value).toEqual({})
  })

  it('keeps every draft and reports the issues when the batch fails', async () => {
    mocks.saveDecisionBatch.mockRejectedValue({
      response: {
        data: { detail: { message: 'Rejected', issues: [{ local_key_value: 'A', code: 'x', message: 'bad' }] } },
      },
    })
    const { drafts } = create()
    drafts.stageRejected('A')

    await expect(drafts.save()).resolves.toBe(false)

    expect(drafts.unsavedCount.value).toBe(1)
    expect(drafts.saveError.value).toBe('Rejected')
    expect(drafts.saveIssues.value).toEqual([{ local_key_value: 'A', code: 'x', message: 'bad' }])
  })

  it('asks before replacing a changed decision and saves after confirmation', async () => {
    catalog({ A: { status: 'rejected' } })
    const { drafts } = create()
    drafts.stageAccepted('A', record)

    await expect(drafts.save()).resolves.toBe(false)
    expect(drafts.conflictChanges.value.map((change) => change.key)).toEqual(['A'])
    expect(mocks.saveDecisionBatch).not.toHaveBeenCalled()

    drafts.cancelConflict()
    expect(drafts.conflict.value).toBeNull()
    expect(drafts.unsavedCount.value).toBe(1)

    await drafts.save()
    await expect(drafts.confirmConflict()).resolves.toBe(true)
    expect(mocks.saveDecisionBatch).toHaveBeenCalledTimes(1)
    expect(drafts.conflict.value).toBeNull()
  })

  it('saves nothing when the comparison cannot be read', async () => {
    mocks.get.mockRejectedValue(new Error('catalog unavailable'))
    const { drafts } = create()
    drafts.stageRejected('A')

    await expect(drafts.save()).resolves.toBe(false)

    expect(mocks.saveDecisionBatch).not.toHaveBeenCalled()
    expect(drafts.saveError.value).toContain('catalog unavailable')
    expect(drafts.unsavedCount.value).toBe(1)
  })

  it.each([
    ['without saved New values', undefined],
    ['replacing saved New values', { site_name: 'Saved' }],
  ])('expects the just saved New values in a decision restaged during a save %s', async (_case, saved) => {
    const rows = previewRows()
    if (saved) {
      rows[0] = { ...rows[0]!, status: 'local-only', curated_values: saved }
      catalog({ A: { status: 'local-only', curated_values: saved } })
    }
    const { drafts } = create(rows)
    drafts.stageNew('A', { site_name: 'First' }, null)
    const release = holdNext(mocks.saveDecisionBatch)

    const saving = drafts.save()
    await vi.waitFor(() => expect(mocks.saveDecisionBatch).toHaveBeenCalled())
    drafts.stageNew('A', { site_name: 'Second' }, null)
    release()
    await saving

    expect(drafts.decisions.value.A).toEqual({
      status: 'local-only',
      curated_values: { site_name: 'Second' },
      expected_curated_values: { site_name: 'First' },
    })
  })

  it('expects no New values in a decision restaged while New was replaced', async () => {
    const rows = previewRows()
    rows[0] = { ...rows[0]!, status: 'local-only', curated_values: { site_name: 'Saved' } }
    catalog({ A: { status: 'local-only', curated_values: { site_name: 'Saved' } } })
    const { drafts } = create(rows)
    drafts.stageRejected('A')
    const release = holdNext(mocks.saveDecisionBatch)

    const saving = drafts.save()
    await vi.waitFor(() => expect(mocks.saveDecisionBatch).toHaveBeenCalled())
    drafts.stageAccepted('A', record)
    release()
    await saving

    expect(drafts.decisions.value.A).toMatchObject({ status: 'accepted' })
    expect(drafts.decisions.value.A).not.toHaveProperty('expected_curated_values')
  })

  it('submits only the rows that were checked when more are staged during the check', async () => {
    const { drafts } = create()
    drafts.stageRejected('A')
    const release = holdNext(mocks.get)

    const saving = drafts.save()
    drafts.stageRejected('B')
    release()
    await expect(saving).resolves.toBe(true)

    expect(submitted().map((draft) => draft.local_key_value)).toEqual(['A'])
    expect(Object.keys(drafts.decisions.value)).toEqual(['B'])
  })

  it('submits only the checked rows after a conflict is confirmed', async () => {
    catalog({ A: { status: 'rejected' } })
    const { drafts } = create()
    drafts.stageAccepted('A', record)
    const release = holdNext(mocks.get)

    const saving = drafts.save()
    drafts.stageRejected('B')
    release()
    await expect(saving).resolves.toBe(false)
    await expect(drafts.confirmConflict()).resolves.toBe(true)

    expect(submitted().map((draft) => draft.local_key_value)).toEqual(['A'])
    expect(Object.keys(drafts.decisions.value)).toEqual(['B'])
  })

  it('keeps a decision staged when its notes change during a save', async () => {
    const { drafts } = create()
    drafts.stageRejected('A')
    const release = holdNext(mocks.get)

    const saving = drafts.save()
    drafts.setNotes('A', 'added late')
    release()
    await saving

    expect(submitted()[0]!.notes).toBeNull()
    expect(drafts.decisions.value.A).toEqual({ status: 'rejected' })
    expect(drafts.rowDrafts.value.A!.notes).toBe('added late')
  })

  it('discards every staged decision', () => {
    const { drafts } = create()
    drafts.stageRejected('A')
    drafts.stageAccepted('B', record)

    drafts.discardAll()

    expect(drafts.unsavedCount.value).toBe(0)
    expect(create().drafts.unsavedCount.value).toBe(0)
  })

  it('restores stored drafts and drops those of missing rows', () => {
    const first = create().drafts
    first.stageAccepted('A', record)
    first.stageRejected('C')
    first.setFocusedKey('A')

    const { drafts } = create(previewRows().slice(0, 2))

    expect(Object.keys(drafts.decisions.value)).toEqual(['A'])
    expect(drafts.focusedKey.value).toBe('A')
    expect(drafts.restoreNotice.value).toContain('Restored 1 unsaved decision')
  })

  it('never lets one project restore another project draft or focused row', () => {
    const alpha = create(previewRows(), 'alpha').drafts
    alpha.stageAccepted('A', record)
    alpha.setFocusedKey('A')

    // Same entity, target field and keys under another project.
    const beta = create(previewRows(), 'beta').drafts
    expect(beta.unsavedCount.value).toBe(0)
    expect(beta.focusedKey.value).toBeNull()
    expect(beta.restoreNotice.value).toBeNull()

    beta.stageRejected('C')
    beta.setFocusedKey('C')

    const alphaAgain = create(previewRows(), 'alpha').drafts
    expect(Object.keys(alphaAgain.decisions.value)).toEqual(['A'])
    expect(alphaAgain.focusedKey.value).toBe('A')
    expect(alphaAgain.restoreNotice.value).toContain('Restored 1 unsaved decision')
    const betaAgain = create(previewRows(), 'beta').drafts
    expect(Object.keys(betaAgain.decisions.value)).toEqual(['C'])
    expect(betaAgain.focusedKey.value).toBe('C')
  })

  it('reports an unreadable stored draft', () => {
    storage.set('shapeshifter.reconciliation.workspace', 'not json')

    const { drafts } = create()

    expect(drafts.restoreNotice.value).toContain('could not be read')
    expect(drafts.unsavedCount.value).toBe(0)
  })

  it('reports storage that cannot keep the draft', () => {
    const { drafts } = create()
    storageFails = true

    drafts.stageRejected('A')

    expect(drafts.storageError.value).toContain('could not store')
    expect(drafts.unsavedCount.value).toBe(1)
  })

  it('takes reloaded rows as the saved state of keys with nothing staged', async () => {
    const { drafts, rows } = create()
    drafts.stageRejected('A')
    rows.value = previewRows().map((row) => ({ ...row, status: 'accepted' as const, target_id: 5 }))
    await nextTick()
    drafts.stageRejected('B')
    catalog({ A: { status: 'accepted', target_id: 5 }, B: { status: 'accepted', target_id: 5 } })

    await drafts.save()

    // A was staged against the state before the reload, so its change is reported; B is not.
    expect(drafts.conflict.value?.keys).toEqual(['A'])
  })

  it('raises no false conflict when saved New values are edited again', async () => {
    const { drafts } = create()
    drafts.stageNew('A', { site_name: 'First' }, null)
    await drafts.save()
    catalog({ A: { status: 'local-only', curated_values: { site_name: 'First' } } })

    drafts.stageNew('A', { site_name: 'Second' }, null)
    await expect(drafts.save()).resolves.toBe(true)
  })

  it('keeps the staged decision of a cleared key without its expected values', async () => {
    const rows = previewRows()
    rows[0] = { ...rows[0]!, status: 'local-only', curated_values: { site_name: 'Saved' } }
    const { drafts } = create(rows)
    drafts.stageRejected('A')
    expect(drafts.decisions.value.A).toEqual({ status: 'rejected', expected_curated_values: { site_name: 'Saved' } })

    drafts.decisionCleared('A')

    expect(drafts.decisions.value.A).toEqual({ status: 'rejected' })
    await expect(drafts.save()).resolves.toBe(true)
    expect(submitted()[0]).not.toHaveProperty('expected_curated_values')
  })
})

describe('useReviewDrafts groups', () => {
  function groupRows(): ReconciliationPreviewRow[] {
    return [
      { local_key_value: 'P', site_name: 'P', status: 'rejected', errors: [], group_child_keys: ['C', 'gone'] },
      { local_key_value: 'C', site_name: 'C', status: null, errors: [], parent_key: 'P' },
      { local_key_value: 'A', site_name: 'A', status: 'accepted', target_id: 5, notes: 'why', errors: [] },
      {
        local_key_value: 'B',
        site_name: 'B',
        status: 'local-only',
        curated_values: { site_name: 'New B' },
        errors: [],
      },
    ]
  }

  beforeEach(() => {
    vi.clearAllMocks()
    storage.clear()
    storageFails = false
    setActivePinia(createPinia())
    catalog({
      P: { status: 'rejected' },
      A: { status: 'accepted', target_id: 5, notes: 'why' },
      B: { status: 'local-only', curated_values: { site_name: 'New B' } },
    })
    batchSucceeds()
  })

  it('stages grouped and ungrouped rows, restores them and sends them without notes', async () => {
    const { drafts } = create(groupRows())
    drafts.setNotes('A', 'kept in the browser only')
    drafts.stageGrouped(['A', 'B'], 'P')
    drafts.stageUngrouped('gone', 'P')

    const restored = create(groupRows()).drafts
    expect(restored.decisions.value).toEqual({
      A: { status: 'grouped', parent_key: 'P' },
      B: { status: 'grouped', parent_key: 'P', expected_curated_values: { site_name: 'New B' } },
      gone: { status: 'ungrouped', parent_key: 'P' },
    })

    await expect(restored.save()).resolves.toBe(true)

    expect(submitted()).toEqual([
      { local_key_value: 'A', status: 'grouped', parent_key: 'P', displayed_values: { site_name: 'A' } },
      {
        local_key_value: 'B',
        status: 'grouped',
        parent_key: 'P',
        displayed_values: { site_name: 'B' },
        expected_curated_values: { site_name: 'New B' },
      },
      { local_key_value: 'gone', status: 'ungrouped', parent_key: 'P', displayed_values: {} },
    ])
    expect(restored.unsavedCount.value).toBe(0)
    expect(restored.rowDrafts.value.A!.notes).toBe('')
  })

  it('keeps every staged group change when the batch is rejected', async () => {
    mocks.saveDecisionBatch.mockRejectedValue(new Error('rejected'))
    const { drafts } = create(groupRows())
    drafts.stageGrouped(['A', 'B'], 'P')
    drafts.stageUngrouped('C', 'P')

    await expect(drafts.save()).resolves.toBe(false)

    expect(drafts.unsavedCount.value).toBe(3)
  })

  it('replaces a staged decision when the row is grouped, and clears it again', () => {
    const { drafts } = create(groupRows())
    drafts.stageRejected('A')
    drafts.stageGrouped(['A'], 'P')
    expect(drafts.decisions.value.A).toEqual({ status: 'grouped', parent_key: 'P' })

    drafts.clearStaged('A')
    expect(drafts.unsavedCount.value).toBe(0)
  })
})
