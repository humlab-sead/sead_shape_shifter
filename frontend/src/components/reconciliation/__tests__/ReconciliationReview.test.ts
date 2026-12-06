import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createVuetify } from 'vuetify'
import * as components from 'vuetify/components'
import * as directives from 'vuetify/directives'
import { defineComponent, h, nextTick } from 'vue'

import ReconciliationReview from '../ReconciliationReview.vue'
import ReconciliationDecisionPane from '../ReconciliationDecisionPane.vue'
import ReconciliationGrid from '../ReconciliationGrid.vue'
import NewDecisionCurationDialog from '../NewDecisionCurationDialog.vue'
import { useReconciliationStore } from '@/stores/reconciliation'
import type {
  CurationOptionsResponse,
  DecisionDraftRequest,
  MappingEntityResponse,
  ReconciliationPreviewRow,
} from '@/types/reconciliation'

const mocks = vi.hoisted(() => ({
  get: vi.fn(),
  saveDecisionBatch: vi.fn(),
  suggestEntities: vi.fn(async () => []),
}))

vi.mock('@/api/client', () => ({ apiClient: { get: mocks.get } }))
vi.mock('@/api/reconciliation', () => ({
  reconciliationSpecApi: {},
  reconciliationServiceApi: {
    saveDecisionBatch: mocks.saveDecisionBatch,
    suggestEntities: mocks.suggestEntities,
  },
}))

// Node's own localStorage hides jsdom's, so tests provide one.
const storage = new Map<string, string>()
vi.stubGlobal('localStorage', {
  getItem: (key: string) => storage.get(key) ?? null,
  setItem: (key: string, value: string) => void storage.set(key, value),
  removeItem: (key: string) => void storage.delete(key),
  clear: () => storage.clear(),
})

vi.stubGlobal(
  'ResizeObserver',
  class {
    observe() {}
    unobserve() {}
    disconnect() {}
  }
)

const vuetify = createVuetify({ components, directives })

function candidate(id: number, score: number) {
  return { id: `https://w3id.org/sead/id/site/${id}`, name: `Target ${id}`, score }
}

function previewRows(): ReconciliationPreviewRow[] {
  return [
    { local_key_value: 'A', site_name: 'Alpha', status: null, candidates: [candidate(1, 50)] },
    { local_key_value: 'B', site_name: 'Beta', status: null, candidates: [candidate(2, 90)] },
    { local_key_value: null, site_name: 'Keyless', status: null, errors: ['Missing business key'] },
    { local_key_value: 'C', site_name: 'Gamma', status: null, candidates: [candidate(3, 70)] },
  ]
}

let mounted: VueWrapper<any> | null = null

/** The real ag-Grid is used so sorting, filtering, selection and key handling are the library's own. */
async function mountReview(
  rows = previewRows(),
  curationOptions: CurationOptionsResponse | null = null,
  toolbarTarget: HTMLElement | null = null,
  paneToggleTarget: HTMLElement | null = null,
  mappingData: MappingEntityResponse | null = null
) {
  const store = useReconciliationStore()
  store.previewData = { p: { site: { site_name: rows } } }
  // As in the tab, the view gets the preview rows from the store, so a save updates them.
  const Host = defineComponent({
    setup: () => () =>
      h(ReconciliationReview, {
        projectName: 'p',
        entityName: 'site',
        targetField: 'site_name',
        previewRows: store.previewData.p!.site!.site_name!,
        mappingData,
        entitySpec: {
          source: null,
          property_mappings: {},
          remote: { service_type: 'site' },
          auto_accept_threshold: 0.95,
          review_threshold: 0.7,
          mapping: [],
        },
        curationOptions,
        toolbarTarget,
        paneToggleTarget,
        selectionDescriptor: null,
        matchEligibility: { status: 'supported', canMatch: true, message: null },
      }),
  })
  const wrapper = mount(Host, { attachTo: document.body, global: { plugins: [vuetify] } })
  mounted = wrapper
  await settle()
  return wrapper
}

