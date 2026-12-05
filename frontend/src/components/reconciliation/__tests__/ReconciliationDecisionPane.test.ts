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
} from '@/types/reconciliation'

vi.mock('ag-grid-vue3', () => ({
  AgGridVue: {
    name: 'AgGridVue',
    props: ['rowData'],
    emits: ['row-clicked', 'grid-ready'],
    template: `
      <div>
        <div v-for="row in rowData" :key="row.id" :data-testid="'result-' + row.target_id"
          @click="$emit('row-clicked', { data: row })">{{ row.name }}</div>
      </div>
    `,
  },
}))

const record: SelectionRecord = { id: 'record/201', target_id: 201, type: 'site', name: 'Iron Age', fields: {} }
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

async function mountPane(index: number | null, options: { descriptor?: boolean; canMatch?: boolean } = {}) {
  const Host = defineComponent({
    props: { index: { type: Number, default: null } },
    setup(hostProps) {
      drafts = useReviewDrafts({
        projectName: 'p',
        entityName: 'site',
        targetField: 'site_name',
        previewRows: () => rows,
      })
      return () =>
        h(ReconciliationDecisionPane, {
          projectName: 'p',
          entityName: 'site',
          targetField: 'site_name',
          row: hostProps.index === null ? null : rows[hostProps.index]!,
          rowIndex: hostProps.index,
          previewRows: rows,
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
          canGoPrevious: true,
          canGoNext: true,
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

function activeTab(): string {
  return ['candidates', 'search', 'browse'].find(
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
  })

  it('asks for a row when none is active', async () => {
    await mountPane(null)

    expect(byId('pane-no-row').exists()).toBe(true)
  })

  it('opens Candidates for a row with candidates and Search for one without', async () => {
    const host = await mountPane(0)
    expect(activeTab()).toBe('candidates')
    expect(byId('pane-tab-candidates').text()).toBe('Candidates (3)')
    expect(byId('pane-saved-notes').text()).toContain('earlier note')

    await host.setProps({ index: 1 })
    await flushPromises()
    expect(activeTab()).toBe('search')
  })

  it('lists candidates with name, description, score and ID, and accepts the selected one', async () => {
    await mountPane(0)
    const items = pane.findAll('[data-testid="pane-candidate"]')

    expect(items[0]!.text()).toContain('Weak')
    expect(items[0]!.text()).toContain('a description')
    expect(items[0]!.text()).toContain('40%')
    expect(items[0]!.text()).toContain('ID: 101')
    expect(items[0]!.find('.bg-error').exists()).toBe(true)
    expect(items[1]!.find('.bg-success').exists()).toBe(true)
    expect(disabled('pane-accept')).toBe(true)

    await items[1]!.trigger('click')
    await click('pane-accept')

    expect(drafts.decisions.value.A).toMatchObject({ status: 'accepted', target_id: 102, name: 'Strong' })
    expect(byId('pane-staged').text()).toContain('Staged Accept: Strong (102)')
    expect(document.body.querySelector('.v-overlay--active')).toBeNull()
  })

  it('stages nothing for a candidate ID without a number', async () => {
    await mountPane(0)

    await pane.findAll('[data-testid="pane-candidate"]')[2]!.trigger('click')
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
    await pane.findAll('[data-testid="pane-candidate"]')[0]!.trigger('click')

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
    expect(byId('pane-browse-unavailable').text()).toContain(reason)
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
    expect(byId('pane-mode-unavailable').text()).toContain('Search is unavailable')
  })

  it('stages Reject, New with notes, and clears a staged decision', async () => {
    await mountPane(0)

    await click('pane-reject')
    expect(drafts.decisions.value.A).toEqual({ status: 'rejected' })
    expect(byId('pane-staged').text()).toContain('Staged Reject')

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
    expect(byId('pane-curated-values').text()).toContain('site_name: Curated')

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

    for (const id of ['pane-accept', 'pane-new', 'pane-reject', 'pane-manual-link']) expect(disabled(id)).toBe(true)
    expect(pane.find('[data-testid="pane-notes"] textarea').attributes('disabled')).toBeDefined()
    expect(byId('pane-keyless').text()).toContain('no business key')
  })

  it('lets an accepted row with an invalid saved reference be accepted again', async () => {
    await mountPane(3)
    expect(byId('pane-row-errors').text()).toContain('The saved candidate is invalid')

    await pane.find('[data-testid="pane-candidate"]').trigger('click')
    await click('pane-accept')

    expect(drafts.decisions.value.D).toMatchObject({ status: 'accepted', target_id: 109 })
    await click('pane-manual-link')
    expect(pane.emitted('manual-link')?.[0]?.[0]).toEqual(invalidReference)
  })
})
