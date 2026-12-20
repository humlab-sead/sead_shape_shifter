import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createVuetify } from 'vuetify'
import * as components from 'vuetify/components'
import * as directives from 'vuetify/directives'
import { nextTick } from 'vue'

import GroupUnderDialog from '../GroupUnderDialog.vue'
import type { ReconciliationPreviewRow, StagedDecision, WorkspaceRowDraft } from '@/types/reconciliation'

vi.stubGlobal(
  'ResizeObserver',
  class {
    observe() {}
    unobserve() {}
    disconnect() {}
  }
)

const vuetify = createVuetify({ components, directives })

function row(key: string, extra: Partial<ReconciliationPreviewRow> = {}): ReconciliationPreviewRow {
  return { local_key_value: key, name: `${key} label`, method_id: 1, unit: 'mm', status: null, ...extra }
}

let mounted: VueWrapper<any> | null = null

async function settle() {
  await flushPromises()
  await new Promise((resolve) => setTimeout(resolve, 30))
  await nextTick()
}

interface Options {
  selected?: string[]
  decisions?: Record<string, StagedDecision>
  drafts?: Record<string, WorkspaceRowDraft>
}

async function open(rows: ReconciliationPreviewRow[], options: Options = {}) {
  mounted = mount(GroupUnderDialog, {
    attachTo: document.body,
    props: {
      selectedKeys: options.selected ?? ['A'],
      previewRows: rows,
      rowDrafts: options.drafts ?? {},
      decisions: options.decisions ?? {},
      targetField: 'name',
      propertyMappings: { label: 'name', measure: 'unit', method: 'method_id' },
      foreignKeyColumns: ['method_id'],
    },
    global: { plugins: [vuetify] },
  })
  await settle()
  return mounted
}

function element(testId: string): HTMLElement | null {
  return document.body.querySelector<HTMLElement>(`[data-testid="${testId}"]`)
}

function options(): string[] {
  return Array.from(document.body.querySelectorAll('[data-testid="group-parent-option"]')).map(
    (option) => option.querySelector('.font-weight-medium')!.textContent!
  )
}

function input(): HTMLInputElement {
  return element('group-parent-search')!.querySelector('input')!
}

async function search(text: string) {
  input().value = text
  input().dispatchEvent(new Event('input'))
  await settle()
}

async function press(key: string) {
  input().dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true }))
  await settle()
}

