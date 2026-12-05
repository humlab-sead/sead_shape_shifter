<template>
  <div class="reconciliation-grid">
    <div class="reconciliation-filters d-flex align-center flex-wrap mb-2">
      <!-- First in the row, so it stays near the checkbox column when the filter row wraps. -->
      <v-btn
        v-if="groupingAvailable && selectedKeys.length"
        data-testid="group-under"
        size="small"
        variant="tonal"
        color="primary"
        @click="emit('group-under', selectedKeys)"
      >
        Group under… ({{ selectedKeys.length }})
      </v-btn>
      <v-tooltip v-else-if="!groupingAvailable && groupingUnavailableReason" location="bottom" max-width="360">
        <template #activator="{ props: reasonProps }">
          <v-btn
            v-bind="reasonProps"
            data-testid="grouping-unavailable"
            icon="mdi-information-outline"
            variant="text"
            size="small"
            :aria-label="groupingUnavailableReason"
          />
        </template>
        {{ groupingUnavailableReason }}
      </v-tooltip>
      <v-select
        v-model="statusFilter"
        data-testid="status-filter"
        class="status-filter-select"
        :items="filterItems"
        aria-label="Filter rows by status"
        density="compact"
        variant="outlined"
        hide-details
      >
        <template #selection="{ item }">
          <v-icon v-if="item.raw.icon" :icon="item.raw.icon" :color="item.raw.color" size="small" class="me-2" />
          {{ item.raw.title }}
        </template>
        <template #item="{ props: itemProps, item }">
          <v-list-item
            v-bind="itemProps"
            :data-testid="`status-filter-${item.raw.value}`"
            :class="{ 'status-filter-empty': item.raw.count === 0 }"
          >
            <template #prepend>
              <!-- The empty icon keeps the labels in one column. -->
              <v-icon :icon="item.raw.icon ?? 'mdi-blank'" :color="item.raw.color" size="small" aria-hidden="true" />
            </template>
          </v-list-item>
        </template>
      </v-select>

      <!-- Errors would otherwise be visible only inside the closed dropdown. -->
      <v-chip
        v-if="stats.errors"
        data-testid="errors-shortcut"
        :color="RECONCILIATION_STATUS_PRESENTATION.errors.color"
        :prepend-icon="RECONCILIATION_STATUS_PRESENTATION.errors.icon"
        size="small"
        variant="tonal"
        title="Show the rows with errors"
        @click="statusFilter = 'errors'"
      >
        Errors ({{ stats.errors }})
      </v-chip>

      <v-text-field
        v-model="searchQuery"
        data-testid="reconciliation-search"
        class="reconciliation-search"
        prepend-inner-icon="mdi-magnify"
        placeholder="Search rows..."
        density="compact"
        variant="outlined"
        clearable
        hide-details
      />

      <span class="text-caption" data-testid="row-count">{{ displayedRowCount }} of {{ previewData.length }} rows</span>

      <v-btn
        v-if="hasSavedWidths"
        data-testid="reset-column-widths"
        icon="mdi-arrow-expand-horizontal"
        variant="text"
        size="small"
        aria-label="Reset column widths"
        title="Reset column widths"
        @click="resetColumnWidths"
      />

      <v-spacer />

      <!-- Move the row under review, in the order the grid shows. -->
      <div class="d-flex align-center">
        <v-btn
          data-testid="grid-previous"
          variant="text"
          size="small"
          :disabled="!canGoPrevious"
          @click="emit('previous')"
        >
          Previous
        </v-btn>
        <v-btn data-testid="grid-next" variant="text" size="small" :disabled="!canGoNext" @click="emit('next')">
          Next
        </v-btn>
      </div>
    </div>

    <div ref="gridContainer" @click="handleGridClick">
      <ag-grid-vue
        :class="['reconciliation-ag-grid', themeClass]"
        :style="gridHeight === null ? undefined : { height: `${gridHeight}px` }"
        :columnDefs="columnDefs"
        :rowData="gridData"
        :defaultColDef="defaultColDef"
        :rowHeight="32"
        :rowClassRules="rowClassRules"
        :rowSelection="rowSelection"
        :selectionColumnDef="selectionColumnDef"
        :getRowId="getRowId"
        :postSortRows="postSortRows"
        :animateRows="false"
        :quickFilterText="appliedSearchQuery"
        :tooltipShowDelay="500"
        @grid-ready="onGridReady"
        @first-data-rendered="onFirstDataRendered"
        @column-resized="onColumnResized"
        @filter-changed="onFilterChanged"
        @model-updated="onFilterChanged"
        @row-clicked="onRowClicked"
        @cell-key-down="onCellKeyDown"
        @selection-changed="onSelectionChanged"
        :domLayout="'normal'"
      />
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { AgGridVue } from 'ag-grid-vue3'
import type {
  CellKeyDownEvent,
  ColDef,
  ColGroupDef,
  ColumnResizedEvent,
  FirstDataRenderedEvent,
  GridApi,
  GridReadyEvent,
  ICellRendererParams,
  PostSortRowsParams,
  RowClassParams,
  RowClickedEvent,
  RowSelectionOptions,
} from 'ag-grid-community'
import type {
  EntityResolutionSet,
  MappingLink,
  MappingEntityResponse,
  ReconciliationPreviewRow,
  StagedDecision,
} from '@/types'
import { useFillViewportHeight } from '@/composables/useFillViewportHeight'
import { useAgGridTheme } from '@/composables/useAgGridTheme'
import {
  AUTO_SIZE_LIMITS,
  clearColumnWidths,
  PROPERTY_LIMITS,
  readColumnWidths,
  saveColumnWidths,
  SEARCH_LABEL_LIMITS,
  type ColumnWidths,
} from '@/utils/reconciliationColumnWidths'
import { hasCatalogEntry } from '@/utils/reconciliationDecision'
import { buildGroupIndex, orderByGroup, rowLabel } from '@/utils/reconciliationGroups'
import { isHiddenWhenReviewed, rowKey, topCandidateScore } from '@/utils/reconciliationReview'
import { getReconciliationStatusPresentation, RECONCILIATION_STATUS_PRESENTATION } from './reconciliationHelp'

