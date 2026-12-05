import { defineComponent, h } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'
import { createVuetify } from 'vuetify'
import type { ColDef, ColGroupDef } from 'ag-grid-community'
import * as components from 'vuetify/components'
import * as directives from 'vuetify/directives'
import type { MappingEntityResponse, ReconciliationPreviewRow, StagedDecision } from '@/types'

vi.mock('ag-grid-vue3', () => ({
  AgGridVue: {
    name: 'AgGridVue',
    props: ['rowData', 'columnDefs', 'rowHeight'],
    template: `
      <div data-testid="grid-stub">
        <div data-testid="grid-columns">{{ columnDefs.map(column => column.headerName).join('|') }}</div>
        <div data-testid="grid-row-height">{{ rowHeight }}</div>
        <div v-for="row in rowData.slice().reverse()" :key="row.row_id" data-testid="grid-row">
          <span data-testid="row-key">{{ row.local_key_value }}</span>
          <span data-testid="row-status">{{ row.status_display }}</span>
          <span data-testid="row-errors">{{ row.errors_display || '—' }}</span>
          <span data-testid="current-id" :data-key="row.local_key_value">{{ row.current_id ?? '' }}</span>
          <span data-testid="current-id-source" :data-key="row.local_key_value">{{ row.current_id_source_label }}</span>
          <button :data-index="row.row_index" data-action="remove-saved-entry">Clear</button>
        </div>
      </div>
    `,
  },
}))

// Node's own localStorage hides jsdom's, so tests provide one.
const storage = new Map<string, string>()
vi.stubGlobal('localStorage', {
  getItem: (key: string) => storage.get(key) ?? null,
  setItem: (key: string, value: string) => void storage.set(key, value),
  removeItem: (key: string) => void storage.delete(key),
})

import ReconciliationGrid from '../ReconciliationGrid.vue'
import PreviewMatchedDataDialog from '../PreviewMatchedDataDialog.vue'

const passthrough = (tag: string) =>
  defineComponent({
    inheritAttrs: false,
    setup(_props, { attrs, slots }) {
      return () => h(tag, attrs, slots.default?.())
    },
  })

const listItemStub = defineComponent({
  inheritAttrs: false,
  setup(_props, { attrs, slots }) {
    return () => h('div', attrs, [slots.prepend?.(), slots.default?.(), slots.append?.()])
  },
})

const stubs = {
  VToolbar: passthrough('div'),
  VChip: passthrough('span'),
  VSpacer: passthrough('span'),
  VTextField: passthrough('input'),
  VSelect: passthrough('select'),
  VBtn: passthrough('button'),
  VAlert: passthrough('div'),
  VDialog: passthrough('div'),
  VCard: passthrough('div'),
  VCardTitle: passthrough('div'),
  VCardSubtitle: passthrough('div'),
  VCardText: passthrough('div'),
  VCardActions: passthrough('div'),
  VList: passthrough('div'),
  VListItem: listItemStub,
  VListItemTitle: passthrough('div'),
  VListItemSubtitle: passthrough('div'),
  VAvatar: passthrough('span'),
  VTextarea: passthrough('textarea'),
  VIcon: passthrough('span'),
  VDivider: passthrough('hr'),
  VTable: passthrough('table'),
}

const vuetify = createVuetify({ components, directives })

function makeRow(localKeyValue: string) {
  return {
    local_key_value: localKeyValue,
    site_name: 'Same',
    status: 'proposed' as const,
    candidates: [
      { id: 'https://w3id.org/sead/id/site/101', name: 'Zero score', score: 0 },
      { id: 'https://w3id.org/sead/id/site/102', name: 'Review score', score: 82 },
      { id: 'https://w3id.org/sead/id/site/103', name: 'High score', score: 100 },
    ],
  }
}

function mountGrid(
  previewData: ReconciliationPreviewRow[] = [makeRow('A')],
  mappingData: MappingEntityResponse | null = null,
  propertyMappings: Record<string, string> = {},
  stagedDecisions: Record<string, StagedDecision> = {}
) {
  const row = previewData[0]!
  const wrapper = mount(ReconciliationGrid, {
    props: {
      entitySpec: {
        source: null,
        property_mappings: propertyMappings,
        remote: { service_type: 'site' },
        auto_accept_threshold: 0.95,
        review_threshold: 0.7,
        mapping: [],
      },
      previewData,
      mappingData,
      targetField: 'site_name',
      stagedDecisions,
    },
    global: { plugins: [vuetify], stubs },
  })
  return { wrapper, row }
}

type Wrapper = ReturnType<typeof mountGrid>['wrapper']

function columns(wrapper: Wrapper) {
  return wrapper.findComponent({ name: 'AgGridVue' }).props('columnDefs') as ColDef[]
}

