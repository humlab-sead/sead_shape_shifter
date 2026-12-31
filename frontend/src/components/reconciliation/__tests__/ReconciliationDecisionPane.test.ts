import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createVuetify } from 'vuetify'
import * as components from 'vuetify/components'
import * as directives from 'vuetify/directives'
import { defineComponent, h, nextTick, reactive } from 'vue'

import ReconciliationDecisionPane from '../ReconciliationDecisionPane.vue'
import NewDecisionCurationDialog from '../NewDecisionCurationDialog.vue'
import { useReviewDrafts, type ReviewDrafts } from '@/composables/useReviewDrafts'
import type {
  ReconciliationCandidate,
  ReconciliationPreviewRow,
  SelectionCapabilities,
  SelectionRecord,
  SelectionSearchResult,
} from '@/types/reconciliation'

vi.mock('ag-grid-vue3', () => ({
  AgGridVue: {
    name: 'AgGridVue',
    props: ['rowData', 'columnDefs'],
    emits: ['row-clicked', 'grid-ready'],
    template: `
      <div data-testid="grid-stub">
        <div data-testid="grid-columns">{{ (columnDefs ?? []).map((column) => column.headerName).join('|') }}</div>
        <div v-for="row in rowData" :key="row.id" :data-testid="'result-' + row.target_id"
          @click="$emit('row-clicked', { data: row })">{{ row.name }}</div>
      </div>
    `,
  },
}))

const record: SelectionRecord = { id: 'record/201', target_id: 201, type: 'site', name: 'Iron Age', fields: {} }
function details(targetId: number) {
  return { target_id: targetId, type: 'site', name: `Record ${targetId}`, description: null, fields: {} }
}
const suggestion: ReconciliationCandidate = {
  id: 'https://authority.example.test/site/105',
  name: 'Suggested',
  score: 76,
}

function capabilities(change: Partial<SelectionCapabilities['type']> = {}): SelectionCapabilities {
  return {
    version: 1,
    type: {
      type: 'site',
      search_supported: true,
      identifier_search_supported: true,
      browse_supported: true,
      details_supported: false,
      export_verification_supported: false,
      id_base: null,
      id_path: 'site',
      browse_max_rows: 500,
      browse_max_bytes: 1000,
      interactive_search_max_results: 25,
      display_fields: [],
      text_filter_fields: ['name'],
      sort_fields: [],
      field_filters: [],
      ...change,
    },
  }
}

const store = reactive({
  loadSelectionCapabilities: vi.fn(),
  searchSelection: vi.fn(),
  browseSelection: vi.fn(),
  loadRecordDetails: vi.fn(),
  suggestEntities: vi.fn(),
  decisionStatesFromPreview: vi.fn(() => ({})),
  loadWorkspaceDraft: vi.fn(() => ({ status: 'empty', draft: null })),
  saveWorkspaceDraft: vi.fn(() => true),
})

vi.mock('@/stores/reconciliation', () => ({ useReconciliationStore: () => store }))

vi.stubGlobal(
  'ResizeObserver',
  class {
    observe() {}
    unobserve() {}
    disconnect() {}
  }
)

const vuetify = createVuetify({ components, directives })

const withCandidates: ReconciliationPreviewRow = {
  local_key_value: 'A',
  site_name: 'Alpha',
  status: 'proposed',
  notes: 'earlier note',
  candidates: [
    { id: 'https://w3id.org/sead/id/site/101', name: 'Weak', score: 40, description: 'a description' },
    { id: 'https://w3id.org/sead/id/site/102', name: 'Strong', score: 97 },
    { id: 'urn:no-number', name: 'Odd', score: null },
  ],
}
const plain: ReconciliationPreviewRow = { local_key_value: 'B', site_name: 'Beta', status: null }
const keyless: ReconciliationPreviewRow = { site_name: 'Gamma', status: null, errors: ['Missing business key'] }
const invalidReference: ReconciliationPreviewRow = {
  local_key_value: 'D',
  site_name: 'Delta',
  status: 'accepted',
  errors: ['The saved candidate is invalid'],
  candidates: [{ id: 'https://w3id.org/sead/id/site/109', name: 'Replacement', score: 90 }],
}
const curated: ReconciliationPreviewRow = {
  local_key_value: 'E',
  site_name: 'Epsilon',
  status: 'local-only',
  curated_values: { site_name: 'Curated' },
}
const rows = [withCandidates, plain, keyless, invalidReference, curated]

let drafts: ReviewDrafts
let pane: VueWrapper<any>

async function mountPane(
  index: number | null,
  options: {
    descriptor?: boolean
    canMatch?: boolean
    rows?: ReconciliationPreviewRow[]
    targetField?: string
    canRemoveSaved?: boolean
    removeDisabled?: boolean
    currentId?: unknown
  } = {}
) {
  const list = options.rows ?? rows
  const targetField = options.targetField ?? 'site_name'
  const Host = defineComponent({
    props: { index: { type: Number, default: null } },
    setup(hostProps) {
      drafts = useReviewDrafts({
        projectName: 'p',
        entityName: 'site',
        targetField,
        previewRows: () => list,
      })
      return () =>
        h(ReconciliationDecisionPane, {
          projectName: 'p',
          entityName: 'site',
          targetField,
          row: hostProps.index === null ? null : list[hostProps.index]!,
          rowIndex: hostProps.index,
          previewRows: list,
          entitySpec: {
            source: null,
            property_mappings: {},
            remote: { service_type: 'site' },
            auto_accept_threshold: 0.95,
            review_threshold: 0.7,
            mapping: [],
          },
          drafts,
          selectionDescriptor: options.descriptor === false ? null : { version: 1, typesPath: '/records' },
          matchEligibility:
            options.canMatch === false
              ? { status: 'unsupported', canMatch: false, message: 'Type is not supported.' }
              : { status: 'supported', canMatch: true, message: null },
          canGoNext: true,
          canRemoveSaved: options.canRemoveSaved,
          currentId:
            options.currentId === undefined
              ? null
              : { id: options.currentId, source: { label: 'Normalized', description: '', icon: '' } },
          removeDisabled: options.removeDisabled,
          onDecide: (apply: () => void) => apply(),
        })
    },
  })
  const host = mount(Host, { props: { index: index as number }, global: { plugins: [vuetify] } })
  await flushPromises()
  pane = host.findComponent(ReconciliationDecisionPane)
  return host
}