/** ag-Grid renders and applies data on timers and animation frames. */
async function settle(delay = 60) {
  await flushPromises()
  await new Promise((resolve) => setTimeout(resolve, delay))
  await flushPromises()
  await nextTick()
}

function rowElement(id: string): HTMLElement | null {
  return document.body.querySelector<HTMLElement>(`.ag-center-cols-container .ag-row[row-id="${id}"]`)
}

function candidateCell(): HTMLElement {
  return document.body.querySelector<HTMLElement>('.decision-pane .ag-center-cols-container .ag-row .ag-cell')!
}

async function clickCandidate() {
  candidateCell().click()
  await settle()
}

async function clickRow(key: string) {
  rowElement(`key:${key}`)!.querySelector<HTMLElement>('.ag-cell')!.click()
  await settle()
}

function filterSelect(wrapper: VueWrapper<any>) {
  return wrapper.findComponent(ReconciliationGrid).findComponent({ name: 'VSelect' })
}

async function chooseFilter(wrapper: VueWrapper<any>, value: string) {
  filterSelect(wrapper).vm.$emit('update:modelValue', value)
  await settle()
}

function pane(wrapper: VueWrapper<any>) {
  return wrapper.findComponent(ReconciliationDecisionPane)
}

function activeLabel(wrapper: VueWrapper<any>): string | null {
  const label = pane(wrapper).find('[data-testid="pane-label"]')
  return label.exists() ? label.text() : null
}

async function press(key: string, target?: Element, change: KeyboardEventInit = {}) {
  const element = target ?? document.body.querySelector('[data-testid="reconciliation-review"]')!
  const event = new KeyboardEvent('keydown', { key, altKey: true, bubbles: true, cancelable: true, ...change })
  element.dispatchEvent(event)
  await settle()
  return event
}

async function click(wrapper: VueWrapper<any>, testId: string) {
  await wrapper.get(`[data-testid="${testId}"]`).trigger('click')
  await settle()
}

function inDialog(testId: string): HTMLElement | null {
  return document.body.querySelector<HTMLElement>(`[data-testid="${testId}"]`)
}

function shownIds(): string[] {
  return Array.from(document.body.querySelectorAll<HTMLElement>('.review-grid .ag-center-cols-container .ag-row'))
    .sort((left, right) => Number(left.getAttribute('row-index')) - Number(right.getAttribute('row-index')))
    .map((row) => row.getAttribute('row-id')!)
}

function batchSucceeds() {
  mocks.saveDecisionBatch.mockImplementation(async (_p, _e, _f, request: { drafts: DecisionDraftRequest[] }) => ({
    saved: request.drafts.map((draft) => ({
      local_key_value: draft.local_key_value,
      status: draft.status,
      target_id: draft.target_id,
      candidate_id: draft.candidate_id,
      notes: draft.notes,
    })),
    counts: {
      saved: request.drafts.length,
      accepted: 0,
      local_only: 0,
      rejected: request.drafts.length,
      specification: { accepted: 0, local_only: 0, proposed: 0, rejected: 1, total: 1 },
    },
  }))
}