function gridData(wrapper: Wrapper) {
  return wrapper.findComponent({ name: 'AgGridVue' }).props('rowData') as Array<Record<string, any>>
}

function shownKeys(wrapper: Wrapper) {
  return gridData(wrapper).map((row) => row.local_key_value ?? null)
}

type FilterItem = { value: string; title: string; count: number; icon?: string; color?: string }

function filterItems(wrapper: Wrapper) {
  return wrapper.findComponent(stubs.VSelect).vm.$attrs.items as FilterItem[]
}

function filterTitle(wrapper: Wrapper, value: string) {
  return filterItems(wrapper).find((item) => item.value === value)?.title
}

async function selectFilter(wrapper: Wrapper, value: string) {
  const select = wrapper.findComponent(stubs.VSelect)
  ;(select.vm.$attrs['onUpdate:modelValue'] as (value: string) => void)(value)
  await flushPromises()
}

/** Reviewed rows are listed under All, not under the To review filter that is selected at first. */
async function showReviewed(wrapper: Wrapper) {
  await selectFilter(wrapper, 'all')
}

function column(wrapper: Wrapper, id: string) {
  const found = columns(wrapper).find((item) => item.colId === id || item.field === id)
  if (!found) throw new Error(`Column ${id} is unavailable`)
  return found
}

function actionsCell(wrapper: Wrapper, index = 0): HTMLElement | string {
  const renderer = column(wrapper, 'actions').cellRenderer as (params: unknown) => HTMLElement | string
  return renderer({ data: gridData(wrapper)[index] })
}

function statusCell(wrapper: Wrapper, index = 0): HTMLElement {
  const definition = column(wrapper, 'status_display')
  const data = gridData(wrapper)[index]
  const value = (definition.valueGetter as (params: unknown) => string)({ data })
  return (definition.cellRenderer as (params: unknown) => HTMLElement)({ value, data })
}

function rowWithoutCandidates(localKeyValue: string) {
  return {
    local_key_value: localKeyValue,
    site_name: 'Same',
    status: 'proposed' as const,
    candidates: [],
  }
}