function byId(id: string) {
  return pane.find(`[data-testid="${id}"]`)
}

async function click(id: string) {
  await byId(id).trigger('click')
  await flushPromises()
}

function disabled(id: string): boolean {
  const element = byId(id)
  return element.attributes('disabled') !== undefined || element.classes().includes('v-tab--disabled')
}

function candidateRows() {
  return byId('pane-candidates').findAll('[data-testid^="result-"]')
}

async function openMore() {
  await click('pane-more')
  await settleOverlay()
}

async function chooseMore(testId: string) {
  await openMore()
  dialog(testId)!.click()
  await settleOverlay()
}

function activeTab(): string {
  return ['info', 'candidates', 'search', 'browse'].find(
    (name) => byId(`pane-tab-${name}`).attributes('aria-selected') === 'true'
  )!
}

function dialog(testId: string): HTMLElement | null {
  return document.body.querySelector<HTMLElement>(`[data-testid="${testId}"]`)
}

async function settleOverlay() {
  await flushPromises()
  await new Promise((resolve) => setTimeout(resolve, 80))
  await nextTick()
}

async function type(testId: string, value: string) {
  const input = pane.find(`[data-testid="${testId}"] input`)
  await input.setValue(value)
  await input.trigger('keydown', { key: 'Enter' })
  await flushPromises()
}