import 'ag-grid-community/styles/ag-grid.css'
import 'ag-grid-community/styles/ag-theme-material.css'

interface Props {
  entitySpec: EntityResolutionSet | null
  previewData: ReconciliationPreviewRow[]
  mappingData: MappingEntityResponse | null
  targetField: string
  loading?: boolean
  /** Names the place where column widths are saved. Without it they last for this visit only. */
  widthKey?: string | null
  canGoPrevious?: boolean
  canGoNext?: boolean
  /** Decisions staged but not saved, by business key. */
  stagedDecisions?: Record<string, StagedDecision>
  /** Position in the preview rows of the row being reviewed. */
  activeIndex?: number | null
  /** True when rows can be selected and grouped. */
  groupingAvailable?: boolean
  groupingUnavailableReason?: string | null
}

interface CurrentIdSource {
  label: string
  description: string
  icon: string
  verificationIcon?: string
  verificationColor?: 'success' | 'warning'
}

const props = withDefaults(defineProps<Props>(), {
  loading: false,
  widthKey: null,
  canGoPrevious: false,
  canGoNext: false,
  stagedDecisions: () => ({}),
  activeIndex: null,
  groupingAvailable: false,
  groupingUnavailableReason: null,
})

const emit = defineEmits<{
  previous: []
  next: []
  select: [index: number]
  'order-changed': [indexes: number[]]
  'remove-saved-entry': [row: ReconciliationPreviewRow]
  'group-under': [keys: string[]]
}>()

/** Below this height the grid is too small to use, and the page scrolls instead. */
const MIN_GRID_HEIGHT = 240

/** The column that ag-Grid adds for the selection checkboxes. */
const SELECTION_COLUMN_ID = 'ag-Grid-ControlsColumn'

/** The staged changes that give a row a status. Staged group changes do not. */
const STAGED_STATUS_LABELS: Partial<Record<StagedDecision['status'], string>> = {
  accepted: 'Accepted',
  'local-only': 'New',
  rejected: 'Rejected',
}

const gridContainer = ref<HTMLElement | null>(null)
const gridHeight = useFillViewportHeight(gridContainer, MIN_GRID_HEIGHT)
const gridApi = ref<GridApi | null>(null)
type StatusFilter = 'to-review' | 'all' | 'proposed' | 'accepted' | 'rejected' | 'local-only' | 'unresolved' | 'errors'
const statusFilter = ref<StatusFilter>('to-review')
const searchQuery = ref('')
const appliedSearchQuery = ref('')
const displayedRowCount = ref(0)

const themeClass = useAgGridTheme()

const defaultColDef: ColDef = {
  resizable: true,
  sortable: true,
  filter: true,
  editable: false,
  // Alt shortcuts belong to the review view. Without grouping there is no selection, and Space reviews the row.
  suppressKeyboardEvent: (params) => params.event.altKey || (!props.groupingAvailable && params.event.key === ' '),
}

/** Rows are selected with checkboxes, to group them. A click on a row only reviews it. */
const rowSelection = computed<RowSelectionOptions | undefined>(() =>
  props.groupingAvailable
    ? {
        mode: 'multiRow',
        checkboxes: true,
        headerCheckbox: true,
        selectAll: 'filtered',
        enableClickSelection: false,
        isRowSelectable: (node) => {
          const row = node.data ? props.previewData[(node.data as GridRow).row_index] : undefined
          return Boolean(row && groups.value.canSelect(row))
        },
      }
    : undefined
)

/** Without this the checkbox column comes after the pinned columns, in the middle of the grid. */
const selectionColumnDef: ColDef = { pinned: 'left' }

const selectedKeys = shallowRef<string[]>([])