describe('ReconciliationGrid', () => {
  it('hides the preview entry point until source match context is available', () => {
    const { wrapper } = mountGrid()

    expect(wrapper.find('[data-testid="preview-reconciliation"]').exists()).toBe(false)
  })

  it('has no search, reject, New or review buttons', () => {
    const { wrapper } = mountGrid([{ ...makeRow('A'), notes: 'saved' }])

    const cell = actionsCell(wrapper) as HTMLElement
    expect(cell.matches('button')).toBe(true)
    expect(cell.dataset.action).toBe('remove-saved-entry')
    expect(cell.getAttribute('aria-label')).toBe("Clear this row's saved decision or sidecar mapping")
    expect(cell.querySelector('.mdi.mdi-delete-outline')).not.toBeNull()
    expect(columns(wrapper).filter((item) => item.pinned === 'right')).toHaveLength(1)
    expect(wrapper.findComponent({ name: 'VDialog' }).exists()).toBe(false)
  })

  it('emits the preview row when its saved data is requested for removal', async () => {
    const { wrapper, row } = mountGrid()

    await wrapper.get('button[data-action="remove-saved-entry"]').trigger('click')

    expect(wrapper.emitted('remove-saved-entry')?.[0]?.[0]).toEqual(row)
  })

  it.each([
    ['no status', { status: null }, false],
    ['a proposed row without notes', { status: 'proposed' as const, notes: '' }, false],
    ['a proposed row with notes', { status: 'proposed' as const, notes: 'check spelling' }, true],
    ['a rejected row', { status: 'rejected' as const }, true],
  ])('offers Clear only for saved data: %s', async (_name, change, offered) => {
    const { wrapper } = mountGrid([{ ...makeRow('A'), ...change }])
    await showReviewed(wrapper)

    expect(actionsCell(wrapper) !== '').toBe(offered)
  })

  it('offers Clear for a row with a sidecar entry and disables it while loading', async () => {
    const mappingData: MappingEntityResponse = {
      entity_name: 'site',
      local_key: 'site_code',
      public_id: 'site_id',
      entity_type: 'primary',
      links: { A: { target_id: 1, source: 'manual', created_at: '2026-10-30T00:00:00Z', created_by: 'user' } },
    }
    const { wrapper } = mountGrid([{ ...makeRow('A'), status: null }], mappingData)

    expect((actionsCell(wrapper) as HTMLButtonElement).disabled).toBe(false)
    await wrapper.setProps({ loading: true })
    expect((actionsCell(wrapper) as HTMLButtonElement).disabled).toBe(true)
  })

  it('shows the top candidate score and leaves rows without candidates blank', () => {
    const { wrapper } = mountGrid([
      makeRow('A'),
      rowWithoutCandidates('B'),
      { ...makeRow('C'), candidates: [{ id: 'x/1', name: 'Zero', score: 0 }] },
    ])
    const score = column(wrapper, 'top_score')

    expect(score.headerName).toBe('Score')
    expect(score.sortable).not.toBe(false)
    expect(gridData(wrapper).map((row) => row.top_score)).toEqual([100, null, 0])
    const format = score.valueFormatter as (params: unknown) => string
    expect(format({ value: null })).toBe('')
    expect(format({ value: 0 })).toBe('0%')
  })

  it('follows the application theme', async () => {
    const { wrapper } = mountGrid()
    const grid = () => wrapper.get('[data-testid="grid-stub"]').classes()
    expect(grid()).toContain('ag-theme-material')

    vuetify.theme.global.name.value = 'dark'
    await flushPromises()
    expect(grid()).toContain('ag-theme-material-dark')
    expect(grid()).not.toContain('ag-theme-material')
    vuetify.theme.global.name.value = 'light'
  })

  it('places Review status as the first pinned column', () => {
    const { wrapper } = mountGrid()
    const gridProps = wrapper.findComponent({ name: 'AgGridVue' }).props() as Record<string, unknown>
    const columnDefs = gridProps.columnDefs as ColDef[]

    expect(columnDefs[0]?.colId).toBe('status_display')
    expect(columnDefs[0]?.headerName).toBe('Review status')
    expect(columnDefs[0]?.pinned).toBe('left')
  })

  it('keeps the status column narrow and hides its title without removing its name', () => {
    const { wrapper } = mountGrid()
    const gridProps = wrapper.findComponent({ name: 'AgGridVue' }).props() as Record<string, unknown>
    const status = (gridProps.columnDefs as ColDef[])[0]

    expect(status?.initialWidth).toBe(56)
    expect(status?.headerClass).toBe('hidden-title-header')
    expect(status?.headerTooltip).toBe('Review status')
  })

  it('keeps the row count in the filter row and leaves the thresholds to the view', () => {
    const { wrapper } = mountGrid()

    expect(wrapper.get('[data-testid="row-count"]').text()).toBe('0 of 1 rows')
    expect(wrapper.text()).not.toContain('threshold')
    expect(wrapper.text()).not.toContain('High score')
  })

  it('places the search label next to mapped property columns', () => {
    const { wrapper } = mountGrid(undefined, undefined, {
      site_name: 'site_name',
      site_code: 'site_code',
      site_type: 'site_type',
    })
    const gridProps = wrapper.findComponent({ name: 'AgGridVue' }).props() as Record<string, unknown>
    const columnDefs = gridProps.columnDefs as Array<ColDef | ColGroupDef>
    const mappingGroup = columnDefs.find(
      (column): column is ColGroupDef => 'children' in column && column.headerName === 'Property mappings'
    )

    expect(
      columnDefs
        .slice(0, 4)
        .map((item) => ('children' in item ? item.headerName : ((item as ColDef).colId ?? (item as ColDef).field)))
    ).toEqual(['status_display', 'local_key_value', 'site_name', 'Property mappings'])
    expect(mappingGroup?.headerName).toBe('Property mappings')
    expect(mappingGroup?.openByDefault).toBe(false)
    expect(mappingGroup?.children.map((column) => ('field' in column ? column.field : undefined))).toEqual([
      'site_code',
      'site_type',
    ])
    expect(mappingGroup?.children[0]?.columnGroupShow).toBeUndefined()
    expect(mappingGroup?.children[1]?.columnGroupShow).toBe('open')
  })

  it('does not show a property mapping group when there are no mappings', () => {
    const { wrapper } = mountGrid()
    const gridProps = wrapper.findComponent({ name: 'AgGridVue' }).props() as Record<string, unknown>
    const columnDefs = gridProps.columnDefs as Array<ColDef | ColGroupDef>

    expect(columnDefs.some((column) => 'children' in column)).toBe(false)
  })

  it('shows one current ID with its mapping source and verification status', async () => {
    const mappingData: MappingEntityResponse = {
      entity_name: 'site',
      local_key: 'site_code',
      public_id: 'site_id',
      entity_type: 'primary',
      links: {
        A: {
          target_id: 101,
          source: 'reconciliation',
          created_at: '2026-10-30T00:00:00Z',
          committed_at: '2026-10-30T00:00:00Z',
          verified_at: '2026-10-30T00:01:00Z',
          created_by: 'reconciliation',
        },
        B: {
          target_id: 102,
          source: 'reconciliation',
          created_at: '2026-10-30T00:00:00Z',
          committed_at: '2026-10-30T00:00:00Z',
          created_by: 'reconciliation',
        },
        C: {
          target_id: 103,
          source: 'manual',
          created_at: '2026-10-30T00:00:00Z',
          committed_at: '2026-10-30T00:00:00Z',
          created_by: 'user',
        },
        E: {
          target_id: 105,
          source: 'import',
          created_at: '2026-10-30T00:00:00Z',
          committed_at: '2026-10-30T00:00:00Z',
          created_by: 'import',
        },
      },
    }
    const rows = [
      { ...makeRow('A'), site_id: 11 },
      { ...makeRow('B'), site_id: 12 },
      { ...makeRow('C'), site_id: 13 },
      { ...makeRow('D'), site_id: 14, status: 'accepted' as const },
      { ...makeRow('E'), site_id: 15 },
    ]
    const { wrapper } = mountGrid(rows, mappingData)
    await showReviewed(wrapper)

    expect(wrapper.text()).toContain('Accepted · re-accept candidate')
    const columns = wrapper.get('[data-testid="grid-columns"]').text()
    expect(columns).toContain('Current ID')
    expect(columns).toContain('Selected ID')
    expect(columns).not.toContain('Saved row ID')
    expect(columns).not.toContain('Effective ID')
    expect(columns).not.toContain('Effective ID source')
    expect(wrapper.get('[data-testid="current-id"][data-key="A"]').text()).toBe('101')
    expect(wrapper.get('[data-testid="current-id-source"][data-key="A"]').text()).toBe('Reconciled · verified')
    expect(wrapper.get('[data-testid="current-id"][data-key="B"]').text()).toBe('102')
    expect(wrapper.get('[data-testid="current-id-source"][data-key="B"]').text()).toBe('Reconciled · unverified')
    expect(wrapper.get('[data-testid="current-id"][data-key="C"]').text()).toBe('103')
    expect(wrapper.get('[data-testid="current-id-source"][data-key="C"]').text()).toBe('Manual')
    expect(wrapper.get('[data-testid="current-id"][data-key="D"]').text()).toBe('14')
    expect(wrapper.get('[data-testid="current-id-source"][data-key="D"]').text()).toBe('Normalized')
    expect(wrapper.get('[data-testid="current-id-source"][data-key="E"]').text()).toBe('Imported')

    const gridProps = wrapper.findComponent({ name: 'AgGridVue' }).props() as Record<string, unknown>
    const gridRows = gridProps.rowData as Array<Record<string, unknown>>
    const columnDefs = gridProps.columnDefs as ColDef[]
    const currentIdColumn = columnDefs.find((column) => column.field === 'current_id')
    const renderer = currentIdColumn?.cellRenderer
    if (typeof renderer !== 'function') throw new Error('Current ID column renderer is unavailable')

    const renderSourceCell = (localKey: string): HTMLElement => {
      const rowData = gridRows.find((row) => row.local_key_value === localKey)
      if (!rowData) throw new Error(`Grid row ${localKey} is unavailable`)
      return renderer({ value: rowData.current_id, data: rowData } as Parameters<typeof renderer>[0]) as HTMLElement
    }

    const verifiedCell = renderSourceCell('A')
    expect(verifiedCell.querySelector('.current-id-source-icon.mdi-link-variant')).not.toBeNull()
    expect(
      verifiedCell.querySelector('.current-id-source-verification-icon.mdi-check-circle-outline.text-success')
    ).not.toBeNull()

    const unverifiedCell = renderSourceCell('B')
    expect(unverifiedCell.querySelector('.current-id-source-icon.mdi-link-variant')).not.toBeNull()
    expect(
      unverifiedCell.querySelector('.current-id-source-verification-icon.mdi-help-circle-outline.text-warning')
    ).not.toBeNull()

    const manualCell = renderSourceCell('C')
    expect(manualCell.querySelector('.current-id-source-icon.mdi-pencil-outline')).not.toBeNull()
    expect(manualCell.querySelector('.current-id-source-verification-icon')).toBeNull()
    expect(renderSourceCell('D').querySelector('.current-id-source-icon.mdi-table-row')).not.toBeNull()

    const importedCell = renderSourceCell('E')
    expect(importedCell.querySelector('.current-id-source-icon.mdi-database-import-outline')).not.toBeNull()
    expect(importedCell.querySelector('.current-id-source-verification-icon')).toBeNull()
  })

  it('shows the unavailable source icon when mapping data cannot be loaded', () => {
    const { wrapper } = mountGrid()
    const gridProps = wrapper.findComponent({ name: 'AgGridVue' }).props() as Record<string, unknown>
    const rowData = (gridProps.rowData as Array<Record<string, unknown>>)[0]
    const columnDefs = gridProps.columnDefs as ColDef[]
    const currentIdColumn = columnDefs.find((column) => column.field === 'current_id')
    const renderer = currentIdColumn?.cellRenderer
    if (typeof renderer !== 'function') throw new Error('Current ID column renderer is unavailable')

    const cell = renderer({ value: rowData?.current_id, data: rowData } as Parameters<
      typeof renderer
    >[0]) as HTMLElement
    expect(cell.querySelector('.current-id-source-icon.mdi-database-off-outline')).not.toBeNull()
    expect(cell.querySelector('.current-id-source-label')?.textContent).toBe('Unavailable')
  })

  it('hides the source when Current ID is blank, even if a Selected target ID is set', () => {
    const mappingData: MappingEntityResponse = {
      entity_name: 'site',
      local_key: 'site_code',
      public_id: 'site_id',
      entity_type: 'primary',
      links: {},
    }
    const { wrapper } = mountGrid([{ ...makeRow('A'), target_id: 42 }], mappingData)

    expect(wrapper.get('[data-testid="current-id"][data-key="A"]').text()).toBe('')
    expect(wrapper.get('[data-testid="current-id-source"][data-key="A"]').text()).toBe('')

    const gridProps = wrapper.findComponent({ name: 'AgGridVue' }).props() as Record<string, unknown>
    const rowData = (gridProps.rowData as Array<Record<string, unknown>>)[0]
    const columnDefs = gridProps.columnDefs as ColDef[]
    const currentIdColumn = columnDefs.find((column) => column.field === 'current_id')
    const renderer = currentIdColumn?.cellRenderer
    if (typeof renderer !== 'function') throw new Error('Current ID column renderer is unavailable')

    const cell = renderer({ value: rowData?.current_id, data: rowData } as Parameters<
      typeof renderer
    >[0]) as HTMLElement
    expect(cell.querySelector('.current-id-value')?.textContent).toBe('')
    expect(cell.querySelector('.current-id-source-badge')).toBeNull()
  })

  it('displays the local-only decision as New', () => {
    const { wrapper } = mountGrid([{ ...makeRow('A'), status: 'local-only' }])

    expect(wrapper.get('[data-testid="row-status"]').text()).toBe('New')
  })

  it('offers the filters in one dropdown, with labels, counts, icons and colors', () => {
    const { wrapper } = mountGrid()

    expect(filterItems(wrapper).map((item) => [item.value, item.title, item.icon, item.color])).toEqual([
      ['to-review', 'To review (1)', undefined, undefined],
      ['all', 'All (1)', undefined, undefined],
      ['proposed', 'Proposed (1)', 'mdi-lightbulb-outline', 'blue'],
      ['accepted', 'Accepted (0)', 'mdi-check-circle-outline', 'green'],
      ['rejected', 'Rejected (0)', 'mdi-close-circle-outline', 'grey'],
      ['local-only', 'New (0)', 'mdi-home-outline', 'purple'],
      ['unresolved', 'Unresolved (0)', 'mdi-help-circle-outline', 'amber'],
      ['errors', 'Errors (0)', 'mdi-alert-circle-outline', 'red'],
    ])
  })

  it('shows an errors shortcut only when a row has an error', async () => {
    expect(mountGrid().wrapper.find('[data-testid="errors-shortcut"]').exists()).toBe(false)

    const { wrapper } = mountGrid([makeRow('A'), { ...makeRow('B'), errors: ['Bad value'] }])
    const shortcut = wrapper.get('[data-testid="errors-shortcut"]')
    expect(shortcut.text()).toContain('Errors (1)')

    await shortcut.trigger('click')
    expect(shownKeys(wrapper)).toEqual(['B'])
  })

  it('renders decision statuses as icon-only cells with accessible labels and tooltips', () => {
    const { wrapper } = mountGrid()
    const grid = wrapper.findComponent({ name: 'AgGridVue' })
    const columnDefs = grid.props('columnDefs') as ColDef[]
    const statusColumn = columnDefs.find((column) => column.colId === 'status_display')
    const renderer = statusColumn?.cellRenderer
    if (typeof renderer !== 'function') throw new Error('Decision status renderer is unavailable')

    const statuses = [
      { label: 'Proposed', icon: 'mdi-lightbulb-outline', color: 'blue' },
      { label: 'Accepted', icon: 'mdi-check-circle-outline', color: 'green' },
      { label: 'Rejected', icon: 'mdi-close-circle-outline', color: 'grey' },
      { label: 'New', icon: 'mdi-home-outline', color: 'purple' },
      { label: 'Unresolved', icon: 'mdi-help-circle-outline', color: 'amber' },
      { label: 'Needs attention', icon: 'mdi-alert-circle-outline', color: 'red' },
    ]

    for (const status of statuses) {
      const cell = renderer({ value: status.label } as Parameters<typeof renderer>[0]) as HTMLElement
      expect(cell.getAttribute('role')).toBe('img')
      expect(cell.getAttribute('aria-label')).toBe(status.label)
      expect(cell.title).toBe(status.label)
      expect(cell.textContent).toBe('')
      expect(cell.querySelector(`.mdi.${status.icon}.text-${status.color}`)).not.toBeNull()
    }

    const errorCell = renderer({
      value: 'Needs attention',
      data: { errors: ['Missing business key'] },
    } as Parameters<typeof renderer>[0]) as HTMLElement
    expect(errorCell.title).toBe('Missing business key')
    expect(errorCell.getAttribute('aria-label')).toBe('Needs attention')
  })

  it('displays unresolved rows and row-specific errors separately', () => {
    const keylessRow = { site_name: 'Missing key', status: null, errors: ['Missing business key'], candidates: [] }
    const unreviewableRow = { site_name: 'No key or error', status: null, candidates: [] }
    const rows = [
      rowWithoutCandidates('A'),
      keylessRow,
      unreviewableRow,
      { ...makeRow('B'), errors: ['Invalid target value'] },
    ]
    const { wrapper } = mountGrid(rows)

    expect(filterTitle(wrapper, 'unresolved')).toBe('Unresolved (3)')
    expect(filterTitle(wrapper, 'errors')).toBe('Errors (2)')
    expect(wrapper.findAll('[data-testid="row-status"]').map((status) => status.text())).toEqual([
      'Needs attention',
      'Unreviewable',
      'Needs attention',
      'Unresolved',
    ])
    expect(wrapper.findAll('[data-testid="row-errors"]').map((error) => error.text())).toContain('Invalid target value')
  })

  describe('To review filter', () => {
    const rows: ReconciliationPreviewRow[] = [
      { local_key_value: 'none', status: null },
      { local_key_value: 'proposed', status: 'proposed' },
      { local_key_value: 'accepted', status: 'accepted', candidate_id: 'x/1' },
      { local_key_value: 'rejected', status: 'rejected' },
      { local_key_value: 'new', status: 'local-only' },
      { local_key_value: null, status: 'accepted' },
      { local_key_value: 'errors', status: 'rejected', errors: ['Bad value'] },
      { local_key_value: 'invalid-reference', status: 'accepted', errors: ['The saved candidate is invalid'] },
    ]
    const needsReview = ['none', 'proposed', 'new', null, 'errors', 'invalid-reference']

    it('is selected at first, counts its rows and replaces the Hide reviewed switch', async () => {
      const { wrapper } = mountGrid(rows)

      expect(shownKeys(wrapper)).toEqual(needsReview)
      expect(filterTitle(wrapper, 'to-review')).toBe('To review (6)')
      expect(wrapper.text()).not.toContain('Hide reviewed')

      await selectFilter(wrapper, 'all')
      expect(shownKeys(wrapper)).toHaveLength(rows.length)
    })

    it('leaves the other filters to list every row they name', async () => {
      const { wrapper } = mountGrid(rows)

      await selectFilter(wrapper, 'accepted')

      expect(shownKeys(wrapper)).toEqual(['accepted', null, 'invalid-reference'])
      expect(filterTitle(wrapper, 'accepted')).toBe('Accepted (3)')
    })

    it('keeps a reviewed row visible while a decision is staged for it', async () => {
      const { wrapper } = mountGrid(rows)

      await wrapper.setProps({ stagedDecisions: { rejected: { status: 'rejected' } } })

      expect(shownKeys(wrapper)).toContain('rejected')
      expect(shownKeys(wrapper)).not.toContain('accepted')
    })
  })

  it('shows the staged status and target, marked unsaved, while filters keep the saved status', () => {
    const { wrapper } = mountGrid(
      [makeRow('A'), makeRow('B')],
      null,
      {},
      {
        A: { status: 'accepted', id: 'x/105', target_id: 105, name: 'Picked' },
      }
    )

    const staged = statusCell(wrapper, 0)
    expect(staged.getAttribute('aria-label')).toBe('Accepted, unsaved')
    expect(staged.querySelector('.mdi-circle-edit-outline')).not.toBeNull()
    expect(statusCell(wrapper, 1).getAttribute('aria-label')).toBe('Proposed')
    const target = column(wrapper, 'target_id').valueGetter as (params: unknown) => unknown
    expect(target({ data: gridData(wrapper)[0] })).toBe(105)
    const quick = column(wrapper, 'status_display').getQuickFilterText as (params: unknown) => string
    expect(quick({ data: gridData(wrapper)[0] })).toBe('Proposed')
    expect(filterTitle(wrapper, 'proposed')).toBe('Proposed (2)')
  })

  it('replaces only the grid row whose staged decision changed', async () => {
    const { wrapper } = mountGrid([makeRow('A'), makeRow('B')])
    const before = gridData(wrapper)

    await wrapper.setProps({ stagedDecisions: { B: { status: 'rejected' } } })

    expect(gridData(wrapper)[0]).toBe(before[0])
    expect(gridData(wrapper)[1]).not.toBe(before[1])
  })

  it('identifies grid rows by business key, or by position when the key cannot', () => {
    const { wrapper } = mountGrid([makeRow('A'), makeRow('B'), makeRow('B'), { site_name: 'No key' }])

    expect(gridData(wrapper).map((row) => row.row_id)).toEqual(['key:A', 'row:1', 'row:2', 'row:3'])
  })
})

