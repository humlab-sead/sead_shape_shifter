import { describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { createVuetify } from 'vuetify'
import * as components from 'vuetify/components'
import * as directives from 'vuetify/directives'
import { defineComponent, h, nextTick } from 'vue'
import { useTheme } from 'vuetify'
import type { SelectionDisplayField, SelectionRecord } from '@/types/reconciliation'

vi.mock('ag-grid-vue3', () => ({
  AgGridVue: {
    name: 'AgGridVue',
    props: ['rowData', 'columnDefs', 'getRowId', 'rowSelection'],
    emits: ['grid-ready', 'row-clicked'],
    template: '<div data-testid="browse-grid-stub" />',
  },
}))

import SelectionBrowseGrid from '../SelectionBrowseGrid.vue'

const columns: SelectionDisplayField[] = [
  { name: 'name', source: 'record', label: 'Name', value_type: 'string', display: true },
  { name: 'target_id', source: 'record', label: 'ID', value_type: 'integer', display: true },
]

function record(targetId: number, name: string): SelectionRecord {
  return {
    id: `https://w3id.org/sead/id/feature_type/${targetId}`,
    target_id: targetId,
    type: 'feature_type',
    name,
    fields: {},
    score: null,
  }
}

/** Mount the grid inside a host so the test can drive the Vuetify theme. */
async function mountThemed() {
  const vuetify = createVuetify({ components, directives })
  let theme: ReturnType<typeof useTheme>

  const Host = defineComponent({
    setup() {
      theme = useTheme()
      return () =>
        h(SelectionBrowseGrid, {
          items: [record(1, 'Bronze Age')],
          columns,
          selectedId: null,
        })
    },
  })

  const wrapper = mount(Host, { global: { plugins: [vuetify] } })
  await nextTick()
  return { wrapper, theme: theme! }
}

describe('SelectionBrowseGrid theme', () => {
  it('uses the light material theme while the application is light', async () => {
    const { wrapper } = await mountThemed()
    const grid = wrapper.find('[data-testid="browse-grid-stub"]')

    expect(grid.classes()).toContain('ag-theme-material')
    expect(grid.classes()).not.toContain('ag-theme-material-dark')
  })

  it('switches to the dark material theme when the application turns dark', async () => {
    const { wrapper, theme } = await mountThemed()

    theme.change('dark')
    await nextTick()

    const grid = wrapper.find('[data-testid="browse-grid-stub"]')
    expect(grid.classes()).toContain('ag-theme-material-dark')
    expect(grid.classes()).not.toContain('ag-theme-material')
  })

  it('returns to the light material theme when dark mode is turned off', async () => {
    const { wrapper, theme } = await mountThemed()

    theme.change('dark')
    await nextTick()
    theme.change('light')
    await nextTick()

    expect(wrapper.find('[data-testid="browse-grid-stub"]').classes()).toContain('ag-theme-material')
  })
})

describe('SelectionBrowseGrid row selection', () => {
  it('selects a whole row on a single click without checkboxes', async () => {
    const { wrapper } = await mountThemed()
    const grid = wrapper.findComponent({ name: 'AgGridVue' })

    expect(grid.props('rowSelection')).toEqual({
      mode: 'singleRow',
      enableClickSelection: 'enableSelection',
      checkboxes: false,
    })
  })

  it('reports the clicked record so the reviewer can stage it', async () => {
    const { wrapper } = await mountThemed()
    const record = wrapper.findComponent({ name: 'AgGridVue' }).props('rowData')[0]

    wrapper.findComponent({ name: 'AgGridVue' }).vm.$emit('row-clicked', { data: record })
    await nextTick()

    expect(wrapper.findComponent(SelectionBrowseGrid).emitted('select')).toEqual([[record]])
  })
})

describe('SelectionBrowseGrid search results', () => {
  type Column = { colId: string; headerName: string; valueGetter: (params: { data: SelectionRecord }) => unknown }

  function columnDefs(matchMode?: 'ranked' | 'exact') {
    const wrapper = mount(SelectionBrowseGrid, {
      global: { plugins: [createVuetify({ components, directives })] },
      props: { items: [record(1, 'Bronze Age')], columns, selectedId: null, matchMode },
    })
    return wrapper.findComponent({ name: 'AgGridVue' }).props('columnDefs') as Column[]
  }

  it('adds no match column to a browse list', () => {
    expect(columnDefs().map((column) => column.colId)).toEqual(['name', 'target_id'])
  })

  it('adds the score of a ranked search result', () => {
    const match = columnDefs('ranked').at(-1)!

    expect(match.headerName).toBe('Score')
    expect(match.valueGetter({ data: { ...record(1, 'Bronze Age'), score: 87.5 } })).toBe(87.5)
  })

  it('marks identifier lookups as exact matches', () => {
    const match = columnDefs('exact').at(-1)!

    expect(match.headerName).toBe('Match')
    expect(match.valueGetter({ data: record(1, 'Bronze Age') })).toBe('exact match')
  })
})

describe('SelectionBrowseGrid candidate scores', () => {
  type Column = {
    colId: string
    valueGetter: (params: { data: SelectionRecord }) => unknown
    valueFormatter?: (params: { value: unknown }) => string
    cellRenderer?: (params: { value: unknown }) => HTMLElement
    tooltipValueGetter?: (params: { value: unknown }) => string
  }

  function column(id: string, scoreBands?: { review: number; high: number }): Column {
    const wrapper = mount(SelectionBrowseGrid, {
      global: { plugins: [createVuetify({ components, directives })] },
      props: { items: [record(1, 'Bronze Age')], columns, selectedId: null, matchMode: 'ranked', scoreBands },
    })
    const definitions = wrapper.findComponent({ name: 'AgGridVue' }).props('columnDefs') as Column[]
    return definitions.find((definition) => definition.colId === id)!
  }

  const bands = { review: 70, high: 95 }

  it.each([
    [97.4, '97%', 'bg-success', 'High score'],
    [95, '95%', 'bg-success', 'High score'],
    [70, '70%', 'bg-warning', 'Above the review threshold'],
    [40, '40%', 'bg-error', 'Below the review threshold'],
    [null, '—', 'bg-grey', 'No score'],
  ])('shows the score %s as %s in its band', (value, text, color, title) => {
    const badge = column('score', bands).cellRenderer!({ value })

    expect(badge.textContent).toBe(text)
    expect(badge.classList).toContain(color)
    expect(badge.title).toBe(title)
  })

  it('names a missing target ID as unavailable', () => {
    const format = column('target_id', bands).valueFormatter!

    expect(format({ value: null })).toBe('Unavailable')
    expect(format({ value: 101 })).toBe('101')
  })

  it('leaves search results as they are without score bands', () => {
    expect(column('score').cellRenderer).toBeUndefined()
    expect(column('target_id').valueFormatter).toBeUndefined()
  })

  it('shows a long name in full in a tooltip', () => {
    expect(column('name').tooltipValueGetter!({ value: 'A long name' })).toBe('A long name')
  })
})
