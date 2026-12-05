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
import type { DecisionDraftRequest, ReconciliationPreviewRow } from '@/types/reconciliation'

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
async function mountReview(rows = previewRows()) {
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
        mappingData: null,
        entitySpec: {
          source: null,
          property_mappings: {},
          remote: { service_type: 'site' },
          auto_accept_threshold: 0.95,
          review_threshold: 0.7,
          mapping: [],
        },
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

async function clickRow(key: string) {
  rowElement(`key:${key}`)!.querySelector<HTMLElement>('.ag-cell')!.click()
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
  return Array.from(document.body.querySelectorAll<HTMLElement>('.ag-center-cols-container .ag-row'))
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

  it('shows the clicked row in the pane, including one without a key', async () => {
    const wrapper = await mountReview()
    expect(activeLabel(wrapper)).toBeNull()

    await clickRow('B')
    expect(activeLabel(wrapper)).toBe('Beta')
    expect(rowElement('key:B')!.getAttribute('aria-selected')).toBe('true')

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
    await pane(wrapper).get('[data-testid="pane-candidate"]').trigger('click')

    await click(wrapper, 'review-toggle-pane')
    expect(pane(wrapper).isVisible()).toBe(false)
    await press('Enter')
    await press('Backspace')
    expect(wrapper.findComponent(NewDecisionCurationDialog).props('modelValue')).toBe(false)
    expect(wrapper.get('[data-testid="review-unsaved"]').text()).toBe('0 unsaved')

    await click(wrapper, 'review-toggle-pane')
    await press('Enter')
    expect(wrapper.get('[data-testid="review-unsaved"]').text()).toBe('1 unsaved')
    expect(activeLabel(wrapper)).toBe('Beta')
    await press('Backspace')
    expect(wrapper.findComponent(NewDecisionCurationDialog).props('modelValue')).toBe(true)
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
    expect(wrapper.get('[data-testid="review-save-summary"]').text()).toContain('1 rejected')
  })

  it('asks before discarding, and Cancel keeps the staged decisions', async () => {
    const wrapper = await mountReview()
    await clickRow('A')
    await click(wrapper, 'pane-reject')

    await click(wrapper, 'review-discard')
    inDialog('review-discard-cancel')!.click()
    await settle()
    expect(wrapper.get('[data-testid="review-unsaved"]').text()).toBe('1 unsaved')

    await click(wrapper, 'review-discard')
    inDialog('review-discard-confirm')!.click()
    await settle()
    expect(wrapper.get('[data-testid="review-unsaved"]').text()).toBe('0 unsaved')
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
    expect(wrapper.get('[data-testid="review-unsaved"]').text()).toBe('1 unsaved')
  })

  it('restores staged decisions of every kind and the focused row after a remount', async () => {
    const wrapper = await mountReview()
    await clickRow('A')
    await pane(wrapper).get('[data-testid="pane-candidate"]').trigger('click')
    await click(wrapper, 'pane-accept')
    await click(wrapper, 'pane-reject')
    pane(wrapper).findComponent(NewDecisionCurationDialog).vm.$emit('save', { curated_values: {}, notes: null })
    await settle()
    wrapper.unmount()
    mounted = null
    document.body.innerHTML = ''

    const restored = await mountReview()

    expect(restored.get('[data-testid="review-unsaved"]').text()).toBe('3 unsaved')
    expect(restored.get('[data-testid="review-restore-notice"]').text()).toContain('Restored 3')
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