describe('ReconciliationGrid columns', () => {
  const key = 'shapeshifter.reconciliation.columnWidths.p/site'

  function allColumns(wrapper: Wrapper) {
    return columns(wrapper).flatMap((item) => (item as ColGroupDef).children ?? [item]) as ColDef[]
  }

  function byName(wrapper: Wrapper, id: string) {
    return allColumns(wrapper).find((item) => (item.colId ?? item.field) === id)!
  }

  it('starts with narrow columns, whose widths a rebuild does not reset', () => {
    const { wrapper } = mountGrid(undefined, undefined, { place_name: 'place_name' })

    expect(
      [
        'status_display',
        'local_key_value',
        'site_name',
        'place_name',
        'target_id',
        'top_score',
        'current_id',
        'actions',
      ].map((id) => [id, byName(wrapper, id).initialWidth])
    ).toEqual([
      ['status_display', 56],
      ['local_key_value', 130],
      ['site_name', 220],
      ['place_name', 120],
      ['target_id', 100],
      ['top_score', 80],
      ['current_id', 110],
      ['actions', 48],
    ])
    expect(allColumns(wrapper).filter((item) => item.width !== undefined)).toEqual([])
  })

  it('explains every column in its header tooltip, and marks the search label with an icon', () => {
    const { wrapper } = mountGrid()

    expect(allColumns(wrapper).filter((item) => !item.headerTooltip)).toEqual([])
    const label = byName(wrapper, 'site_name')
    expect(label.headerName).toBe('site name')
    expect(label.headerClass).toBe('search-label-header')
    expect(label.headerTooltip).toContain('Search label')
    expect(byName(wrapper, 'target_id').headerName).toBe('Selected ID')
    expect(byName(wrapper, 'target_id').filter).toBe(false)
    expect(byName(wrapper, 'actions').headerClass).toBe('hidden-title-header')
  })

  it('shows Row errors only when a row has an error', async () => {
    const { wrapper } = mountGrid()
    expect(byName(wrapper, 'errors_display').hide).toBe(true)

    await wrapper.setProps({ previewData: [{ ...makeRow('A'), errors: ['Bad value'] }] })
    expect(byName(wrapper, 'errors_display').hide).toBe(false)
  })

  /** The parts of the ag-Grid API that sizing uses. Auto-sizing gives every column the measured width. */
  function fakeApi(measured: number) {
    const widths: Record<string, number> = {}
    const ids = ['status_display', 'local_key_value', 'site_name', 'target_id', 'top_score', 'current_id', 'actions']
    const column = (id: string) => ({ getColId: () => id, getActualWidth: () => widths[id] ?? 100 })
    return {
      widths,
      getColumns: () => ids.map(column),
      getColumn: (id: string) => column(id),
      autoSizeColumns: vi.fn((sized: string[]) => sized.forEach((id) => (widths[id] = measured))),
      applyColumnState: vi.fn(({ state }: { state: Array<{ colId: string; width: number }> }) =>
        state.forEach((item) => (widths[item.colId] = item.width))
      ),
      getDisplayedRowCount: () => 1,
      forEachNode: () => {},
      forEachNodeAfterFilterAndSort: () => {},
    }
  }

  async function mountSized(measured = 1000) {
    const { wrapper } = mountGrid()
    await wrapper.setProps({ widthKey: 'p/site' })
    const api = fakeApi(measured)
    const grid = wrapper.findComponent({ name: 'AgGridVue' })
    grid.vm.$emit('grid-ready', { api })
    grid.vm.$emit('first-data-rendered', { api })
    await flushPromises()
    return { wrapper, grid, api }
  }

  function resize(
    grid: ReturnType<typeof mountSized> extends Promise<infer T> ? T : never,
    width: number,
    source: string
  ) {
    grid.grid.vm.$emit('column-resized', {
      finished: true,
      source,
      columns: [{ getColId: () => 'site_name', getActualWidth: () => width }],
    })
  }

  it('sizes columns to their content once, within limits', async () => {
    storage.clear()
    const { grid, api } = await mountSized()

    expect(api.widths).toMatchObject({ local_key_value: 220, site_name: 320, target_id: 130, top_score: 90 })
    expect(api.widths.status_display).toBeUndefined()
    grid.vm.$emit('first-data-rendered', { api })
    expect(api.autoSizeColumns).toHaveBeenCalledTimes(1)
    expect(storage.has(key)).toBe(false)
  })

  it('saves only a width that the reviewer drags, and restores it', async () => {
    storage.clear()
    const first = await mountSized()
    resize(first, 400, 'flex')
    expect(storage.has(key)).toBe(false)
    resize(first, 400, 'uiColumnResized')
    expect(JSON.parse(storage.get(key)!)).toEqual({ site_name: 400 })

    const second = await mountSized()
    expect(second.api.widths.site_name).toBe(400)
    expect(second.api.widths.target_id).toBe(130)
  })

  it('offers to reset saved widths', async () => {
    storage.clear()
    const sized = await mountSized()
    expect(sized.wrapper.find('[data-testid="reset-column-widths"]').exists()).toBe(false)
    resize(sized, 400, 'uiColumnResized')
    await flushPromises()

    await sized.wrapper.get('[data-testid="reset-column-widths"]').trigger('click')

    expect(storage.has(key)).toBe(false)
    expect(sized.api.widths.site_name).toBe(320)
    expect(sized.wrapper.find('[data-testid="reset-column-widths"]').exists()).toBe(false)
  })

  it('ignores saved widths that cannot be read', async () => {
    storage.clear()
    storage.set(key, 'not json')

    const { api } = await mountSized()

    expect(api.widths.site_name).toBe(320)
  })
})