describe('ReconciliationReview', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    storage.clear()
    setActivePinia(createPinia())
    mocks.get.mockResolvedValue({ data: { version: '3.0', service_url: '', entities: {} } })
    batchSucceeds()
  })

  afterEach(() => {
    mounted?.unmount()
    mounted = null
    document.body.innerHTML = ''
  })

  it('renders its controls in the given toolbar places, where the shortcuts still work', async () => {
    const toolbar = document.createElement('div')
    const toggle = document.createElement('div')
    document.body.append(toolbar, toggle)
    const wrapper = await mountReview(previewRows(), null, toolbar, toggle)

    for (const id of ['review-save', 'review-discard']) {
      expect(toolbar.querySelector(`[data-testid="${id}"]`)).not.toBeNull()
    }
    expect(toggle.querySelector('[data-testid="review-toggle-pane"]')).not.toBeNull()

    await press('ArrowRight', toolbar.querySelector('[data-testid="review-discard"]')!)
    expect(activeLabel(wrapper)).toBe('Alpha')
    await press('ArrowRight', toggle.querySelector('[data-testid="review-toggle-pane"]')!)
    expect(activeLabel(wrapper)).toBe('Beta')
  })

  it('shows the clicked row in the pane, including one without a key', async () => {
    const wrapper = await mountReview()
    expect(activeLabel(wrapper)).toBeNull()

    await clickRow('B')
    expect(activeLabel(wrapper)).toBe('Beta')
    expect(rowElement('key:B')!.classList).toContain('row-active')

    rowElement('row:2')!.querySelector<HTMLElement>('.ag-cell')!.click()
    await settle()
    expect(activeLabel(wrapper)).toBe('Keyless')
  })

  it('moves with the shortcuts in the order shown, skipping rows without a key', async () => {
    const wrapper = await mountReview()

    await press('ArrowRight')
    expect(activeLabel(wrapper)).toBe('Alpha')
    await press('ArrowRight')
    await press('ArrowDown')
    expect(activeLabel(wrapper)).toBe('Gamma')
    await press('ArrowLeft')
    expect(activeLabel(wrapper)).toBe('Beta')
  })

  it('follows the sort order of a column', async () => {
    const wrapper = await mountReview()
    const header = Array.from(document.body.querySelectorAll<HTMLElement>('.ag-header-cell')).find(
      (cell) => cell.getAttribute('col-id') === 'top_score'
    )!
    header.querySelector<HTMLElement>('.ag-header-cell-label')!.click()
    await settle(400)

    // Ascending score: the keyless row has none and sorts first.
    await press('ArrowRight')
    expect(activeLabel(wrapper)).toBe('Alpha')
    await press('ArrowRight')
    expect(activeLabel(wrapper)).toBe('Gamma')
    await press('ArrowRight')
    expect(activeLabel(wrapper)).toBe('Beta')
  })

  it('follows the text filter, and goes to the first shown row from a filtered-out one', async () => {
    const wrapper = await mountReview()
    await clickRow('B')

    await wrapper.get('[data-testid="reconciliation-search"] input').setValue('Gamma')
    await settle(400)
    expect(shownIds()).toEqual(['key:C'])

    await press('ArrowRight')
    expect(activeLabel(wrapper)).toBe('Gamma')
  })

  it('ignores shortcuts while typing, with other modifiers and during composition', async () => {
    const wrapper = await mountReview()
    await clickRow('B')

    const search = wrapper.get('[data-testid="reconciliation-search"] input').element
    const notes = wrapper.get('[data-testid="pane-notes"] textarea').element
    for (const target of [search, notes]) {
      const event = await press('ArrowRight', target)
      expect(event.defaultPrevented).toBe(false)
    }
    await press('ArrowRight', undefined, { ctrlKey: true })
    await press('ArrowRight', undefined, { isComposing: true })

    expect(activeLabel(wrapper)).toBe('Beta')
  })

  it('accepts and opens the New form from the keyboard, but not while the pane is hidden', async () => {
    const wrapper = await mountReview()
    await clickRow('A')
    await clickCandidate()

    await click(wrapper, 'review-toggle-pane')
    expect(pane(wrapper).isVisible()).toBe(false)
    await press('Enter')
    await press('Backspace')
    expect(wrapper.findComponent(NewDecisionCurationDialog).props('modelValue')).toBe(false)
    expect(wrapper.get('[data-testid="review-save"]').text()).toBe('Save (0)')

    await click(wrapper, 'review-toggle-pane')
    await press('Enter')
    expect(wrapper.get('[data-testid="review-save"]').text()).toBe('Save (1)')
    expect(activeLabel(wrapper)).toBe('Beta')
    await press('Backspace')
    expect(wrapper.findComponent(NewDecisionCurationDialog).props('modelValue')).toBe(true)
  })

  it.each([
    ['Enter', 'Enter'],
    ['Space', ' '],
  ])('selects a candidate with %s', async (_name, key) => {
    const wrapper = await mountReview()
    await clickRow('A')
    const accept = () => pane(wrapper).get('[data-testid="pane-accept"]').attributes('disabled')
    expect(accept()).toBeDefined()

    candidateCell().dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true }))
    await settle()
    expect(accept()).toBeUndefined()

    // A second press keeps the candidate selected.
    candidateCell().dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true }))
    await settle()
    expect(candidateCell().closest('.ag-row')!.classList).toContain('ag-row-selected')
    expect(accept()).toBeUndefined()
  })

  it('shows the number of unsaved decisions on Save, which looks active only when there are some', async () => {
    const wrapper = await mountReview()
    const save = () => wrapper.get('[data-testid="review-save"]')
    expect(save().text()).toBe('Save (0)')
    expect(save().attributes('disabled')).toBeDefined()
    expect(save().classes()).toContain('v-btn--variant-text')
    expect(save().classes()).not.toContain('bg-primary')
    expect(wrapper.text()).not.toContain('unsaved')

    await clickRow('A')
    await click(wrapper, 'pane-reject')

    expect(save().text()).toBe('Save (1)')
    expect(save().attributes('disabled')).toBeUndefined()
    expect(save().classes()).toContain('v-btn--variant-elevated')
    expect(save().classes()).toContain('bg-primary')
  })

  it('applies saved column widths in the grid, and keeps them when the columns are rebuilt', async () => {
    storage.set('shapeshifter.reconciliation.columnWidths.p/site/site_name', JSON.stringify({ local_key_value: 177 }))
    await mountReview()
    const width = (id: string) =>
      document.body.querySelector<HTMLElement>(`.ag-header-cell[col-id="${id}"]`)?.style.width
    expect(width('local_key_value')).toBe('177px')
    expect(width('errors_display')).toBeDefined()
    expect(width('status_display')).toBe('56px')

    // A new error list rebuilds the column definitions.
    const store = useReconciliationStore()
    store.previewData.p!.site!.site_name = previewRows().map((row) => ({ ...row, errors: [] }))
    await settle(200)

    expect(width('errors_display')).toBeUndefined()
    expect(width('local_key_value')).toBe('177px')
  })

  it.each([
    ['no status', { status: null }, null, false],
    ['a proposed row without notes', { status: 'proposed' as const, notes: '' }, null, false],
    ['a proposed row with notes', { status: 'proposed' as const, notes: 'check spelling' }, null, true],
    ['a rejected row', { status: 'rejected' as const }, null, true],
    ['a row with only a sidecar link', { status: null }, 'A', true],
  ])('offers removal of saved data in the pane: %s', async (_name, change, linked, offered) => {
    const rows = [{ ...previewRows()[0]!, ...change }]
    const mapping = linked
      ? {
          entity_name: 'site',
          local_key: 'site_code',
          public_id: 'site_id',
          entity_type: 'primary',
          links: {
            [linked]: { target_id: 1, source: 'manual', created_at: '2026-10-30T00:00:00Z', created_by: 'user' },
          },
        }
      : null
    const wrapper = await mountReview(rows, null, null, null, mapping as MappingEntityResponse | null)
    await chooseFilter(wrapper, 'all')
    await clickRow('A')

    expect(pane(wrapper).props('canRemoveSaved')).toBe(offered)
    pane(wrapper).vm.$emit('remove-saved-entry', rows[0])
    expect(wrapper.findComponent(ReconciliationReview).emitted('remove-saved-entry')).toHaveLength(1)
  })

  it('moves with Previous and Next in the row above the grid, not in the pane', async () => {
    const wrapper = await mountReview()
    const button = (id: string) => wrapper.get(`.reconciliation-filters [data-testid="${id}"]`)
    expect(button('grid-previous').attributes('disabled')).toBeDefined()
    expect(pane(wrapper).text()).not.toContain('Previous')

    await click(wrapper, 'grid-next')
    expect(activeLabel(wrapper)).toBe('Alpha')
    await click(wrapper, 'grid-next')
    expect(activeLabel(wrapper)).toBe('Beta')
    await click(wrapper, 'grid-previous')
    expect(activeLabel(wrapper)).toBe('Alpha')
  })

  it('chooses a status filter from the dropdown, and the shortcuts still work from it', async () => {
    const wrapper = await mountReview()
    wrapper
      .get('[data-testid="status-filter"] .v-field')
      .element.dispatchEvent(new MouseEvent('mousedown', { bubbles: true }))
    await settle()

    expect(inDialog('status-filter-accepted')!.textContent).toContain('Accepted (0)')
    expect(inDialog('status-filter-accepted')!.classList).toContain('status-filter-empty')
    expect(inDialog('status-filter-all')!.classList).not.toContain('status-filter-empty')

    inDialog('status-filter-all')!.click()
    await settle()
    expect(wrapper.get('[data-testid="status-filter"]').text()).toContain('All (4)')

    await press('ArrowRight', wrapper.get('[data-testid="status-filter"] input').element)
    expect(activeLabel(wrapper)).toBe('Alpha')
  })

  it('moves to the row that was next before staging re-sorts the grid', async () => {
    const wrapper = await mountReview()
    const header = document.body.querySelector<HTMLElement>('.ag-header-cell[col-id="status_display"]')!
    header.querySelector<HTMLElement>('.ag-header-cell-label')!.click()
    await settle(400)
    await clickRow('A')

    await click(wrapper, 'pane-reject')

    expect(activeLabel(wrapper)).toBe('Beta')
  })

  it('keeps a decided row until the save, then removes it and leaves a hidden active row', async () => {
    const wrapper = await mountReview()
    await clickRow('C')

    await click(wrapper, 'pane-reject')
    // The status column is pinned, so its cell is outside the center row.
    expect(document.body.querySelector('.ag-row[row-id="key:C"] [aria-label="Rejected, unsaved"]')).not.toBeNull()
    expect(activeLabel(wrapper)).toBe('Gamma')

    await click(wrapper, 'review-save')
    await settle()

    expect(mocks.saveDecisionBatch).toHaveBeenCalledTimes(1)
    expect(rowElement('key:C')).toBeNull()
    expect(activeLabel(wrapper)).toBe('Alpha')
    expect(document.body.querySelector('[data-testid="review-save-summary"]')?.textContent).toContain('1 rejected')
  })

  it('asks before discarding, and Cancel keeps the staged decisions', async () => {
    const wrapper = await mountReview()
    await clickRow('A')
    await click(wrapper, 'pane-reject')

    await click(wrapper, 'review-discard')
    inDialog('review-discard-cancel')!.click()
    await settle()
    expect(wrapper.get('[data-testid="review-save"]').text()).toBe('Save (1)')

    await click(wrapper, 'review-discard')
    inDialog('review-discard-confirm')!.click()
    await settle()
    expect(wrapper.get('[data-testid="review-save"]').text()).toBe('Save (0)')
    expect(mocks.saveDecisionBatch).not.toHaveBeenCalled()
  })

  it('keeps the drafts of a failed batch and shows the issue per key', async () => {
    mocks.saveDecisionBatch.mockRejectedValue({
      response: {
        data: {
          detail: { message: 'Not saved', issues: [{ local_key_value: 'A', code: 'x', message: 'source error' }] },
        },
      },
    })
    const wrapper = await mountReview()
    await clickRow('A')
    await click(wrapper, 'pane-reject')

    await click(wrapper, 'review-save')

    expect(wrapper.get('[data-testid="review-save-error"]').text()).toContain('Not saved')
    expect(wrapper.get('[data-testid="review-save-issues"]').text()).toContain('A: source error')
    expect(wrapper.get('[data-testid="review-save"]').text()).toBe('Save (1)')
  })

  it('restores staged decisions of every kind and the focused row after a remount', async () => {
    const wrapper = await mountReview()
    await clickRow('A')
    await clickCandidate()
    await click(wrapper, 'pane-accept')
    await click(wrapper, 'pane-reject')
    pane(wrapper).findComponent(NewDecisionCurationDialog).vm.$emit('save', { curated_values: {}, notes: null })
    await settle()
    wrapper.unmount()
    mounted = null
    document.body.innerHTML = ''

    const restored = await mountReview()

    expect(restored.get('[data-testid="review-save"]').text()).toBe('Save (3)')
    expect(restored.get('[data-testid="review-restore-notice"]').text()).toContain('Restored 3')
    await restored.get('[data-testid="review-restore-notice"] .v-alert__close button').trigger('click')
    await settle()
    expect(restored.find('[data-testid="review-restore-notice"]').exists()).toBe(false)
    expect(activeLabel(restored)).toBe('Gamma')
    const staged = restored.findComponent(ReconciliationGrid).props('stagedDecisions')!
    expect(Object.values(staged).map((decision) => decision.status)).toEqual(['accepted', 'rejected', 'local-only'])
  })

  it('stores the pane width and hides the pane without removing it', async () => {
    const wrapper = await mountReview()

    wrapper.findComponent({ name: 'PaneDivider' }).vm.$emit('update:modelValue', 520)
    await settle()
    await click(wrapper, 'review-toggle-pane')

    expect(storage.get('shapeshifter.reconciliation.paneWidth')).toBe('520')
    expect(wrapper.get('.review-layout').classes()).toContain('review-layout--collapsed')
    expect(pane(wrapper).exists()).toBe(true)
  })
})