function getCurrentIdSource(link: MappingLink | undefined, mappingAvailable: boolean): CurrentIdSource {
  if (!mappingAvailable) {
    return {
      label: 'Unavailable',
      description: 'The mapping sidecar could not be loaded, so the current ID cannot be confirmed.',
      icon: 'mdi-database-off-outline',
    }
  }
  if (!link?.committed_at) {
    return {
      label: 'Normalized',
      description: 'No committed mapping link overrides the normalized row ID.',
      icon: 'mdi-table-row',
    }
  }
  if (link.source === 'manual') {
    return {
      label: 'Manual',
      description: 'This trusted manual link was not checked.',
      icon: 'mdi-pencil-outline',
    }
  }
  if (link.source === 'reconciliation') {
    return link.verified_at
      ? {
          label: 'Reconciled · verified',
          description: `Verified at ${link.verified_at}.`,
          icon: 'mdi-link-variant',
          verificationIcon: 'mdi-check-circle-outline',
          verificationColor: 'success',
        }
      : {
          label: 'Reconciled · unverified',
          description: 'This reconciled link has not been verified.',
          icon: 'mdi-link-variant',
          verificationIcon: 'mdi-help-circle-outline',
          verificationColor: 'warning',
        }
  }
  return {
    label: 'Imported',
    description: 'This imported mapping was not checked.',
    icon: 'mdi-database-import-outline',
  }
}

function hasDisplayableId(value: unknown): boolean {
  return value != null && String(value).trim() !== ''
}

/** Grid row IDs by preview position: the business key, or the position when the key cannot identify the row. */
const rowIds = computed(() => {
  const counts = new Map<string, number>()
  for (const row of props.previewData) {
    const key = rowKey(row)
    if (key) counts.set(key, (counts.get(key) ?? 0) + 1)
  }
  return props.previewData.map((row, index) => {
    const key = rowKey(row)
    return key && counts.get(key) === 1 ? `key:${key}` : `row:${index}`
  })
})

const baseRows = computed(() =>
  props.previewData.map((row, index) => {
    const sidecarLink = row.local_key_value ? props.mappingData?.links[row.local_key_value] : undefined
    const committedLink = sidecarLink?.committed_at ? sidecarLink : undefined
    const savedRowId = props.mappingData ? row[props.mappingData.public_id] : null
    const currentId = props.mappingData ? (committedLink?.target_id ?? savedRowId) : null
    const currentIdSource = getCurrentIdSource(committedLink, Boolean(props.mappingData))
    const hasCurrentId = hasDisplayableId(currentId)
    const showCurrentIdSource = hasCurrentId || !props.mappingData
    return {
      ...row,
      row_index: index,
      row_id: rowIds.value[index]!,
      staged: null as StagedDecision | null,
      current_id: currentId,
      current_id_source_label: showCurrentIdSource ? currentIdSource.label : null,
      current_id_source_description: showCurrentIdSource ? currentIdSource.description : null,
      current_id_source_icon: showCurrentIdSource ? currentIdSource.icon : null,
      current_id_source_verification_icon: showCurrentIdSource ? (currentIdSource.verificationIcon ?? null) : null,
      current_id_source_verification_color: showCurrentIdSource ? (currentIdSource.verificationColor ?? null) : null,
      status_display: formatStatus(row),
      top_score: topCandidateScore(row),
      errors_display: row.errors?.join('; ') ?? '',
    }
  })
)

type BaseRow = (typeof baseRows.value)[number]

/** A preview row with its staged change and its place in a group. */
type GridRow = BaseRow & {
  staged: StagedDecision | null
  /** The key of the parent of a child row. */
  group_parent_key: string | null
  /** The parent row of a child row, when it is in the source rows. */
  parent: BaseRow | null
  parent_staged: StagedDecision | null
  parent_label: string | null
  child_count: number
}

const groups = computed(() => buildGroupIndex(props.previewData, props.stagedDecisions))

const baseRowsByKey = computed(() => {
  const rows = new Map<string, BaseRow>()
  for (const row of baseRows.value) {
    if (row.row_id.startsWith('key:')) rows.set(row.row_id.slice('key:'.length), row)
  }
  return rows
})

const GROUP_FIELDS = ['staged', 'group_parent_key', 'parent', 'parent_staged', 'parent_label', 'child_count'] as const

/** Only rows whose staged change or group changed get a new object, so that staging updates just those grid rows. */
const rowCache = new WeakMap<BaseRow, GridRow>()

const gridRows = computed(() => {
  const index = groups.value
  return baseRows.value.map((row): GridRow => {
    const key = rowKey(row)
    // A repeated key cannot identify a row, so such rows are never part of a group.
    const grouped = Boolean(key && row.row_id === `key:${key}`)
    const parentKey = grouped ? index.parentOf(key!) : null
    const parent = parentKey ? (baseRowsByKey.value.get(parentKey) ?? null) : null
    const next: GridRow = {
      ...row,
      staged: key ? (props.stagedDecisions[key] ?? null) : null,
      group_parent_key: parentKey,
      parent,
      parent_staged: parentKey ? (props.stagedDecisions[parentKey] ?? null) : null,
      parent_label: parentKey ? rowLabel(parent ?? undefined, props.targetField, parentKey) : null,
      child_count: grouped ? index.children(key!).length : 0,
    }
    const cached = rowCache.get(row)
    if (cached && GROUP_FIELDS.every((field) => cached[field] === next[field])) return cached
    rowCache.set(row, next)
    return next
  })
})