describe('PreviewMatchedDataDialog', () => {
  it('shows confidence on a 0–100 scale and distinguishes unresolved, unreviewable, and error rows', () => {
    const wrapper = mount(PreviewMatchedDataDialog, {
      props: {
        modelValue: true,
        entitySpec: {
          source: null,
          property_mappings: { site_name: 'site_name' },
          remote: { service_type: 'site' },
          auto_accept_threshold: 0.95,
          review_threshold: 0.7,
          mapping: [],
        },
        previewData: [
          {
            local_key_value: 'zero',
            site_name: 'Zero score',
            status: 'accepted',
            target_id: 1,
            matched_name: 'Zero',
            confidence: 0,
          },
          {
            local_key_value: 'review',
            site_name: 'Review score',
            status: 'accepted',
            target_id: 2,
            matched_name: 'Review',
            confidence: 0.82,
          },
          {
            local_key_value: 'high',
            site_name: 'High score',
            status: 'accepted',
            target_id: 3,
            matched_name: 'High',
            confidence: 1,
          },
          {
            local_key_value: 'unknown',
            site_name: 'Unknown score',
            status: 'accepted',
            target_id: 4,
            matched_name: 'Unknown',
            confidence: null,
          },
          { local_key_value: 'no-candidate', site_name: 'No candidates', status: 'proposed', candidates: [] },
          { site_name: 'Missing business key', status: null, candidates: [] },
          { local_key_value: 'error', site_name: 'Invalid row', status: 'accepted', errors: ['Invalid target value'] },
        ],
      },
      global: { plugins: [vuetify], stubs },
    })

    const rows = wrapper.findAll('tbody tr')
    expect(rows[0]?.text()).toContain('0%')
    expect(rows[1]?.text()).toContain('82%')
    expect(rows[2]?.text()).toContain('100%')
    expect(rows[3]?.text()).toContain('—')
    expect(rows[4]?.find('[aria-label="Unresolved"]').exists()).toBe(true)
    expect(rows[5]?.find('[aria-label="Unreviewable"]').exists()).toBe(true)
    expect(rows[6]?.find('[aria-label="Needs attention"]').exists()).toBe(true)
    expect(rows[6]?.text()).toContain('Invalid target value')
    expect(wrapper.find('[aria-label="Unresolved: 2"]').exists()).toBe(true)
    expect(wrapper.find('[aria-label="Errors: 1"]').exists()).toBe(true)
  })

  it('uses compact rows while keeping row virtualization enabled', () => {
    const { wrapper } = mountGrid()

    const grid = wrapper.get('[data-testid="grid-stub"]')
    // autoHeight would disable virtualization and render every row at once.
    expect(grid.attributes('domlayout')).toBe('normal')
    expect(wrapper.get('[data-testid="grid-row-height"]').text()).toBe('32')
  })

  it('colors no row by its status, so only the active row and group children are marked', () => {
    const { wrapper } = mountGrid()
    const gridProps = wrapper.findComponent({ name: 'AgGridVue' }).vm.$attrs as Record<string, unknown>

    expect(Object.keys(gridProps.rowClassRules as object).sort()).toEqual(['row-active', 'row-group-child'])
  })

  it('shows an accessible state icon and matching row color in the preview dialog', () => {
    const wrapper = mount(PreviewMatchedDataDialog, {
      props: {
        modelValue: true,
        previewData: [{ ...makeRow('A'), status: 'rejected' }],
        entitySpec: null,
      },
      global: { plugins: [vuetify], stubs },
    })

    const status = wrapper.get('[aria-label="Rejected"]')
    expect(status.attributes('title')).toBe('Rejected')
    expect(status.get('[icon="mdi-close-circle-outline"]').attributes('aria-hidden')).toBe('true')
    expect(wrapper.get('tbody tr').classes()).toContain('bg-grey-lighten-5')
  })
})