describe('ReconciliationReview groups', () => {
  const grouping: CurationOptionsResponse = {
    available: true,
    columns: [],
    grouping_available: true,
    grouping_unavailable_reason: null,
    group_foreign_key_columns: [],
  }

  beforeEach(() => {
    vi.clearAllMocks()
    storage.clear()
    setActivePinia(createPinia())
    mocks.get.mockResolvedValue({ data: { version: '3.0', service_url: '', entities: {} } })
    mocks.saveDecisionBatch.mockImplementation(async (_p, _e, _f, request: { drafts: DecisionDraftRequest[] }) => ({
      saved: request.drafts.map((draft) => ({
        local_key_value: draft.local_key_value,
        status: draft.status,
        parent_key: draft.parent_key,
      })),
      counts: {
        saved: request.drafts.length,
        accepted: 0,
        local_only: 0,
        rejected: 0,
        grouped: request.drafts.length,
        specification: { accepted: 0, local_only: 0, proposed: 0, rejected: 0, total: 0 },
      },
    }))
  })

  afterEach(() => {
    mounted?.unmount()
    mounted = null
    document.body.innerHTML = ''
  })

  function groupedRows(): ReconciliationPreviewRow[] {
    return [
      { local_key_value: 'C1', site_name: 'Zulu', status: null, parent_key: 'P' },
      { local_key_value: 'A', site_name: 'Alpha', status: null },
      { local_key_value: 'P', site_name: 'Mike', status: 'accepted', target_id: 4, group_child_keys: ['C1', 'C2'] },
      { local_key_value: 'C2', site_name: 'Bravo', status: null, parent_key: 'P' },
    ]
  }

  function checkbox(id: string): HTMLInputElement | null {
    return document.body.querySelector<HTMLInputElement>(`.ag-row[row-id="${id}"] .ag-selection-checkbox input`)
  }

  async function showReviewed(wrapper: VueWrapper<any>) {
    await chooseFilter(wrapper, 'all')
  }

  async function sortByLabel() {
    document.body.querySelector<HTMLElement>('.ag-header-cell[col-id="site_name"] .ag-header-cell-label')!.click()
    await settle()
  }

  async function cellKey(id: string, key: string) {
    const cell = rowElement(id) ?? document.body.querySelector<HTMLElement>(`.ag-row[row-id="${id}"]`)!
    const target = document.body.querySelector<HTMLElement>(
      `.ag-row[row-id="${id}"] .ag-cell[col-id="local_key_value"]`
    )
    ;(target ?? cell).focus()
    ;(target ?? cell).dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true }))
    await settle()
  }

  it('shows children directly after their parent, also after a column sort', async () => {
    const wrapper = await mountReview(groupedRows(), grouping)
    await showReviewed(wrapper)

    expect(shownIds()).toEqual(['key:A', 'key:P', 'key:C1', 'key:C2'])

    await sortByLabel()
    // Sorted by label, the parent rows are Alpha and Mike, and each group is sorted within itself.
    expect(shownIds()).toEqual(['key:A', 'key:P', 'key:C2', 'key:C1'])
    expect(rowElement('key:C1')!.classList).toContain('row-group-child')
    expect(document.body.textContent).toContain('Grouped under Mike')
    expect(document.body.textContent).toContain('2 grouped')
  })

  it('keeps a group whole under To review and the status filters', async () => {
    const wrapper = await mountReview(groupedRows(), grouping)
    expect(shownIds()).toEqual(['key:A'])

    await chooseFilter(wrapper, 'accepted')
    expect(shownIds()).toEqual(['key:P', 'key:C1', 'key:C2'])
    const items = filterSelect(wrapper).props('items') as Array<{ value: string; title: string }>
    expect(items.find((item) => item.value === 'accepted')?.title).toBe('Accepted (3)')
  })

  it('skips child rows when moving', async () => {
    const wrapper = await mountReview(groupedRows(), grouping)
    await showReviewed(wrapper)

    await clickRow('A')
    await press('ArrowRight')
    expect(activeLabel(wrapper)).toBe('Mike')
    await press('ArrowRight')
    expect(activeLabel(wrapper)).toBe('Mike')
  })

  it('selects with Space and reviews with Enter; a checkbox click does not change the active row', async () => {
    const wrapper = await mountReview(previewRows(), grouping)
    await clickRow('A')

    // Nothing is selected yet, so there is nothing to group.
    expect(wrapper.find('[data-testid="group-under"]').exists()).toBe(false)

    // The checkbox column comes before the pinned business key.
    expect(document.body.querySelector('.ag-pinned-left-cols-container .ag-selection-checkbox')).not.toBeNull()

    checkbox('key:B')!.click()
    await settle()
    expect(activeLabel(wrapper)).toBe('Alpha')
    expect(wrapper.get('[data-testid="group-under"]').text()).toContain('(1)')

    await cellKey('key:C', ' ')
    expect(activeLabel(wrapper)).toBe('Alpha')
    expect(wrapper.get('[data-testid="group-under"]').text()).toContain('(2)')

    await cellKey('key:C', 'Enter')
    expect(activeLabel(wrapper)).toBe('Gamma')
    expect(checkbox('row:2')?.disabled ?? true).toBe(true)
  })

  it('offers no selection when grouping is unavailable, and Space reviews the row', async () => {
    const wrapper = await mountReview(previewRows(), {
      ...grouping,
      grouping_available: false,
      grouping_unavailable_reason: 'Grouping is available only for classifier entities.',
    })

    expect(document.body.querySelector('.ag-selection-checkbox')).toBeNull()
    expect(wrapper.find('[data-testid="group-under"]').exists()).toBe(false)
    expect(wrapper.get('[data-testid="grouping-unavailable"]').attributes('aria-label')).toContain('classifier')

    await cellKey('key:C', ' ')
    expect(activeLabel(wrapper)).toBe('Gamma')
  })

  it('groups 300 selected rows under a parent chosen from the keyboard and saves them in one request', async () => {
    const rows: ReconciliationPreviewRow[] = Array.from({ length: 301 }, (_, index) => ({
      local_key_value: `K${index}`,
      site_name: index === 0 ? 'Parent' : `Row ${index}`,
      status: null,
    }))
    const wrapper = await mountReview(rows, grouping)

    document.body.querySelector<HTMLInputElement>('.ag-header-select-all:not(.ag-hidden) input')!.click()
    await settle()
    checkbox('key:K0')!.click()
    await settle()
    expect(wrapper.get('[data-testid="group-under"]').text()).toContain('(300)')

    await click(wrapper, 'group-under')
    const search = inDialog('group-parent-search')!.querySelector('input')!
    search.value = 'parent'
    search.dispatchEvent(new Event('input'))
    await settle()
    search.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }))
    await settle()

    expect(inDialog('group-under-dialog')).toBeNull()
    expect(wrapper.get('[data-testid="review-save"]').text()).toBe('Save (300)')
    expect(wrapper.find('[data-testid="group-under"]').exists()).toBe(false)
    expect(document.body.textContent).toContain('Grouped under Parent')

    await click(wrapper, 'review-save')

    expect(mocks.saveDecisionBatch).toHaveBeenCalledTimes(1)
    const drafts: DecisionDraftRequest[] = mocks.saveDecisionBatch.mock.calls[0]![3].drafts
    expect(drafts).toHaveLength(300)
    expect(drafts[0]).toMatchObject({ status: 'grouped', parent_key: 'K0' })
  })

  it('groups the other selected rows under the top selected row with Enter, leaving that row ungrouped', async () => {
    const rows: ReconciliationPreviewRow[] = Array.from({ length: 5 }, (_, index) => ({
      local_key_value: `K${index}`,
      site_name: `Row ${index}`,
      status: null,
    }))
    const wrapper = await mountReview(rows, grouping)

    document.body.querySelector<HTMLInputElement>('.ag-header-select-all:not(.ag-hidden) input')!.click()
    await settle()
    await click(wrapper, 'group-under')
    const search = inDialog('group-parent-search')!.querySelector('input')!
    search.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }))
    await settle()

    expect(wrapper.get('[data-testid="review-save"]').text()).toBe('Save (4)')
    await click(wrapper, 'review-save')

    const drafts: DecisionDraftRequest[] = mocks.saveDecisionBatch.mock.calls.at(-1)![3].drafts
    expect(drafts.map((draft) => draft.local_key_value)).toEqual(['K1', 'K2', 'K3', 'K4'])
    expect(drafts.every((draft) => draft.status === 'grouped' && draft.parent_key === 'K0')).toBe(true)
  })
})

describe('ReconciliationReview active ID', () => {
  beforeEach(() => setActivePinia(createPinia()))
  afterEach(() => {
    mounted?.unmount()
    mounted = null
    document.body.innerHTML = ''
  })

  it('gives the pane the active ID of the active row', async () => {
    const wrapper = await mountReview(previewRows(), null, null, null, {
      entity_name: 'site',
      local_key: 'site_code',
      public_id: 'site_id',
      entity_type: 'site',
      links: { A: { target_id: 501, source: 'manual', created_at: 'x', committed_at: 'x', created_by: 'me' } },
    })
    await clickRow('A')
    const pane = wrapper.findComponent(ReconciliationDecisionPane)

    expect(pane.props('row')?.local_key_value).toBe('A')
    expect(pane.props('currentId')).toMatchObject({ id: 501, source: { label: 'Manual' } })
  })
})