describe('GroupUnderDialog', () => {
  afterEach(() => {
    mounted?.unmount()
    mounted = null
    document.body.innerHTML = ''
  })

  it('offers only possible parents and searches them by label and key', async () => {
    await open(
      [
        row('A'),
        row('P', { status: 'accepted', target_id: 7, group_child_keys: ['C'] }),
        row('C', { parent_key: 'P' }),
        row('R', { status: 'rejected' }),
        row('Q'),
      ],
      { decisions: { Q: { status: 'local-only' } } }
    )

    expect(options()).toEqual(['P label', 'Q label'])
    expect(document.body.textContent).toContain('Accepted · target ID 7')
    expect(document.body.textContent).toContain('New · unsaved')

    await search('q lab')
    expect(options()).toEqual(['Q label'])
  })

  it('shows target ID 0, and no target ID when there is none', async () => {
    await open([row('A'), row('Z', { status: 'accepted', target_id: 0 }), row('N', { status: 'accepted' })])

    expect(document.body.textContent).toContain('Accepted · target ID 0')
    expect(document.body.textContent).not.toContain('target ID null')
    expect(document.body.textContent).not.toContain('target ID undefined')
  })

  it('chooses a parent from the keyboard and groups at once when nothing is removed', async () => {
    const wrapper = await open([row('A'), row('P'), row('Q')])

    await press('ArrowDown')
    await press('Enter')

    expect(wrapper.emitted('confirm')).toEqual([['Q']])
  })

  it('offers the selected rows first, with the top one preselected, and groups the others under it at once', async () => {
    const wrapper = await open([row('A'), row('B'), row('C'), row('P')], { selected: ['A', 'B', 'C'] })

    expect(options()).toEqual(['A label', 'B label', 'C label', 'P label'])
    expect(document.body.querySelectorAll('[data-testid="group-parent-selected"]')).toHaveLength(3)
    expect(document.body.textContent).toContain('Group 3 rows under…')

    await press('Enter')

    expect(wrapper.emitted('confirm')).toEqual([['A']])
  })

  it('skips a selected row that cannot be a parent', async () => {
    const wrapper = await open([row('A', { status: 'rejected' }), row('B'), row('C')], { selected: ['A', 'B', 'C'] })

    expect(options()).toEqual(['B label', 'C label'])

    await press('Enter')

    // Rejected A becomes a child, which removes its decision, so the dialog waits for confirmation.
    expect(wrapper.emitted('confirm')).toBeUndefined()
    expect(element('group-chosen-parent')!.textContent).toContain('B label')
  })

  it('does not offer a single selected row as its own parent', async () => {
    await open([row('A'), row('P')], { selected: ['A'] })

    expect(options()).toEqual(['P label'])
    expect(document.body.querySelector('[data-testid="group-parent-selected"]')).toBeNull()
  })

  it('removes only the other rows decisions when a selected row is the parent', async () => {
    const wrapper = await open(
      [row('A', { status: 'accepted', target_id: 5 }), row('B', { status: 'accepted', target_id: 6, notes: 'mine' })],
      { selected: ['A', 'B'] }
    )

    await press('Enter')

    expect(wrapper.emitted('confirm')).toBeUndefined()
    expect(element('group-chosen-parent')!.textContent).toContain('A label')
    expect(element('group-removals')!.textContent).toContain('B')
    expect(element('group-removals')!.textContent).not.toMatch(/\bA\b: /)
    expect(document.body.textContent).toContain('Group 1 row under…')
  })

  it('lists what grouping removes and waits for confirmation', async () => {
    const wrapper = await open(
      [
        row('A', { status: 'accepted', target_id: 5, notes: 'saved note' }),
        row('B', { status: 'local-only', curated_values: { name: 'Curated' } }),
        row('P'),
      ],
      { selected: ['A', 'B'] }
    )

    await search('p label')
    await press('Enter')

    expect(wrapper.emitted('confirm')).toBeUndefined()
    const removals = element('group-removals')!.textContent!
    expect(removals).toContain('saved decision: Accepted, target ID 5')
    expect(removals).toContain('notes: saved note')
    expect(removals).toContain('Notes are not kept.')
    expect(removals).toContain('New insert values that will be discarded: name = Curated')

    element('group-confirm')!.click()
    await settle()
    expect(wrapper.emitted('confirm')).toEqual([['P']])
  })

  it('blocks rows whose foreign key values differ, naming the column', async () => {
    const wrapper = await open([row('A', { method_id: 2 }), row('P')])

    await press('Enter')

    expect(element('group-blocked')!.textContent).toContain('method_id')
    expect(element('group-confirm')!.hasAttribute('disabled')).toBe(true)
    expect(wrapper.emitted('confirm')).toBeUndefined()

    element('group-back')!.click()
    await settle()
    expect(options()).toEqual(['P label'])
  })

  it('compares the selected rows with the rows already under the parent', async () => {
    await open([row('A'), row('P', { group_child_keys: ['C'] }), row('C', { parent_key: 'P', method_id: 3 })])

    await press('Enter')

    expect(element('group-blocked')!.textContent).toContain('method_id')
  })

  it('warns about other differing matching properties without blocking', async () => {
    const wrapper = await open([row('A', { unit: 'cm' }), row('P')])

    await press('Enter')

    expect(element('group-property-warning')!.textContent).toContain('unit')
    expect(element('group-property-warning')!.textContent).not.toContain('name')
    element('group-confirm')!.click()
    await settle()
    expect(wrapper.emitted('confirm')).toEqual([['P']])
  })
})