/** The row whose decision and status apply: the parent of a child, else the row itself. */
function statusRow(row: GridRow): BaseRow {
  return row.parent ?? row
}

function shownStatus(row: GridRow): string {
  const staged = row.parent ? row.parent_staged : row.staged
  return (staged ? STAGED_STATUS_LABELS[staged.status] : undefined) ?? statusRow(row).status_display
}

function hasUnsavedStatus(row: GridRow): boolean {
  return Boolean(row.staged || (row.parent && row.parent_staged))
}

/** The search label, with the parent of a child row or the number of children of a parent row. */
function renderLabel(params: ICellRendererParams<GridRow>): HTMLElement {
  const cell = document.createElement('span')
  const row = params.data
  const label = document.createElement('span')
  if (row?.group_parent_key) label.className = 'group-child-label'
  label.textContent = params.value == null ? '' : String(params.value)
  cell.append(label)
  const note = row?.group_parent_key
    ? `Grouped under ${row.parent_label}`
    : row?.child_count
      ? `${row.child_count} grouped`
      : null
  if (note) {
    const detail = document.createElement('span')
    detail.className = row?.group_parent_key ? 'group-note' : 'group-count'
    detail.textContent = note
    cell.append(detail)
    cell.title = `${label.textContent} · ${note}`
  }
  return cell
}

function renderStatus(params: ICellRendererParams<GridRow>): HTMLElement | string {
  const label = typeof params.value === 'string' ? params.value : ''
  const presentation = getReconciliationStatusPresentation(label)
  if (!presentation) return label

  const staged = Boolean(params.data && hasUnsavedStatus(params.data))
  const status = document.createElement('span')
  status.className = 'reconciliation-status-icon'
  status.setAttribute('role', 'img')
  status.setAttribute('aria-label', staged ? `${label}, unsaved` : label)
  const errorMessage = params.data?.errors?.join('; ')
  status.title = staged ? `${label}, unsaved` : label === 'Needs attention' && errorMessage ? errorMessage : label

  const icon = document.createElement('span')
  icon.className = `mdi ${presentation.icon} text-${presentation.color}`
  icon.setAttribute('aria-hidden', 'true')
  status.append(icon)
  if (staged) {
    const unsaved = document.createElement('span')
    unsaved.className = 'mdi mdi-circle-edit-outline text-primary reconciliation-unsaved-icon'
    unsaved.setAttribute('aria-hidden', 'true')
    status.append(unsaved)
  }
  return status
}

function renderActions(params: ICellRendererParams<GridRow>): HTMLElement | string {
  const row = params.data
  if (!row) return ''
  const key = rowKey(row)
  const hasSidecarEntry = Boolean(
    key &&
    (props.mappingData?.links[key] ||
      props.mappingData?.local_only_approvals?.[key] ||
      props.mappingData?.aliases?.[key])
  )
  if (!hasCatalogEntry(row.status, row.notes) && !hasSidecarEntry) return ''
  const label = "Clear this row's saved decision or sidecar mapping"
  const button = document.createElement('button')
  button.type = 'button'
  button.className = 'remove-saved-entry-btn'
  button.dataset.action = 'remove-saved-entry'
  button.dataset.index = String(row.row_index)
  button.setAttribute('aria-label', label)
  button.title = label
  button.disabled = !key || props.loading
  const icon = document.createElement('span')
  icon.className = 'mdi mdi-delete-outline row-action-icon'
  icon.setAttribute('aria-hidden', 'true')
  button.append(icon)
  return button
}

function cellTooltip(params: { value?: unknown }): string {
  return params.value == null ? '' : String(params.value)
}

const hasRowErrors = computed(() => props.previewData.some((row) => row.errors?.length))

