import { afterEach, describe, expect, it } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createVuetify } from 'vuetify'
import * as components from 'vuetify/components'
import * as directives from 'vuetify/directives'

import ReviewQueueGrid from '../ReviewQueueGrid.vue'
import type { ReviewQueueEntry } from '../reviewQueue'

function entry(index: number, change: Partial<ReviewQueueEntry> = {}): ReviewQueueEntry {
  return {
    key: `K${index + 1}`,
    index,
    label: `Label ${index + 1}`,
    unreviewable: false,
    reason: null,
    savedStatus: null,
    staged: false,
    ...change,
  }
}

let mounted: VueWrapper | null = null

/** The real ag-Grid is used so selection, focus, and key handling are the library's own. */
async function mountQueue(rows: ReviewQueueEntry[], activeKey: string | null = null) {
  const wrapper = mount(ReviewQueueGrid, {
    attachTo: document.body,
    global: { plugins: [createVuetify({ components, directives })] },
    props: { rows, activeKey },
  })
  mounted = wrapper
  await settle()
  return wrapper
}

/** ag-Grid renders cells on timers and animation frames. */
async function settle() {
  await flushPromises()
  await new Promise((resolve) => setTimeout(resolve, 50))
  await flushPromises()
}

function rowElement(index: number): HTMLElement {
  const element = document.body.querySelector<HTMLElement>(`[data-testid="workspace-row-${index}"]`)
  if (!element) throw new Error(`Row ${index} was not rendered`)
  return element
}

function gridRow(index: number): HTMLElement {
  return rowElement(index).closest<HTMLElement>('.ag-row')!
}

afterEach(() => {
  mounted?.unmount()
  mounted = null
})

describe('ReviewQueueGrid', () => {
  it('shows label, business key, and saved status on one row', async () => {
    await mountQueue([entry(0, { savedStatus: 'accepted' })])

    const text = gridRow(0).textContent
    expect(text).toContain('Label 1')
    expect(text).toContain('K1')
    expect(text).toContain('saved accepted')
  })

  it('marks rows that carry an unsaved decision', async () => {
    await mountQueue([entry(0, { staged: true }), entry(1)])

    expect(gridRow(0).querySelector('[title="Unsaved decision"]')).not.toBeNull()
    expect(gridRow(1).querySelector('[title="Unsaved decision"]')).toBeNull()
  })

  it('updates the mark when a decision is staged', async () => {
    const wrapper = await mountQueue([entry(0)])

    await wrapper.setProps({ rows: [entry(0, { staged: true })] })
    await settle()

    expect(gridRow(0).querySelector('[title="Unsaved decision"]')).not.toBeNull()
  })

  it('reports a clicked reviewable row', async () => {
    const wrapper = await mountQueue([entry(0), entry(1)])

    rowElement(1).click()
    await settle()

    expect(wrapper.emitted('select')?.[0]?.[0]).toMatchObject({ key: 'K2' })
  })

  it('shows why a row cannot be reviewed and does not report clicks on it', async () => {
    const wrapper = await mountQueue([entry(0, { key: null, unreviewable: true, reason: 'No business key' })])

    expect(gridRow(0).textContent?.match(/No business key/g)).toHaveLength(1)
    expect(gridRow(0).classList).toContain('review-queue-row--unreviewable')
    rowElement(0).click()
    await settle()

    expect(wrapper.emitted('select')).toBeUndefined()
  })

  it('selects the active row and follows when it changes', async () => {
    const wrapper = await mountQueue([entry(0), entry(1)], 'K1')
    expect(gridRow(0).getAttribute('aria-selected')).toBe('true')

    await wrapper.setProps({ activeKey: 'K2' })
    await settle()

    expect(gridRow(1).getAttribute('aria-selected')).toBe('true')
    expect(gridRow(0).getAttribute('aria-selected')).toBe('false')
  })

  it('moves keyboard focus to a requested row', async () => {
    const wrapper = await mountQueue([entry(0), entry(1)])

    ;(wrapper.vm as unknown as { focusRow: (key: string) => void }).focusRow('K2')
    await settle()

    expect(gridRow(1).contains(document.activeElement)).toBe(true)
  })

  it('selects a focused row with Enter', async () => {
    const wrapper = await mountQueue([entry(0), entry(1)])
    ;(wrapper.vm as unknown as { focusRow: (key: string) => void }).focusRow('K2')
    await settle()

    document.activeElement!.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }))
    await settle()

    expect(wrapper.emitted('select')?.[0]?.[0]).toMatchObject({ key: 'K2' })
  })

  it('leaves Alt shortcuts to the workspace instead of moving cell focus', async () => {
    const wrapper = await mountQueue([entry(0), entry(1)])
    ;(wrapper.vm as unknown as { focusRow: (key: string) => void }).focusRow('K1')
    await settle()

    document.activeElement!.dispatchEvent(
      new KeyboardEvent('keydown', { key: 'ArrowDown', altKey: true, bubbles: true })
    )
    await settle()

    expect(gridRow(0).contains(document.activeElement)).toBe(true)
  })

  it('says so when nothing needs review', async () => {
    const wrapper = await mountQueue([])

    expect(wrapper.text()).toContain('No rows need review.')
  })
})