describe('ReconciliationDecisionPane', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    document.querySelectorAll('.v-overlay-container').forEach((element) => element.remove())
    store.loadSelectionCapabilities.mockImplementation(async () => capabilities())
    store.searchSelection.mockImplementation(async () => ({ mode: 'ranked', items: [record] }))
    store.browseSelection.mockImplementation(async () => ({ items: [record], completeness: 'complete' }))
    store.suggestEntities.mockImplementation(async () => [suggestion])
    store.loadRecordDetails.mockImplementation(async (_p: string, _e: string, _t: string, id: number) => details(id))
  })

  it('asks for a row when none is active', async () => {
    await mountPane(null)

    expect(byId('pane-no-row').exists()).toBe(true)
  })

  it('opens Candidates for a row with candidates and Search for one without', async () => {
    const host = await mountPane(0)
    expect(activeTab()).toBe('candidates')
    expect(byId('pane-tab-candidates').text()).toBe('Candidates (3)')
    await click('pane-tab-info')
    expect(byId('info-saved-notes').text()).toContain('earlier note')

    await host.setProps({ index: 1 })
    await flushPromises()
    expect(activeTab()).toBe('search')
  })

  it('lists candidates in the record grid and accepts the selected one', async () => {
    await mountPane(0)
    const grid = pane.findComponent({ name: 'SelectionBrowseGrid' })

    expect(byId('pane-candidates').find('[data-testid="grid-columns"]').text()).toBe('Name|Description|ID|Score')
    expect(grid.props('scoreBands')).toEqual({ review: 70, high: 95 })
    expect(grid.props('items').map((item: SelectionRecord) => [item.name, item.target_id, item.score])).toEqual([
      ['Weak', 101, 40],
      ['Strong', 102, 97],
      ['Odd', null, null],
    ])
    expect(disabled('pane-accept')).toBe(true)

    await candidateRows()[1]!.trigger('click')
    expect(grid.props('selectedId')).toBe('https://w3id.org/sead/id/site/102')
    await click('pane-accept')

    expect(drafts.decisions.value.A).toMatchObject({ status: 'accepted', target_id: 102, name: 'Strong' })
    await click('pane-tab-info')
    expect(byId('info-unsaved').text()).toContain('Accept Strong (102)')
    expect(document.body.querySelector('.v-overlay--active')).toBeNull()
  })

  it('shows translated terms and the score source for each candidate after remounting', async () => {
    const translated: ReconciliationPreviewRow = {
      local_key_value: 'A',
      site_name: 'härd',
      reconciliation_metadata: {
        translation: { source_language: 'sv', target_language: 'en', terms: ['hearth', 'fireplace'] },
      },
      candidates: [
        { id: 'site/101', name: 'Hearth', score: 85, matched_term: 'hearth', match: false },
        { id: 'site/102', name: 'Original', score: 40 },
      ],
    }
    const host = await mountPane(0, { rows: [translated] })
    expect(byId('pane-translation').text()).toContain('Search terms (sv to en): hearth, fireplace')
    expect(byId('grid-columns').text()).toBe('Name|Description|ID|Score from|Score')
    const grid = pane.findComponent({ name: 'SelectionBrowseGrid' })
    const items = grid.props('items') as SelectionRecord[]
    const columns = grid.findComponent({ name: 'AgGridVue' }).props('columnDefs')
    const scoreFrom = columns.find((column: { headerName: string }) => column.headerName === 'Score from')
    expect(items.map((item) => scoreFrom.valueGetter({ data: item }))).toEqual(['hearth', 'Original label'])
    host.unmount()

    await mountPane(0, { rows: [structuredClone(translated)] })
    expect(byId('pane-translation').text()).toContain('hearth, fireplace')
    expect(pane.findComponent({ name: 'SelectionBrowseGrid' }).props('items')[0].fields.score_from).toBe('hearth')
  })

  it('keeps source columns named translation or reconciliation_metadata separate from search details', async () => {
    const sourceOnly = {
      local_key_value: 'A',
      translation: 'source translation',
      candidates: [],
    }
    const first = await mountPane(0, { rows: [sourceOnly], targetField: 'translation' })
    expect(byId('pane-label').text()).toBe('source translation')
    expect(byId('pane-translation').exists()).toBe(false)
    first.unmount()

    const sourceRow = {
      local_key_value: 'A',
      translation: 'source translation',
      reconciliation_metadata: { source_value: 'source label' },
      candidates: [],
    }
    await mountPane(0, { rows: [sourceRow], targetField: 'reconciliation_metadata' })

    expect(byId('pane-label').text()).toBe('source label')
    expect(byId('pane-translation').exists()).toBe(false)
    await click('pane-tab-info')
    expect(byId('info-compare').text()).toContain('source translation')
    expect(byId('info-compare').text()).toContain('source label')
  })

  it('reports malformed translation metadata instead of failing to render', async () => {
    const row = JSON.parse(
      '{"local_key_value":"A","site_name":"härd","reconciliation_metadata":{"translation":{"source_language":"sv","target_language":"en","terms":"hearth"}}}'
    )
    await mountPane(0, { rows: [row] })

    expect(byId('pane-invalid-translation').text()).toContain('translation details are invalid')
    expect(byId('pane-translation').exists()).toBe(false)
  })

  it('shows translated terms for an empty search and an omission error without stale candidates', async () => {
    const empty: ReconciliationPreviewRow = {
      local_key_value: 'A',
      site_name: 'grop',
      candidates: [],
      reconciliation_metadata: { translation: { source_language: 'sv', target_language: 'en', terms: ['pit'] } },
    }
    const omitted: ReconciliationPreviewRow = {
      local_key_value: 'B',
      site_name: 'unknown',
      candidates: [],
      errors: ['Matching service omitted query result'],
    }
    const host = await mountPane(0, { rows: [empty, omitted, withCandidates] })
    expect(byId('pane-translation').text()).toContain('Search terms (sv to en): pit')
    await click('pane-tab-candidates')
    expect(byId('pane-no-candidates').exists()).toBe(true)
    await host.setProps({ index: 1 })
    await flushPromises()
    expect(byId('pane-row-errors').text()).toContain('Matching service omitted query result')
    expect(byId('pane-translation').exists()).toBe(false)
    expect(byId('pane-candidates').exists()).toBe(false)
    await host.setProps({ index: 2 })
    await flushPromises()
    expect(byId('pane-translation').exists()).toBe(false)
    expect(byId('grid-columns').text()).toBe('Name|Description|ID|Score')
  })

  it('stages nothing for a candidate ID without a number', async () => {
    await mountPane(0)

    await candidateRows()[2]!.trigger('click')
    await click('pane-accept')

    expect(byId('pane-error').text()).toContain('urn:no-number')
    expect(drafts.unsavedCount.value).toBe(0)
  })

  it('offers Find Candidates and a search for the label when there are none', async () => {
    await mountPane(1)
    await click('pane-tab-candidates')

    expect(byId('pane-no-candidates').text()).toContain('No cached candidates.')
    await click('pane-find-candidates')
    expect(pane.emitted('find-candidates')).toHaveLength(1)

    await click('pane-search-label')
    expect(activeTab()).toBe('search')
    expect(store.searchSelection).toHaveBeenCalledWith('p', 'site', 'site_name', { query: 'Beta', limit: 25 })
  })

  it('disables Find Candidates and says why when matching is blocked', async () => {
    await mountPane(1, { canMatch: false })
    await click('pane-tab-candidates')

    expect(disabled('pane-find-candidates')).toBe(true)
    expect(byId('pane-find-blocked').text()).toBe('Type is not supported.')
  })

  it('accepts a record from Search and from Browse', async () => {
    const host = await mountPane(1)
    await type('workspace-search-input', 'iron')
    await click('result-201')
    await click('pane-accept')
    expect(drafts.decisions.value.B).toMatchObject({ status: 'accepted', target_id: 201, id: 'record/201' })

    await host.setProps({ index: 0 })
    await flushPromises()
    await click('pane-tab-browse')
    await click('result-201')
    await click('pane-accept')
    expect(drafts.decisions.value.A).toMatchObject({ status: 'accepted', target_id: 201 })
  })

  it('clears the selection when the tab changes', async () => {
    await mountPane(0)
    await candidateRows()[0]!.trigger('click')

    await click('pane-tab-search')
    await click('pane-tab-candidates')

    expect(disabled('pane-accept')).toBe(true)
  })

  it.each([
    ['no selection descriptor', { descriptor: false }, () => {}, 'does not advertise record selection'],
    [
      'capability loading fails',
      {},
      () => store.loadSelectionCapabilities.mockRejectedValue(new Error('service down')),
      'service down',
    ],
    [
      'a type without search or browse',
      {},
      () =>
        store.loadSelectionCapabilities.mockResolvedValue(
          capabilities({ search_supported: false, identifier_search_supported: false, browse_supported: false })
        ),
      'does not support record search',
    ],
  ])('uses suggestions and disables Browse with %s', async (_name, options, arrange, reason) => {
    arrange()
    await mountPane(1, options)

    expect(disabled('pane-tab-browse')).toBe(true)
    expect(byId('pane-tab-unavailable').attributes('aria-label')).toContain(reason)
    expect(byId('pane-suggest-note').text()).toContain(reason)

    await type('pane-suggest-input', 'b')
    expect(store.suggestEntities).not.toHaveBeenCalled()

    await type('pane-suggest-input', 'bet')
    await click('result-105')
    await click('pane-accept')
    expect(drafts.decisions.value.B).toMatchObject({ status: 'accepted', target_id: 105, id: suggestion.id })
  })

  it('shows a failed suggestions request', async () => {
    store.suggestEntities.mockRejectedValue({ response: { data: { detail: 'Not eligible' } } })
    await mountPane(1, { descriptor: false })

    await type('pane-suggest-input', 'beta')

    expect(byId('pane-suggest-error').text()).toContain('Not eligible')
  })

  it('opens Browse and disables Search for a browse-only type', async () => {
    store.loadSelectionCapabilities.mockResolvedValue(
      capabilities({ search_supported: false, identifier_search_supported: false })
    )
    await mountPane(1)

    expect(activeTab()).toBe('browse')
    expect(disabled('pane-tab-search')).toBe(true)
    expect(disabled('pane-tab-browse')).toBe(false)
    expect(byId('pane-tab-unavailable').attributes('aria-label')).toContain('Search is unavailable')
  })

  it('stages Reject, New with notes, and clears a staged decision', async () => {
    await mountPane(0)

    await click('pane-reject')
    expect(drafts.decisions.value.A).toEqual({ status: 'rejected' })
    await click('pane-tab-info')
    expect(byId('info-unsaved').text()).toContain('Reject')

    await click('pane-clear-staged')
    expect(drafts.decisions.value.A).toBeUndefined()

    await click('pane-new')
    pane.findComponent(NewDecisionCurationDialog).vm.$emit('save', { curated_values: {}, notes: 'why' })
    await flushPromises()
    expect(drafts.decisions.value.A).toMatchObject({ status: 'local-only' })
    expect(drafts.rowDrafts.value.A!.notes).toBe('why')
    expect(byId('pane-new').text()).toBe('Edit New values')
  })

  it('moves without staging on Skip', async () => {
    await mountPane(0)

    await click('pane-skip')

    expect(pane.emitted('next')).toHaveLength(1)
    expect(drafts.unsavedCount.value).toBe(0)
  })

  it('confirms before replacing saved curated New values, and Cancel keeps them', async () => {
    await mountPane(4)
    await click('pane-tab-info')
    expect(byId('info-edited-heading').exists()).toBe(true)
    expect(byId('info-compare').text()).toContain('Curated')

    await click('pane-reject')
    await settleOverlay()
    expect(dialog('pane-discard-curation')!.textContent).toContain('site_name: Curated')
    dialog('pane-discard-cancel')!.click()
    await settleOverlay()
    expect(drafts.unsavedCount.value).toBe(0)

    await click('pane-reject')
    await settleOverlay()
    dialog('pane-discard-confirm')!.click()
    await settleOverlay()
    expect(drafts.decisions.value.E).toMatchObject({ status: 'rejected' })
  })

  it('confirms before clearing staged curated New values', async () => {
    await mountPane(1)
    drafts.stageNew('B', { site_name: 'Typed' }, null)
    await flushPromises()

    await click('pane-clear-staged')
    await settleOverlay()
    dialog('pane-discard-cancel')!.click()
    await settleOverlay()
    expect(drafts.decisions.value.B).toMatchObject({ curated_values: { site_name: 'Typed' } })

    await click('pane-clear-staged')
    await settleOverlay()
    dialog('pane-discard-confirm')!.click()
    await settleOverlay()
    expect(drafts.decisions.value.B).toBeUndefined()
  })

  it('disables decisions and notes for a row without a key', async () => {
    await mountPane(2)

    for (const id of ['pane-accept', 'pane-new', 'pane-reject', 'pane-more']) expect(disabled(id)).toBe(true)
    expect(pane.find('[data-testid="pane-notes"] textarea').attributes('disabled')).toBeDefined()
    expect(byId('pane-keyless').text()).toContain('no business key')
  })

  it('lets an accepted row with an invalid saved reference be accepted again', async () => {
    await mountPane(3)
    expect(byId('pane-row-errors').text()).toContain('The saved candidate is invalid')

    await click('pane-tab-candidates')
    await candidateRows()[0]!.trigger('click')
    await click('pane-accept')

    expect(drafts.decisions.value.D).toMatchObject({ status: 'accepted', target_id: 109 })
    await chooseMore('pane-manual-link')
    expect(pane.emitted('manual-link')?.[0]?.[0]).toEqual(invalidReference)
  })

  it('keeps Manual link and the removal of saved data in the More menu', async () => {
    await mountPane(0, { canRemoveSaved: true })
    expect(byId('pane-manual-link').exists()).toBe(false)
    expect(byId('pane-clear-staged').exists()).toBe(false)

    await openMore()
    expect(dialog('pane-manual-link')!.textContent).toContain('Manual link')
    expect(dialog('pane-remove-saved')!.textContent).toContain('Remove saved data…')
    dialog('pane-remove-saved')!.click()
    await settleOverlay()

    expect(pane.emitted('remove-saved-entry')?.[0]?.[0]).toEqual(withCandidates)
  })

  it('offers no removal for a row without saved data, and disables it while loading', async () => {
    await mountPane(0)
    await openMore()
    expect(dialog('pane-remove-saved')).toBeNull()

    document.querySelectorAll('.v-overlay-container').forEach((element) => element.remove())
    await mountPane(0, { canRemoveSaved: true, removeDisabled: true })
    await openMore()
    expect(dialog('pane-remove-saved')!.classList).toContain('v-list-item--disabled')
  })

  it('shows Clear staged only when there is a staged decision', async () => {
    await mountPane(0)
    expect(byId('pane-clear-staged').exists()).toBe(false)

    await click('pane-reject')

    expect(byId('pane-clear-staged').exists()).toBe(true)
  })

  describe('record Search and Browse', () => {
    const grid = '[data-testid="workspace-search-results"] [data-testid="grid-stub"]'
    const indicator = '[data-testid="workspace-search-loading"]'
    const displayFields: SelectionCapabilities['type']['display_fields'] = [
      { name: 'name', source: 'record', label: 'Name', value_type: 'string', display: true },
      { name: 'target_id', source: 'record', label: 'ID', value_type: 'integer', display: true },
    ]

    function found(targetId: number, name: string): SelectionRecord {
      return { id: `record/${targetId}`, target_id: targetId, type: 'site', name, fields: {}, score: null }
    }

    function searchInput() {
      return pane.find('[data-testid="workspace-search-input"] input')
    }

    /** Open the pane on a row without candidates, so that Search is the open tab. */
    async function mountSearch() {
      store.searchSelection.mockImplementation(async () => ({ mode: 'ranked', items: [found(101, 'Bronze Age')] }))
      return mountPane(1)
    }

    it('starts notes at one line and keeps multiline notes in Search and Browse', async () => {
      await mountSearch()

      const notes = pane.findComponent({ name: 'VTextarea' })
      const textarea = pane.find('[data-testid="pane-notes"] textarea')
      expect(textarea.attributes('rows')).toBe('1')
      expect(notes.props('autoGrow')).toBe(true)
      expect(notes.props('maxRows')).toBe('3')

      const note = 'First line\nSecond line'
      await textarea.setValue(note)
      expect(drafts.rowDrafts.value.B?.notes).toBe(note)

      await click('pane-tab-browse')
      expect(pane.get<HTMLTextAreaElement>('[data-testid="pane-notes"] textarea').element.value).toBe(note)
    })

    async function search(query: string) {
      await type('workspace-search-input', query)
    }

    async function searchAndSelect(query = 'bronze') {
      await search(query)
      await click('result-101')
    }

    function resultIds(): string[] {
      return pane
        .findAll('[data-testid="workspace-browse-results"] [data-testid^="result-"]')
        .map((item) => item.attributes('data-testid')!)
    }

    it('explains an unsupported Browse mode, and explains nothing when both modes are supported', async () => {
      await mountPane(1)
      expect(byId('pane-tab-unavailable').exists()).toBe(false)

      store.loadSelectionCapabilities.mockResolvedValue(capabilities({ browse_supported: false }))
      await mountPane(1)
      expect(byId('pane-tab-unavailable').attributes('aria-label')).toContain('Browse is unavailable')
      expect(disabled('pane-tab-browse')).toBe(true)
    })

    it('shows search results in a grid with the service columns and a score', async () => {
      store.loadSelectionCapabilities.mockResolvedValue(capabilities({ display_fields: displayFields }))
      await mountSearch()
      await searchAndSelect()

      expect(byId('workspace-search-results').get('[data-testid="grid-columns"]').text()).toBe('Name|ID|Score')
    })

    it('sends no second request for Alt+Enter in the search field, and accepts the selected result', async () => {
      await mountSearch()
      await searchAndSelect()

      await searchInput().trigger('keydown', { key: 'Enter', altKey: true })
      await flushPromises()
      expect(store.searchSelection).toHaveBeenCalledTimes(1)
      expect(drafts.unsavedCount.value).toBe(0)

      // The view calls this for Alt+Enter outside a text field.
      ;(pane.vm as unknown as { accept: () => void }).accept()
      expect(drafts.decisions.value.B).toMatchObject({ status: 'accepted', target_id: 101 })
    })

    it('stages nothing from composition input or a bare letter', async () => {
      await mountSearch()
      await searchAndSelect()

      await searchInput().trigger('keydown', { key: 'Enter', altKey: true, isComposing: true })
      await pane.trigger('keydown', { key: 'n' })

      expect(drafts.unsavedCount.value).toBe(0)
    })

    it('debounces typeahead and submits immediately on Enter without a duplicate request', async () => {
      await mountSearch()

      vi.useFakeTimers()
      try {
        await searchInput().setValue('bro')
        await vi.advanceTimersByTimeAsync(299)
        expect(store.searchSelection).not.toHaveBeenCalled()

        await vi.advanceTimersByTimeAsync(1)
        expect(store.searchSelection).toHaveBeenCalledTimes(1)

        await searchInput().setValue('bronze')
        await searchInput().trigger('keydown', { key: 'Enter' })
        await vi.advanceTimersByTimeAsync(400)
        expect(store.searchSelection).toHaveBeenCalledTimes(2)
      } finally {
        vi.useRealTimers()
      }
    })

    it('shows the results grid before the first search, without a status notice', async () => {
      await mountSearch()

      expect(pane.find(grid).exists()).toBe(true)
      expect(pane.find(indicator).exists()).toBe(false)
      expect(pane.text()).not.toContain('Search is not running yet')
    })

    it('keeps the earlier rows, unselectable, with an indicator while the query changes', async () => {
      await mountSearch()
      await searchAndSelect()

      await searchInput().setValue('bronzes')

      expect(pane.find(grid).exists()).toBe(true)
      expect(pane.get(indicator).text()).toContain('Searching')
      await click('result-101')
      expect(disabled('pane-accept')).toBe(true)
    })

    it('removes the earlier rows when the new search matches nothing or fails', async () => {
      await mountSearch()
      await search('bronze')

      store.searchSelection.mockResolvedValueOnce({ mode: 'ranked', items: [] })
      await search('zzz')
      expect(pane.find(grid).exists()).toBe(true)
      expect(byId('result-101').exists()).toBe(false)
      expect(byId('workspace-search-empty').text()).toContain('No targets matched')

      await search('bronze')
      store.searchSelection.mockRejectedValueOnce(new Error('boom'))
      await search('bronz')
      expect(pane.find(grid).exists()).toBe(true)
      expect(byId('result-101').exists()).toBe(false)
      expect(byId('workspace-search-error').text()).toContain('boom')
    })

    it('empties the grid when the query is cleared', async () => {
      await mountSearch()
      await search('bronze')

      await searchInput().setValue('')

      expect(pane.find(grid).exists()).toBe(true)
      expect(byId('result-101').exists()).toBe(false)
      expect(pane.find(indicator).exists()).toBe(false)
    })

    it.each(['row', 'tab'])('restarts a pending search without earlier rows after a %s change', async (change) => {
      const host = await mountSearch()
      await search('bronze')
      store.searchSelection.mockImplementationOnce(() => new Promise<SelectionSearchResult>(() => {}))
      await search('iron')
      store.searchSelection.mockResolvedValueOnce({ mode: 'ranked', items: [found(202, 'Iron Age')] })

      if (change === 'row') {
        // The keyless row has no candidates either, so it also opens on Search.
        await host.setProps({ index: 2 })
        await flushPromises()
      } else {
        await click('pane-tab-browse')
        await click('pane-tab-search')
      }

      expect(byId('result-101').exists()).toBe(false)
      expect(byId('result-202').exists()).toBe(true)
      expect(pane.find(indicator).exists()).toBe(false)
    })

    it('discards a stale success and a stale failure from an earlier request', async () => {
      await mountSearch()

      let resolveFirst: ((value: SelectionSearchResult) => void) | undefined
      store.searchSelection
        .mockImplementationOnce(() => new Promise<SelectionSearchResult>((resolve) => (resolveFirst = resolve)))
        .mockImplementationOnce(async () => ({ mode: 'ranked', items: [found(202, 'Iron Age')] }))
      await search('bron')
      await search('bronze')

      expect(byId('result-202').exists()).toBe(true)
      resolveFirst?.({ mode: 'ranked', items: [found(101, 'Bronze Age')] })
      await flushPromises()
      expect(byId('result-202').exists()).toBe(true)
      expect(byId('result-101').exists()).toBe(false)

      // A late failure must not replace current results either.
      let rejectFirst: ((reason: unknown) => void) | undefined
      store.searchSelection
        .mockImplementationOnce(() => new Promise<SelectionSearchResult>((_resolve, reject) => (rejectFirst = reject)))
        .mockImplementationOnce(async () => ({ mode: 'ranked', items: [found(303, 'Medieval')] }))
      await search('m')
      await search('me')
      rejectFirst?.(new Error('late failure'))
      await flushPromises()

      expect(byId('workspace-search-error').exists()).toBe(false)
      expect(byId('result-303').exists()).toBe(true)
    })

    it('shows the validation message for malformed ids and distinguishes unknown ids', async () => {
      await mountSearch()
      store.searchSelection.mockRejectedValueOnce(
        Object.assign(new Error('Request failed with status code 400'), {
          response: {
            data: { detail: { error_code: 'RECORD_SELECTION_INVALID_INPUT', message: 'Enter a whole number.' } },
          },
        })
      )
      await search('id: abc')

      expect(byId('workspace-search-invalid').text()).toContain('Enter a whole number.')
      expect(byId('workspace-search-invalid').text()).not.toContain('Request failed with status code 400')
      expect(byId('workspace-search-error').exists()).toBe(false)
      expect(pane.find('[data-testid^="result-"]').exists()).toBe(false)

      store.searchSelection.mockResolvedValueOnce({ mode: 'exact', items: [] })
      await search('id: 987654')

      expect(byId('workspace-search-empty').exists()).toBe(true)
      // A miss never stages a New decision on its own.
      expect(drafts.unsavedCount.value).toBe(0)
    })

    it('filters and sorts the complete browse list locally with literal characters', async () => {
      store.browseSelection.mockResolvedValueOnce({
        completeness: 'complete',
        items: [found(3, '100% Bronze'), found(1, 'Iron_Age'), found(2, 'Iron_Age'), found(4, 'Late Bronze')],
      })
      await mountPane(1)
      await click('pane-tab-browse')

      expect(store.browseSelection).toHaveBeenCalledTimes(1)
      // Label ascending, numeric target ID as the tie-breaker.
      expect(resultIds()).toEqual(['result-3', 'result-1', 'result-2', 'result-4'])

      const filter = pane.find('[data-testid="workspace-browse-filter"] input')
      await filter.setValue('%')
      await nextTick()
      expect(byId('workspace-browse-results').text()).toContain('100% Bronze')
      expect(byId('workspace-browse-results').text()).not.toContain('Late Bronze')

      await filter.setValue('_')
      await nextTick()
      expect(resultIds()).toHaveLength(2)

      await filter.setValue('')
      await nextTick()
      expect(byId('workspace-browse-summary').text()).toContain('4 of 4')
    })

    it('clears a selected record when it is hidden by the active browse filter', async () => {
      store.browseSelection.mockResolvedValueOnce({
        completeness: 'complete',
        items: [found(101, 'Bronze Age'), found(102, 'Iron Age')],
      })
      await mountSearch()
      const browseFilter = () => pane.find('[data-testid="workspace-browse-filter"] input')

      await click('pane-tab-browse')
      await browseFilter().setValue('Iron')
      await nextTick()

      await click('pane-tab-search')
      await searchAndSelect()
      expect(disabled('pane-accept')).toBe(false)

      await click('pane-tab-browse')
      expect(disabled('pane-accept')).toBe(true)

      await click('result-102')
      expect(disabled('pane-accept')).toBe(false)

      await browseFilter().setValue('Bronze')
      await nextTick()
      expect(disabled('pane-accept')).toBe(true)
    })

    it('reports a too-large browse list without showing partial items', async () => {
      store.browseSelection.mockRejectedValueOnce({
        response: { data: { detail: { error_code: 'RECORD_SELECTION_TOO_LARGE', message: 'too large' } } },
      })
      await mountPane(1)
      await click('pane-tab-browse')

      expect(byId('workspace-browse-too-large').exists()).toBe(true)
      expect(byId('workspace-browse-results').exists()).toBe(false)
    })

    it('shows browse columns in the order the service declares them', async () => {
      store.loadSelectionCapabilities.mockResolvedValue(
        capabilities({
          display_fields: [
            ...displayFields,
            { name: 'description', source: 'record', label: 'Description', value_type: 'string', display: true },
            { name: 'internal_note', source: 'fields', label: 'Internal note', value_type: 'string', display: false },
          ],
        })
      )
      store.browseSelection.mockResolvedValueOnce({
        completeness: 'complete',
        items: [{ ...found(7, 'Bronze Age'), description: 'A period' }],
      })
      await mountPane(1)
      await click('pane-tab-browse')

      expect(byId('workspace-browse-results').get('[data-testid="grid-columns"]').text()).toBe('Name|ID|Description')
      const gridProps = pane
        .findComponent({ name: 'SelectionBrowseGrid' })
        .findComponent({ name: 'AgGridVue' })
        .props() as { columnDefs: { colId: string }[]; rowData: SelectionRecord[] }
      expect(gridProps.columnDefs.map((column) => column.colId)).toEqual(['name', 'target_id', 'description'])
      // The grid follows the local sort, so the row it renders is the record it was given.
      expect(gridProps.rowData.map((item) => item.target_id)).toEqual([7])
    })
  })
})