const columnDefs = computed<(ColDef | ColGroupDef)[]>(() => {
  if (!props.entitySpec) return []

  const columns: (ColDef | ColGroupDef)[] = [
    {
      colId: 'status_display',
      // Wide enough for the icon and the unsaved mark. The title is hidden but still names the column.
      headerName: 'Review status',
      headerTooltip: 'Review status',
      headerClass: 'hidden-title-header',
      initialWidth: 56,
      pinned: 'left',
      filter: false,
      valueGetter: (params) => (params.data ? shownStatus(params.data) : ''),
      // The text filter keeps matching the saved status while another one is staged.
      getQuickFilterText: (params) => (params.data ? statusRow(params.data).status_display : ''),
      // A staged status can read the same as the saved one, and the unsaved mark must still appear.
      equals: () => false,
      cellRenderer: renderStatus,
    },
    {
      field: 'local_key_value',
      headerName: 'Business key',
      headerTooltip: 'Business key: built from the entity keys. Your decision is saved against it.',
      pinned: 'left',
      initialWidth: 130,
      tooltipValueGetter: cellTooltip,
    },
    {
      field: props.targetField,
      headerName: props.targetField.replace(/_/g, ' '),
      headerTooltip: `${props.targetField.replace(/_/g, ' ')} (Search label): the value used to find candidates.`,
      // Shows the Find Candidates icon before the title.
      headerClass: 'search-label-header',
      pinned: 'left',
      initialWidth: 220,
      tooltipValueGetter: cellTooltip,
      // The group text changes while the label does not.
      equals: () => false,
      cellRenderer: renderLabel,
    },
  ]

  const mappedColumns = [...new Set(Object.values(props.entitySpec.property_mappings))].filter(
    (column) => column !== props.targetField
  )
  if (mappedColumns.length > 0) {
    columns.push({
      headerName: 'Property mappings',
      groupId: 'property-mappings',
      openByDefault: false,
      children: mappedColumns.map(
        (column, index): ColDef => ({
          field: column,
          headerName: column.replace(/_/g, ' '),
          headerTooltip: `${column.replace(/_/g, ' ')}: a mapped value that the reconciliation specification uses.`,
          initialWidth: 120,
          tooltipValueGetter: cellTooltip,
          columnGroupShow: index === 0 ? undefined : 'open',
        })
      ),
    })
  }

  columns.push(
    {
      colId: 'target_id',
      headerName: 'Selected ID',
      headerTooltip: 'Selected ID: the staged or saved target ID. It does not become the current ID until exported.',
      initialWidth: 100,
      filter: false,
      valueGetter: (params) =>
        params.data?.staged?.status === 'accepted' ? params.data.staged.target_id : params.data?.target_id,
    },
    {
      field: 'top_score',
      headerName: 'Score',
      headerTooltip: 'Score: the highest score among the cached candidates. A score does not accept a candidate.',
      filter: false,
      initialWidth: 80,
      valueFormatter: (params) => (params.value == null ? '' : `${Math.round(params.value)}%`),
    },
    {
      field: 'current_id',
      headerName: 'Current ID',
      headerTooltip: 'Current ID: the ID that normalization uses now. The icons show where it comes from.',
      filter: false,
      initialWidth: 110,
      cellRenderer: (params: ICellRendererParams) => {
        const cell = document.createElement('div')
        cell.className = 'current-id-cell'

        const id = document.createElement('span')
        id.className = 'current-id-value'
        id.textContent = params.value == null ? '' : String(params.value)
        cell.append(id)

        const source = params.data?.current_id_source_label
        if (typeof source === 'string') {
          const badge = document.createElement('span')
          badge.className = 'current-id-source-badge'
          const sourceIcon = params.data?.current_id_source_icon
          if (typeof sourceIcon === 'string') {
            const icon = document.createElement('span')
            icon.className = `mdi ${sourceIcon} current-id-source-icon`
            icon.setAttribute('aria-hidden', 'true')
            badge.append(icon)
          }
          const verificationIcon = params.data?.current_id_source_verification_icon
          if (typeof verificationIcon === 'string') {
            const icon = document.createElement('span')
            const verificationColor = params.data?.current_id_source_verification_color
            const colorClass = typeof verificationColor === 'string' ? ` text-${verificationColor}` : ''
            icon.className = `mdi ${verificationIcon} current-id-source-verification-icon${colorClass}`
            icon.setAttribute('aria-hidden', 'true')
            badge.append(icon)
          }
          const label = document.createElement('span')
          label.className = 'current-id-source-label'
          label.textContent = source
          badge.append(label)
          const description = params.data?.current_id_source_description
          if (typeof description === 'string') {
            badge.title = `${source}: ${description}`
            badge.setAttribute('aria-label', `${source}: ${description}`)
          }
          cell.append(badge)
        }
        return cell
      },
    },
    {
      field: 'errors_display',
      headerName: 'Row errors',
      headerTooltip: 'Row errors: problems reported for the row.',
      initialWidth: 240,
      hide: !hasRowErrors.value,
      tooltipValueGetter: cellTooltip,
    },
    {
      colId: 'actions',
      headerName: 'Actions',
      headerTooltip: 'Actions',
      headerClass: 'hidden-title-header',
      initialWidth: 48,
      pinned: 'right',
      sortable: false,
      filter: false,
      // The button depends on the saved decision and the sidecar, which are not the cell value.
      equals: () => false,
      cellRenderer: renderActions,
    }
  )

  return columns
})

const rowClassRules: Record<string, (params: RowClassParams) => boolean> = {
  'row-group-child': (params) => Boolean(params.data?.group_parent_key),
  'row-active': (params) => props.activeIndex !== null && params.data?.row_index === props.activeIndex,
}

/** A child follows its parent, so both are filtered and sorted together. */
function groupId(row: GridRow): string {
  return row.parent?.row_id ?? row.row_id
}

/** The rows still to be reviewed. */
const rowsToReview = computed(() => {
  // A group stays whole while one of its members has a staged change or a row error.
  const open = new Set(gridRows.value.filter((row) => row.staged || row.errors?.length).map(groupId))
  return gridRows.value.filter(
    (row) =>
      open.has(groupId(row)) ||
      !isHiddenWhenReviewed(statusRow(row), Boolean(row.parent ? row.parent_staged : row.staged))
  )
})

