<template>
  <div v-if="!rows.length" class="text-caption text-medium-emphasis pa-3">No rows need review.</div>
  <ag-grid-vue
    v-else
    :class="['review-queue-grid', themeClass]"
    :columnDefs="columnDefs"
    :rowData="rows"
    :defaultColDef="defaultColDef"
    :rowHeight="ROW_HEIGHT"
    :headerHeight="32"
    :rowSelection="rowSelection"
    :rowClassRules="rowClassRules"
    :getRowId="getRowId"
    :animateRows="false"
    @grid-ready="onGridReady"
    @row-clicked="onRowClicked"
    @cell-key-down="onCellKeyDown"
  />
</template>

<script setup lang="ts">
import { nextTick, shallowRef, watch } from 'vue'
import { AgGridVue } from 'ag-grid-vue3'
import type {
  CellKeyDownEvent,
  ColDef,
  GridApi,
  GridReadyEvent,
  ICellRendererParams,
  IRowNode,
  RowClassRules,
  RowClickedEvent,
  RowSelectionOptions,
} from 'ag-grid-community'
import { useAgGridTheme } from '@/composables/useAgGridTheme'
import type { ReviewQueueEntry } from './reviewQueue'

import 'ag-grid-community/styles/ag-grid.css'
import 'ag-grid-community/styles/ag-theme-material.css'

interface Props {
  /** Rows in review order, which is the order Previous and Next follow. */
  rows: ReviewQueueEntry[]
  /** Business key of the row being reviewed, or null when there is none. */
  activeKey: string | null
}

const props = defineProps<Props>()

const emit = defineEmits<{
  select: [entry: ReviewQueueEntry]
}>()

const ROW_HEIGHT = 28

const themeClass = useAgGridTheme()
const gridApi = shallowRef<GridApi<ReviewQueueEntry> | null>(null)

/** The label cell also carries the row's test ID. */
function renderLabel(params: ICellRendererParams<ReviewQueueEntry>): HTMLElement {
  const element = document.createElement('span')
  element.dataset.testid = `workspace-row-${params.data?.index}`
  element.textContent = params.data?.label || '(no label)'
  return element
}

function renderStaged(params: ICellRendererParams<ReviewQueueEntry>): HTMLElement {
  const element = document.createElement('span')
  if (params.value) {
    element.className = 'mdi mdi-circle-edit-outline text-primary'
    element.title = 'Unsaved decision'
    element.setAttribute('aria-label', 'Unsaved decision')
  }
  return element
}

function statusText(entry: ReviewQueueEntry): string {
  if (entry.unreviewable) return entry.reason ?? 'Cannot be reviewed'
  return entry.savedStatus ? `saved ${entry.savedStatus}` : ''
}

function textColumn(
  colId: string,
  headerName: string,
  value: (entry: ReviewQueueEntry) => string
): ColDef<ReviewQueueEntry> {
  return {
    colId,
    headerName,
    valueGetter: (params) => (params.data ? value(params.data) : ''),
    tooltipValueGetter: (params) => (params.data ? value(params.data) : ''),
  }
}

const columnDefs: ColDef<ReviewQueueEntry>[] = [
  {
    colId: 'staged',
    headerName: '',
    width: 36,
    minWidth: 36,
    resizable: false,
    cellStyle: { padding: '0 8px' },
    valueGetter: (params) => params.data?.staged ?? false,
    cellRenderer: renderStaged,
  },
  {
    ...textColumn('label', 'Label', (entry) => entry.label || '(no label)'),
    cellRenderer: renderLabel,
    flex: 3,
    minWidth: 110,
  },
  { ...textColumn('key', 'Key', (entry) => entry.key ?? '—'), flex: 2, minWidth: 80 },
  { ...textColumn('status', 'Status', statusText), flex: 2, minWidth: 80 },
]

/** Sorting stays off so the visible order matches Previous and Next. */
const defaultColDef: ColDef<ReviewQueueEntry> = {
  resizable: true,
  sortable: false,
  editable: false,
  suppressMovable: true,
  cellStyle: { padding: '0 8px' },
  // Alt shortcuts belong to the workspace. Space would deselect the active row.
  suppressKeyboardEvent: (params) => params.event.altKey || params.event.key === ' ',
}

/** The workspace owns the selection, so a click only reports the row. */
const rowSelection: RowSelectionOptions<ReviewQueueEntry> = {
  mode: 'singleRow',
  enableClickSelection: false,
  checkboxes: false,
  isRowSelectable: (node) => !node.data?.unreviewable,
}

const rowClassRules: RowClassRules<ReviewQueueEntry> = {
  'review-queue-row--unreviewable': (params) => Boolean(params.data?.unreviewable),
}

function getRowId(params: { data: ReviewQueueEntry }): string {
  return params.data.key ?? `row-${params.data.index}`
}

function findNode(key: string | null): IRowNode<ReviewQueueEntry> | null {
  if (!key) return null
  return gridApi.value?.getRowNode(key) ?? null
}

/** Select the active row and scroll it into view. */
function showActiveRow() {
  const api = gridApi.value
  if (!api) return
  const node = findNode(props.activeKey)
  if (!node) {
    api.deselectAll()
    return
  }
  if (!node.isSelected()) node.setSelected(true, true)
  api.ensureNodeVisible(node)
}

/** Move keyboard focus to the row with this business key. */
function focusRow(key: string) {
  const node = findNode(key)
  if (!node || node.rowIndex === null) return
  gridApi.value?.ensureIndexVisible(node.rowIndex)
  gridApi.value?.setFocusedCell(node.rowIndex, 'label')
}

function select(entry: ReviewQueueEntry | undefined) {
  if (entry && !entry.unreviewable) emit('select', entry)
}

function onRowClicked(event: RowClickedEvent<ReviewQueueEntry>) {
  select(event.data)
}

function onCellKeyDown(event: CellKeyDownEvent<ReviewQueueEntry>) {
  const key = event.event as KeyboardEvent | null | undefined
  if (!key || key.altKey || key.ctrlKey || key.metaKey) return
  if (key.key !== 'Enter' && key.key !== ' ') return
  key.preventDefault()
  select(event.data)
}

function onGridReady(event: GridReadyEvent<ReviewQueueEntry>) {
  gridApi.value = event.api
  showActiveRow()
}

watch(() => props.activeKey, showActiveRow)

// Changed rows can add or replace row nodes, so restore the selection afterwards.
watch(
  () => props.rows,
  async () => {
    await nextTick()
    showActiveRow()
  }
)

// The grid is removed while there are no rows; its API must not be used after that.
watch(
  () => props.rows.length === 0,
  (empty) => {
    if (empty) gridApi.value = null
  }
)

defineExpose({ focusRow })
</script>

<style scoped>
.review-queue-grid {
  width: 100%;
  height: min(70vh, 600px);
  min-height: 260px;
  --ag-selected-row-background-color: rgba(var(--v-theme-primary), 0.24);
}

.review-queue-grid :deep(.ag-header-cell) {
  padding: 0 8px;
}

.review-queue-grid :deep(.ag-row) {
  cursor: pointer;
}

.review-queue-grid :deep(.review-queue-row--unreviewable) {
  cursor: default;
  opacity: 0.6;
}
</style>