describe('ReconciliationDecisionPane groups', () => {
  const grouped: ReconciliationPreviewRow[] = [
    { local_key_value: 'P', site_name: 'Parent', status: 'accepted', target_id: 4, group_child_keys: ['C', 'gone'] },
    {
      local_key_value: 'C',
      site_name: 'Child',
      status: null,
      parent_key: 'P',
      candidates: [{ id: 'https://w3id.org/sead/id/site/102', name: 'Strong', score: 97 }],
    },
    { local_key_value: 'F', site_name: 'Free', status: null },
  ]

  beforeEach(() => {
    vi.clearAllMocks()
    document.querySelectorAll('.v-overlay-container').forEach((element) => element.remove())
    store.loadSelectionCapabilities.mockImplementation(async () => capabilities())
    store.searchSelection.mockImplementation(async () => ({ mode: 'ranked', items: [record] }))
  })

  it('turns decisions off for a child and stages its ungroup', async () => {
    await mountPane(1, { rows: grouped })
    expect(byId('pane-grouped').text()).toContain('Grouped under Parent')
    expect(byId('pane-grouped').text()).toContain('Accepted')

    await click('pane-tab-candidates')
    await candidateRows()[0]!.trigger('click')
    for (const id of ['pane-accept', 'pane-new', 'pane-reject']) expect(disabled(id)).toBe(true)
    expect(byId('pane-notes').find('textarea').attributes('disabled')).toBeDefined()

    // The keyboard shortcuts call these, and they do nothing on a child.
    pane.vm.accept()
    pane.vm.openNew()
    await flushPromises()
    expect(drafts.unsavedCount.value).toBe(0)
    expect(pane.findComponent(NewDecisionCurationDialog).props('modelValue')).toBe(false)

    await click('pane-ungroup')
    expect(drafts.decisions.value.C).toEqual({ status: 'ungrouped', parent_key: 'P' })
    expect(byId('pane-ungroup-staged').text()).toContain('Save before deciding this row')

    await click('pane-clear-staged')
    expect(drafts.unsavedCount.value).toBe(0)
  })

  it('clears a staged group of a row', async () => {
    await mountPane(2, { rows: grouped })
    drafts.stageGrouped(['F'], 'P')
    await flushPromises()

    await click('pane-tab-info')
    expect(byId('info-unsaved').text()).toContain('Group under Parent')
    expect(byId('pane-ungroup').exists()).toBe(false)
    expect(disabled('pane-new')).toBe(true)

    await click('pane-clear-staged')
    expect(byId('pane-grouped').exists()).toBe(false)
    expect(disabled('pane-new')).toBe(false)
  })

  it('lists the children of a parent, including a missing one, and keeps Reject off', async () => {
    await mountPane(0, { rows: grouped })
    const children = pane.findAll('[data-testid="pane-child"]')

    expect(children.map((child) => child.text())).toEqual([
      expect.stringContaining('C · Child'),
      expect.stringContaining('gone · not in the source rows'),
    ])
    expect(disabled('pane-reject')).toBe(true)
    expect(disabled('pane-new')).toBe(false)

    await children[1]!.find('[data-testid="pane-ungroup-child"]').trigger('click')
    await flushPromises()

    expect(drafts.decisions.value.gone).toEqual({ status: 'ungrouped', parent_key: 'P' })
    expect(pane.findAll('[data-testid="pane-ungroup-child"]')).toHaveLength(1)
    expect(disabled('pane-reject')).toBe(true)
  })
})