/** The rows of the selected status filter. Text search is delegated to ag-Grid quick filtering. */
const gridData = computed(() => {
  const filter = statusFilter.value
  let rows = filter === 'to-review' ? rowsToReview.value : gridRows.value
  if (filter === 'errors') rows = rows.filter((row) => Boolean(row.errors?.length))
  else if (filter === 'unresolved') rows = rows.filter((row) => isUnresolved(statusRow(row)))
  else if (filter !== 'all' && filter !== 'to-review') rows = rows.filter((row) => statusRow(row).status === filter)
  return orderByGroup(
    rows,
    (row) => row.row_id,
    (row) => row.parent?.row_id ?? null
  )
})

function isUnresolved(row: ReconciliationPreviewRow): boolean {
  return !row.local_key_value || row.status == null || (row.status === 'proposed' && !row.candidates?.length)
}

/** One pass over the rows instead of six separate filter passes. */
const stats = computed(() => {
  const counts = { proposed: 0, accepted: 0, rejected: 0, localOnly: 0, unresolved: 0, errors: 0 }
  for (const row of gridRows.value) {
    const { status } = statusRow(row)
    if (status === 'proposed') counts.proposed += 1
    else if (status === 'accepted') counts.accepted += 1
    else if (status === 'rejected') counts.rejected += 1
    else if (status === 'local-only') counts.localOnly += 1
    if (isUnresolved(statusRow(row))) counts.unresolved += 1
    if (row.errors?.length) counts.errors += 1
  }
  return counts
})

const filterItems = computed(() => {
  const item = (value: StatusFilter, label: string, count: number, presentation?: { icon: string; color: string }) => ({
    value,
    title: `${label} (${count})`,
    count,
    icon: presentation?.icon,
    color: presentation?.color,
  })
  const { proposed, accepted, rejected, local, unresolved, errors } = RECONCILIATION_STATUS_PRESENTATION
  return [
    item('to-review', 'To review', rowsToReview.value.length),
    item('all', 'All', props.previewData.length),
    item('proposed', 'Proposed', stats.value.proposed, proposed),
    item('accepted', 'Accepted', stats.value.accepted, accepted),
    item('rejected', 'Rejected', stats.value.rejected, rejected),
    item('local-only', 'New', stats.value.localOnly, local),
    item('unresolved', 'Unresolved', stats.value.unresolved, unresolved),
    item('errors', 'Errors', stats.value.errors, errors),
  ]
})

/** Keep each child directly after its parent when a column is sorted. */
function postSortRows(params: PostSortRowsParams<GridRow>) {
  const ordered = orderByGroup(
    params.nodes,
    (node) => node.data?.row_id ?? '',
    (node) => node.data?.parent?.row_id ?? null
  )
  if (ordered !== params.nodes) params.nodes.splice(0, params.nodes.length, ...ordered)
}

function onSelectionChanged() {
  const rows = (gridApi.value?.getSelectedRows() ?? []) as GridRow[]
  selectedKeys.value = rows.map(rowKey).filter((key): key is string => key !== null)
}

function clearSelection() {
  gridApi.value?.deselectAll()
  selectedKeys.value = []
}

// ---------- Column widths ----------

const savedWidths = shallowRef<ColumnWidths>({})
const hasSavedWidths = computed(() => Object.keys(savedWidths.value).length > 0)
let sized = false

/** The limits of a column that auto-sizing may change, or null for one with a fixed width. */
function autoSizeLimits(colId: string): [number, number] | null {
  if (colId === props.targetField) return SEARCH_LABEL_LIMITS
  if (Object.values(props.entitySpec?.property_mappings ?? {}).includes(colId)) return PROPERTY_LIMITS
  return AUTO_SIZE_LIMITS[colId] ?? null
}

/** Sizes the columns to the rows now drawn, within their limits; a saved width wins. */
function sizeColumns(api: GridApi) {
  const ids = (api.getColumns() ?? []).map((column) => column.getColId()).filter((id) => autoSizeLimits(id))
  api.autoSizeColumns(ids, false)
  const state = ids.map((colId) => {
    const [min, max] = autoSizeLimits(colId)!
    const measured = api.getColumn(colId)?.getActualWidth() ?? min
    return { colId, width: savedWidths.value[colId] ?? Math.min(max, Math.max(min, measured)) }
  })
  api.applyColumnState({ state })
}

/** Only once: columns that move while the reviewer filters or saves would be distracting. */
function onFirstDataRendered(event: FirstDataRenderedEvent) {
  if (sized) return
  sized = true
  savedWidths.value = props.widthKey ? readColumnWidths(props.widthKey) : {}
  sizeColumns(event.api)
}

