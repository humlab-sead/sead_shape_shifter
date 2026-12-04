<template>
  <ag-grid-vue
    :class="['selection-browse-grid', themeClass]"
    :columnDefs="columnDefs"
    :rowData="items"
    :defaultColDef="defaultColDef"
    :rowHeight="ROW_HEIGHT"
    :headerHeight="36"
    :rowSelection="rowSelection"
    :getRowId="getRowId"
    :animateRows="false"
    :suppressNoRowsOverlay="true"
    :domLayout="'normal'"
    @grid-ready="onGridReady"
    @row-clicked="onRowClicked"
  />
</template>

<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { AgGridVue } from 'ag-grid-vue3'
import type { ColDef, GridApi, GridReadyEvent, RowClickedEvent, RowSelectionOptions } from 'ag-grid-community'
import type { SelectionDisplayField, SelectionRecord } from '@/types/reconciliation'
import { useAgGridTheme } from '@/composables/useAgGridTheme'
import { selectionFieldValue } from '@/utils/selectionRecord'

import 'ag-grid-community/styles/ag-grid.css'
import 'ag-grid-community/styles/ag-theme-material.css'

interface Props {
  /** Records to show. The caller filters and orders them before passing them in. */
  items: SelectionRecord[]
  /** Display fields to render, in their declared order. */
  columns: SelectionDisplayField[]
  /** Record ID of the current selection, or null when nothing is selected. */
  selectedId: string | null
  /** For search results: how the records matched. Adds a score or match column. */
  matchMode?: 'ranked' | 'exact'
}

const props = defineProps<Props>()

const emit = defineEmits<{
  select: [record: SelectionRecord]
}>()

const ROW_HEIGHT = 32

const gridApi = ref<GridApi<SelectionRecord> | null>(null)

const themeClass = useAgGridTheme()

/** Numeric IDs stay narrow so the text columns get the remaining width. */
function sizingFor(field: string): ColDef<SelectionRecord> {
  if (field === 'target_id') return { width: 110, type: 'numericColumn' }
  if (field === 'name') return { flex: 1, minWidth: 180 }
  if (field === 'description') return { flex: 2, minWidth: 240 }
  return { flex: 1, minWidth: 140 }
}

function matchColumn(mode: 'ranked' | 'exact'): ColDef<SelectionRecord> {
  if (mode === 'exact') return { colId: 'match', headerName: 'Match', width: 130, valueGetter: () => 'exact match' }
  return {
    colId: 'score',
    headerName: 'Score',
    width: 110,
    type: 'numericColumn',
    valueGetter: (params) => params.data?.score ?? null,
  }
}

const fieldColumns = computed<ColDef<SelectionRecord>[]>(() =>
  props.columns.map((column) => ({
    headerName: column.label,
    colId: column.name,
    valueGetter: (params) => (params.data ? selectionFieldValue(params.data, column.name) : null),
    ...sizingFor(column.name),
    // Descriptions are the column most likely to be clipped, so name them in a tooltip.
    ...(column.name === 'description'
      ? { tooltipValueGetter: (params: { value?: unknown }) => (params.value == null ? '' : String(params.value)) }
      : {}),
  }))
)

const columnDefs = computed<ColDef<SelectionRecord>[]>(() =>
  props.matchMode ? [...fieldColumns.value, matchColumn(props.matchMode)] : fieldColumns.value
)

const defaultColDef: ColDef<SelectionRecord> = {
  resizable: true,
  sortable: true,
  filter: false,
  editable: false,
  suppressMovable: true,
}

/**
 * Select the whole row on a single click.
 *
 * `enableSelection` rather than `true`: clicking the current row keeps it
 * selected instead of toggling the choice off, so the Stage selected action
 * never loses its target because the reviewer clicked the row twice.
 */
const rowSelection: RowSelectionOptions<SelectionRecord> = {
  mode: 'singleRow',
  enableClickSelection: 'enableSelection',
  checkboxes: false,
}

function getRowId(params: { data: SelectionRecord }): string {
  return params.data.id
}

/** Mirror the parent's choice into the grid so keyboard and screen-reader state agree. */
function syncGridSelection(selectedId: string | null) {
  const api = gridApi.value
  if (!api) return
  if (!selectedId) {
    api.deselectAll()
    return
  }
  const node = api.getRowNode(selectedId)
  if (node && !node.isSelected()) node.setSelected(true, true)
}

function onGridReady(event: GridReadyEvent<SelectionRecord>) {
  gridApi.value = event.api
  syncGridSelection(props.selectedId)
}

function onRowClicked(event: RowClickedEvent<SelectionRecord>) {
  if (event.data) emit('select', event.data)
}

watch(
  () => props.selectedId,
  (selectedId) => syncGridSelection(selectedId)
)

// New row data creates new row nodes, so restore the parent's choice afterwards.
watch(
  () => props.items,
  async () => {
    await nextTick()
    syncGridSelection(props.selectedId)
  }
)
</script>

<style scoped>
/*
 * The container sets the height. A bounded height keeps row virtualization on; without it ag-Grid renders every
 * row, and the page scrolls once more as the record count grows.
 */
.selection-browse-grid {
  width: 100%;
  height: 100%;
  /* Derived from the theme so the full-row highlight stays readable in both modes. */
  --ag-selected-row-background-color: rgba(var(--v-theme-primary), 0.16);
}
</style>