describe('ReconciliationDecisionPane Info tab', () => {
  const saved: ReconciliationPreviewRow = {
    ...withCandidates,
    local_key_value: 'S',
    status: 'accepted',
    target_id: 301,
  }
  const list = [withCandidates, plain, saved, { ...plain, local_key_value: 'P2', site_name: 'Pi' }]

  beforeEach(() => {
    vi.clearAllMocks()
    document.querySelectorAll('.v-overlay-container').forEach((element) => element.remove())
    store.loadSelectionCapabilities.mockImplementation(async () => capabilities())
    store.searchSelection.mockImplementation(async () => ({ mode: 'ranked', items: [record] }))
    store.browseSelection.mockImplementation(async () => ({ items: [record], completeness: 'complete' }))
    store.suggestEntities.mockImplementation(async () => [suggestion])
    store.loadRecordDetails.mockImplementation(async (_p: string, _e: string, _t: string, id: number) => details(id))
  })

  it('is the first tab without changing the default, and a new row opens its own default', async () => {
    const host = await mountPane(0, { rows: list })
    const tabs = pane.findAll('[data-testid^="pane-tab-"]').map((tab) => tab.attributes('data-testid'))

    expect(tabs).toEqual(['pane-tab-info', 'pane-tab-candidates', 'pane-tab-search', 'pane-tab-browse'])
    expect(activeTab()).toBe('candidates')

    await candidateRows()[1]!.trigger('click')
    await click('pane-tab-info')
    await host.setProps({ index: 2 })
    await flushPromises()

    expect(activeTab()).toBe('info')
    await host.setProps({ index: 0 })
    await flushPromises()

    expect(activeTab()).toBe('candidates')
    expect(store.loadRecordDetails.mock.calls.filter((call: unknown[]) => call[3] === 102)).toHaveLength(1)
  })

  it('compares the selected candidate below the candidate table, and again on Info without a second request', async () => {
    await mountPane(0, { rows: list })
    expect(byId('pane-compare-hint').exists()).toBe(true)
    expect(store.loadRecordDetails).not.toHaveBeenCalled()

    await candidateRows()[1]!.trigger('click')
    await flushPromises()

    expect(store.loadRecordDetails).toHaveBeenCalledExactlyOnceWith('p', 'site', 'site_name', 102)
    expect(byId('pane-candidate-compare').find('[data-testid="info-heading"]').text()).toBe(
      'SEAD: Record 102 (102), selected candidate'
    )

    await click('pane-tab-info')

    expect(store.loadRecordDetails).toHaveBeenCalledTimes(1)
    expect(byId('info-heading').text()).toBe('SEAD: Record 102 (102), selected candidate')
  })

  it('opens on Info for a decided row, Candidates for a proposed row, and Search when there are none', async () => {
    const host = await mountPane(0, { rows })
    expect(activeTab()).toBe('candidates') // proposed, with candidates

    await host.setProps({ index: 4 })
    await flushPromises()
    expect(activeTab()).toBe('info') // saved New decision

    await host.setProps({ index: 3 })
    await flushPromises()
    expect(activeTab()).toBe('info') // saved accepted decision

    await host.setProps({ index: 1 })
    await flushPromises()
    expect(activeTab()).toBe('search') // no decision and no candidates
  })

  it('opens on Info for a row with a staged decision', async () => {
    const host = await mountPane(0, { rows })
    drafts.stageRejected('B')
    await host.setProps({ index: 1 })
    await flushPromises()

    expect(activeTab()).toBe('info')
  })

  it.each([
    ['a selection before the saved target', 2, true, null, '(102), selected candidate'],
    ['a staged accept before the saved target', 2, false, 'accept', '(201), staged target'],
    ['the saved target', 2, false, null, '(301), saved target'],
    ['the saved target when Reject is staged', 2, false, 'reject', '(301), saved target'],
    ['the active ID', 1, false, null, '(401), active ID'],
  ])('compares with %s', async (_name, index, select, staged, heading) => {
    await mountPane(index, { rows: list, currentId: 401 })
    if (select) {
      await click('pane-tab-candidates')
      await candidateRows()[1]!.trigger('click')
    }
    if (staged === 'accept') drafts.stageAccepted('S', record)
    if (staged === 'reject') drafts.stageRejected('S')

    await click('pane-tab-info')

    expect(byId('info-heading').text()).toContain(heading)
  })

  it('gives a reason instead of requesting a candidate without a numeric ID', async () => {
    await mountPane(0, { rows: list })
    await candidateRows()[2]!.trigger('click')
    await click('pane-tab-info')

    expect(store.loadRecordDetails).not.toHaveBeenCalled()
    expect(byId('info-no-record').text()).toContain('urn:no-number')
  })

  it.each([
    ['abc', 'abc'],
    [-1, '-1'],
    [1.5, '1.5'],
  ])('gives a reason instead of requesting the active ID %j', async (currentId, reason) => {
    await mountPane(1, { rows: list, currentId })
    await click('pane-tab-info')

    expect(store.loadRecordDetails).not.toHaveBeenCalled()
    expect(byId('info-no-record').text()).toContain(reason)
  })

  it('requests the record of active ID 0', async () => {
    await mountPane(1, { rows: list, currentId: 0 })
    await click('pane-tab-info')

    expect(store.loadRecordDetails).toHaveBeenCalled()
    expect(vi.mocked(store.loadRecordDetails).mock.calls[0]).toContain(0)
  })

  it('shows no explanation when the row has no target ID at all', async () => {
    await mountPane(1, { rows: list, currentId: null })
    await click('pane-tab-info')

    expect(store.loadRecordDetails).not.toHaveBeenCalled()
    expect(pane.find('[data-testid="info-no-record"]').exists()).toBe(false)
  })

  it('accepts the selected candidate from Info', async () => {
    await mountPane(0, { rows: list })
    await candidateRows()[1]!.trigger('click')
    await click('pane-tab-info')
    await click('pane-accept')

    expect(drafts.decisions.value.A).toMatchObject({ status: 'accepted', target_id: 102 })
  })

  it.each([
    ['saved', 2],
    ['current', 1],
  ])('keeps Accept off with only a %s target', async (_name, index) => {
    await mountPane(index, { rows: list, currentId: 401 })
    await click('pane-tab-info')

    expect(disabled('pane-accept')).toBe(true)
  })

  it('keeps Accept off with only a staged target', async () => {
    await mountPane(1, { rows: list })
    drafts.stageAccepted('B', record)
    await click('pane-tab-info')

    expect(disabled('pane-accept')).toBe(true)
  })

  it('keeps a Search selection and its results across Info', async () => {
    await mountPane(1, { rows: list })
    await type('workspace-search-input', 'iron')
    await click('result-201')
    await click('pane-tab-info')
    expect(byId('info-heading').text()).toContain('(201), selected record')

    await click('pane-tab-search')

    expect(byId('result-201').exists()).toBe(true)
    expect(disabled('pane-accept')).toBe(false)
    expect(store.searchSelection).toHaveBeenCalledTimes(1)
    await click('pane-accept')
    expect(drafts.decisions.value.B).toMatchObject({ status: 'accepted', target_id: 201 })
  })

  it('keeps a Browse selection across Info', async () => {
    await mountPane(0, { rows: list })
    await click('pane-tab-browse')
    await click('result-201')
    await click('pane-tab-info')
    await click('pane-tab-browse')

    expect(disabled('pane-accept')).toBe(false)
    expect(store.browseSelection).toHaveBeenCalledTimes(1)
  })

  it('clears the selection when Info leads to another tab', async () => {
    await mountPane(0, { rows: list })
    await candidateRows()[0]!.trigger('click')
    await click('pane-tab-info')
    await click('pane-tab-search')
    await click('pane-tab-candidates')

    expect(disabled('pane-accept')).toBe(true)
  })

  it('still opens Search for a row without candidates after Info', async () => {
    const host = await mountPane(1, { rows: list })
    await click('pane-tab-info')
    await host.setProps({ index: 3 })
    await flushPromises()

    expect(activeTab()).toBe('search')
  })

  it('sends a pending search for the label while Info is open', async () => {
    let answer!: (value: SelectionCapabilities) => void
    store.loadSelectionCapabilities.mockImplementation(
      () => new Promise<SelectionCapabilities>((resolve) => (answer = resolve))
    )
    await mountPane(1, { rows: list })
    await click('pane-tab-candidates')
    await click('pane-search-label')
    await click('pane-tab-info')

    answer(capabilities())
    await flushPromises()

    expect(store.searchSelection).toHaveBeenCalledWith('p', 'site', 'site_name', { query: 'Beta', limit: 25 })
    expect(activeTab()).toBe('info')
  })

  it('stays on Info when the type turns out to be browse-only', async () => {
    let answer!: (value: SelectionCapabilities) => void
    store.loadSelectionCapabilities.mockImplementation(
      () => new Promise<SelectionCapabilities>((resolve) => (answer = resolve))
    )
    await mountPane(1, { rows: list })
    await click('pane-tab-info')

    answer(capabilities({ search_supported: false, identifier_search_supported: false }))
    await flushPromises()
    expect(activeTab()).toBe('info')

    await click('pane-tab-browse')
    expect(activeTab()).toBe('browse')
    expect(disabled('pane-tab-search')).toBe(true)
  })

  it('marks an unsaved decision in the header, which no longer shows the key', async () => {
    await mountPane(0, { rows: list })
    expect(byId('pane-status').exists()).toBe(false)
    expect(byId('pane-unsaved').exists()).toBe(false)

    await click('pane-reject')

    expect(byId('pane-unsaved').text()).toBe('Unsaved')
  })

  it.each([
    [0, 'Proposed'],
    [1, 'No decision'],
    [2, 'Accepted (301)'],
  ])('describes the saved decision of row %i, with no unsaved change', async (index, savedText) => {
    await mountPane(index, { rows: list })
    await click('pane-tab-info')

    expect(byId('info-saved').text()).toContain(savedText)
    expect(byId('info-unsaved').exists()).toBe(false)
  })

  it('shows a staged decision as an unsaved change beside the saved decision', async () => {
    await mountPane(1, { rows: list })
    drafts.stageRejected('B')
    await click('pane-tab-info')

    expect(byId('info-unsaved').text()).toBe('Unsaved change: Reject')
  })

  it('keeps deciding possible when the record cannot be loaded', async () => {
    store.loadRecordDetails.mockRejectedValue(new Error('no record values'))
    await mountPane(2, { rows: list })
    await click('pane-tab-info')

    expect(byId('info-error').text()).toContain('no record values')
    for (const button of ['pane-new', 'pane-reject', 'pane-skip']) expect(disabled(button)).toBe(false)
  })
})