/** Keeps the widths that the reviewer drags; the grid also reports its own changes, which are not kept. */
function onColumnResized(event: ColumnResizedEvent) {
  if (!event.finished || event.source !== 'uiColumnResized' || !props.widthKey) return
  const changed = Object.fromEntries(
    (event.columns ?? []).map((column) => [column.getColId(), column.getActualWidth()])
  )
  savedWidths.value = { ...savedWidths.value, ...changed }
  saveColumnWidths(props.widthKey, savedWidths.value)
}

function resetColumnWidths() {
  if (props.widthKey) clearColumnWidths(props.widthKey)
  savedWidths.value = {}
  if (gridApi.value) sizeColumns(gridApi.value)
}

function onGridReady(event: GridReadyEvent) {
  gridApi.value = event.api
  onFilterChanged()
  showActiveRow()
}

function onFilterChanged() {
  displayedRowCount.value = gridApi.value?.getDisplayedRowCount() ?? 0
  const indexes = displayedIndexes()
  if (indexes) emit('order-changed', indexes)
}

/** Preview positions of the rows now in the grid, in the order shown. */
function displayedIndexes(): number[] | null {
  const api = gridApi.value
  if (!api?.forEachNodeAfterFilterAndSort) return null
  const indexes: number[] = []
  api.forEachNodeAfterFilterAndSort((node) => {
    if (node.data) indexes.push((node.data as GridRow).row_index)
  })
  return indexes
}

/** Move keyboard focus to the row at this preview position. */
function focusRow(index: number) {
  const api = gridApi.value
  const id = rowIds.value[index]
  const node = id ? api?.getRowNode(id) : undefined
  if (!api || !node || node.rowIndex === null) return
  api.ensureIndexVisible(node.rowIndex)
  api.setFocusedCell(node.rowIndex, 'local_key_value')
}

defineExpose({ displayedIndexes, focusRow, clearSelection })

function getRowId(params: { data: GridRow }): string {
  return params.data.row_id
}

let highlightedId: string | undefined

/** Highlight the active row, and scroll to it when `scroll` is set. */
function showActiveRow(scroll = true) {
  const api = gridApi.value
  if (!api?.getRowNode) return
  const id = props.activeIndex === null ? undefined : rowIds.value[props.activeIndex]
  const node = id ? api.getRowNode(id) : undefined
  const previous = highlightedId && highlightedId !== id ? api.getRowNode(highlightedId) : undefined
  // The row classes are read again when a row's data is set.
  previous?.updateData(previous.data)
  if (node && highlightedId !== id) node.updateData(node.data)
  highlightedId = node ? id : undefined
  if (node && scroll && node.displayed) api.ensureNodeVisible(node)
}

function onRowClicked(event: RowClickedEvent<GridRow>) {
  // A click on the Clear button or on a selection checkbox is not a request to review the row.
  const target = event.event?.target as HTMLElement | null
  if (target?.closest(`button, .ag-selection-checkbox, [col-id="${SELECTION_COLUMN_ID}"]`)) return
  if (event.data) emit('select', event.data.row_index)
}

function onCellKeyDown(event: CellKeyDownEvent<GridRow>) {
  const key = event.event as KeyboardEvent | null | undefined
  if (!key || key.altKey || key.ctrlKey || key.metaKey) return
  // With grouping, Space selects the row, which the grid does itself.
  if (key.key !== 'Enter' && !(key.key === ' ' && !props.groupingAvailable)) return
  if ((key.target as HTMLElement).closest('button')) return
  key.preventDefault()
  if (event.data) emit('select', event.data.row_index)
}

watch(
  () => props.activeIndex,
  () => showActiveRow()
)

// Changed rows can add row nodes. The scroll position is left where the reviewer put it.
watch(gridData, async () => {
  await nextTick()
  showActiveRow(false)
})

watch(
  () => props.loading,
  () => gridApi.value?.refreshCells({ columns: ['actions'], force: true })
)

// Debounce typed search so each keystroke does not start a filter pass.
let searchTimer: ReturnType<typeof setTimeout> | undefined
watch(searchQuery, (value) => {
  if (searchTimer) clearTimeout(searchTimer)
  searchTimer = setTimeout(() => {
    appliedSearchQuery.value = value
  }, 250)
})

onBeforeUnmount(() => {
  if (searchTimer) clearTimeout(searchTimer)
})

// Row count changes with the status filter, which is applied in Vue rather than the grid.
watch(gridData, () => {
  setTimeout(onFilterChanged)
})

function formatStatus(row: ReconciliationPreviewRow | undefined): string {
  if (row?.errors?.length) return 'Needs attention'
  if (!row?.local_key_value) return 'Unreviewable'
  if (row.status == null || (row.status === 'proposed' && !row.candidates?.length)) return 'Unresolved'
  if (row.status === 'local-only') return 'New'
  if (row.status === 'accepted' && !row.candidate_id) return 'Accepted · re-accept candidate'
  if (row.status === 'accepted' || row.status === 'rejected' || row.status === 'proposed') {
    return row.status.charAt(0).toUpperCase() + row.status.slice(1)
  }
  return 'Unreviewable'
}

function handleGridClick(event: MouseEvent) {
  const button = (event.target as HTMLElement).closest<HTMLButtonElement>('button[data-action="remove-saved-entry"]')
  if (!button || button.disabled) return
  const row = props.previewData[Number(button.dataset.index)]
  if (row) emit('remove-saved-entry', row)
}
</script>

<style scoped>
.reconciliation-grid {
  width: 100%;
}

.reconciliation-ag-grid {
  width: 100%;
  /* A bounded height keeps ag-Grid row virtualization enabled, so only the visible
     rows are rendered. This value applies until the height has been measured. */
  height: 68vh;
}

:deep(.current-id-cell) {
  display: flex;
  align-items: center;
  gap: 6px;
  height: 100%;
  min-width: 0;
}

:deep(.current-id-value) {
  font-variant-numeric: tabular-nums;
}

:deep(.current-id-source-badge) {
  align-items: center;
  border: 1px solid currentColor;
  border-radius: 999px;
  display: inline-flex;
  font-size: 10px;
  gap: 4px;
  line-height: 1.4;
  opacity: 0.8;
  padding: 1px 6px;
  white-space: nowrap;
}

:deep(.current-id-source-icon) {
  font-size: 16px;
  line-height: 1;
}

:deep(.current-id-source-verification-icon) {
  font-size: 14px;
  line-height: 1;
}

/* Hidden from view only, so that screen readers still announce the name. */
:deep(.hidden-title-header .ag-header-cell-text),
:deep(.current-id-source-label) {
  clip-path: inset(50%);
  height: 1px;
  overflow: hidden;
  position: absolute;
  white-space: nowrap;
  width: 1px;
}

/* The Find Candidates icon (mdi-auto-fix) marks the value used to search. It comes first, so it is never cut off. */
:deep(.search-label-header .ag-header-cell-text)::before {
  content: '\F0068' / 'Search label';
  font-family: 'Material Design Icons';
  margin-right: 6px;
}

:deep(.reconciliation-status-icon) {
  align-items: center;
  display: inline-flex;
  font-size: 18px;
  height: 100%;
}

:deep(.reconciliation-unsaved-icon) {
  font-size: 12px;
  margin-left: 2px;
}

.reconciliation-filters {
  gap: 8px;
}

/* The filter and the search field are as low as the small buttons beside them allow. */
.reconciliation-filters :deep(.v-input) {
  --v-input-control-height: 32px;
  --v-input-padding-top: 4px;
}

.reconciliation-filters :deep(.v-field__input) {
  min-height: 32px;
  padding-bottom: 4px;
  padding-top: 4px;
  font-size: 14px;
}

.status-filter-select {
  flex: 0 0 220px;
}

.reconciliation-search {
  min-width: 180px;
  max-width: 260px;
}

/* Muted, but still readable. */
.status-filter-empty {
  opacity: 0.55;
}

:deep(.reconciliation-ag-grid .ag-row) {
  cursor: pointer;
}

/*
 * A clicked cell gets no focus border, since the active row already shows where the reviewer is. Keyboard users
 * keep a border, to see which cell they are on.
 */
:deep(.reconciliation-ag-grid .ag-cell.ag-cell-focus:not(:focus-visible)) {
  border-color: transparent !important;
}

:deep(.reconciliation-ag-grid .ag-cell.ag-cell-focus:focus-visible) {
  border-color: rgb(var(--v-theme-primary)) !important;
}

:deep(.reconciliation-ag-grid) {
  /* The material theme pads cells and headers more widely, which leaves less room for the values. */
  --ag-cell-horizontal-padding: 8px;
  /* Fainter than the active row, which must stay the easiest one to find. */
  --ag-selected-row-background-color: rgba(var(--v-theme-primary), 0.08);
}

/* The same tint is harder to see on a dark background. */
:deep(.reconciliation-ag-grid.ag-theme-material-dark) {
  --ag-selected-row-background-color: rgba(var(--v-theme-primary), 0.14);
}

/* Rows have no status color; the status icon shows the status. The active row has the strongest highlight. */
:deep(.reconciliation-ag-grid .ag-row.row-active) {
  background-image: linear-gradient(rgba(var(--v-theme-primary), 0.24), rgba(var(--v-theme-primary), 0.24));
  box-shadow: inset 0 0 0 2px rgb(var(--v-theme-primary));
}

:deep(.group-child-label) {
  margin-left: 20px;
}

:deep(.group-note),
:deep(.group-count) {
  font-size: 11px;
  margin-left: 8px;
  opacity: 0.75;
}

:deep(.remove-saved-entry-btn) {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border: 0;
  border-radius: 4px;
  cursor: pointer;
  min-width: 30px;
  min-height: 26px;
  background: rgba(var(--v-theme-on-surface), 0.08);
  color: rgb(var(--v-theme-on-surface));
}

:deep(.row-action-icon) {
  font-size: 16px;
  line-height: 1;
}

:deep(.reconciliation-ag-grid .ag-cell[col-id='actions']) {
  background-color: var(--ag-header-background-color);
}

:deep(button:disabled) {
  cursor: not-allowed;
  opacity: 0.5;
}
</style>
