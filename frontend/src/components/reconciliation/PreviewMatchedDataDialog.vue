<template>
  <v-dialog v-model="show" max-width="1200" scrollable>
    <v-card>
      <v-card-title class="d-flex align-center bg-primary">
        <v-icon class="mr-2">mdi-table-eye</v-icon>
        Preview Matched Data
        <v-spacer />
        <v-btn icon="mdi-close" variant="text" @click="show = false" />
      </v-card-title>

      <v-card-subtitle class="py-3">
        Preview of reconciliation results. Accepting a candidate does not change the active ID until its mapping link is
        exported.
      </v-card-subtitle>

      <v-divider />

      <!-- Toolbar with filters and export -->
      <v-toolbar density="comfortable" color="transparent" flat>
        <v-switch
          v-model="showOnlyMatched"
          label="Show only accepted rows"
          density="compact"
          hide-details
          color="primary"
          class="mr-4"
        />

        <v-switch
          v-model="showOnlyChanged"
          label="Show only reviewed rows"
          density="compact"
          hide-details
          color="primary"
          class="mr-4"
        />

        <v-spacer />

        <v-chip size="small" variant="text" class="mr-2">
          {{ filteredPreviewData.length }} / {{ previewData.length }} rows
        </v-chip>

        <v-btn
          variant="tonal"
          color="success"
          prepend-icon="mdi-download"
          @click="exportPreview"
          :disabled="filteredPreviewData.length === 0"
        >
          Export CSV
        </v-btn>
      </v-toolbar>

      <v-divider />

      <v-card-text class="pa-0" style="max-height: 600px">
        <v-table fixed-header density="compact">
          <thead>
            <tr>
              <th v-for="column in displayColumns" :key="column" class="text-left">
                {{ formatColumnName(column) }}
              </th>
              <th class="text-left">Selected target ID</th>
              <th class="text-left">Candidate</th>
              <th class="text-left">Score</th>
              <th class="text-left">Status</th>
              <th class="text-left">Row Errors</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(row, idx) in filteredPreviewData" :key="row.local_key_value ?? idx" :class="getRowClass(row)">
              <td v-for="column in displayColumns" :key="column">
                {{ sourceValue(row, column) ?? '—' }}
              </td>
              <td>
                <v-chip v-if="row.target_id != null" size="small" color="primary" variant="tonal">
                  {{ row.target_id }}
                </v-chip>
                <span v-else class="text-grey">—</span>
              </td>
              <td>
                <span v-if="row.matched_name" class="font-weight-medium">
                  {{ row.matched_name }}
                </span>
                <span v-else class="text-grey">No candidate selected</span>
              </td>
              <td>
                <v-chip
                  v-if="row.confidence != null"
                  size="small"
                  :color="getConfidenceColor(row.confidence)"
                  variant="tonal"
                >
                  {{ Math.round(row.confidence * 100) }}%
                </v-chip>
                <span v-else class="text-grey">—</span>
              </td>
              <td>
                <v-chip
                  size="small"
                  :color="getStatusPresentation(row)?.color ?? 'grey'"
                  variant="text"
                  :aria-label="getStatusLabel(row)"
                  :title="getStatusLabel(row)"
                >
                  <v-icon
                    v-if="getStatusPresentation(row)"
                    :icon="getStatusPresentation(row)?.icon"
                    :color="getStatusPresentation(row)?.color"
                    size="small"
                    aria-hidden="true"
                  />
                  <span v-else>{{ getStatusLabel(row) }}</span>
                </v-chip>
              </td>
              <td>{{ row.errors?.join('; ') || '—' }}</td>
            </tr>
          </tbody>
        </v-table>

        <div v-if="filteredPreviewData.length === 0" class="text-center py-8 text-grey">
          <v-icon size="64" color="grey-lighten-1">mdi-filter-off</v-icon>
          <p class="mt-4">No rows match the current filters</p>
        </div>
      </v-card-text>

      <v-divider />

      <v-card-actions>
        <v-chip size="small" variant="text" :aria-label="`Accepted: ${stats.accepted}`" title="Accepted">
          <v-icon
            :icon="RECONCILIATION_STATUS_PRESENTATION.accepted.icon"
            :color="RECONCILIATION_STATUS_PRESENTATION.accepted.color"
            size="small"
            aria-hidden="true"
          />
          {{ stats.accepted }}
        </v-chip>
        <v-chip size="small" variant="text" :aria-label="`Rejected: ${stats.rejected}`" title="Rejected">
          <v-icon
            :icon="RECONCILIATION_STATUS_PRESENTATION.rejected.icon"
            :color="RECONCILIATION_STATUS_PRESENTATION.rejected.color"
            size="small"
            aria-hidden="true"
          />
          {{ stats.rejected }}
        </v-chip>
        <v-chip size="small" variant="text" :aria-label="`New: ${stats.localOnly}`" title="New">
          <v-icon
            :icon="RECONCILIATION_STATUS_PRESENTATION.local.icon"
            :color="RECONCILIATION_STATUS_PRESENTATION.local.color"
            size="small"
            aria-hidden="true"
          />
          {{ stats.localOnly }}
        </v-chip>
        <v-chip size="small" variant="text" :aria-label="`Unresolved: ${stats.unresolved}`" title="Unresolved">
          <v-icon
            :icon="RECONCILIATION_STATUS_PRESENTATION.unresolved.icon"
            :color="RECONCILIATION_STATUS_PRESENTATION.unresolved.color"
            size="small"
            aria-hidden="true"
          />
          {{ stats.unresolved }}
        </v-chip>
        <v-chip size="small" variant="text" :aria-label="`Errors: ${stats.errors}`" title="Errors">
          <v-icon
            :icon="RECONCILIATION_STATUS_PRESENTATION.errors.icon"
            :color="RECONCILIATION_STATUS_PRESENTATION.errors.color"
            size="small"
            aria-hidden="true"
          />
          {{ stats.errors }}
        </v-chip>
        <v-spacer />
        <v-btn variant="text" @click="show = false">Close</v-btn>
      </v-card-actions>
    </v-card>
  </v-dialog>
</template>

<script setup lang="ts">
import { ref, computed, watch } from 'vue'
import type { ReconciliationPreviewRow, EntityResolutionSet } from '@/types'
import { sourceValue } from '@/utils/reconciliationReview'
import { getReconciliationStatusPresentation, RECONCILIATION_STATUS_PRESENTATION } from './reconciliationHelp'

interface Props {
  modelValue: boolean
  previewData: ReconciliationPreviewRow[]
  entitySpec: EntityResolutionSet | null
}

const props = defineProps<Props>()

const emit = defineEmits<{
  'update:modelValue': [value: boolean]
}>()

// Dialog state
const show = computed({
  get: () => props.modelValue,
  set: (value) => emit('update:modelValue', value),
})

// Filter state
const showOnlyMatched = ref(false)
const showOnlyChanged = ref(false)

// Display columns from entity spec
const displayColumns = computed(() => {
  if (!props.entitySpec) return []

  // Show property-mapped columns (source columns from property_mappings)
  const columns = Array.from(new Set(Object.values(props.entitySpec.property_mappings)))

  return columns
})

// Filtered preview data
const filteredPreviewData = computed(() => {
  let filtered = props.previewData

  if (showOnlyMatched.value) {
    filtered = filtered.filter((row) => row.status === 'accepted')
  }

  if (showOnlyChanged.value) {
    filtered = filtered.filter((row) => row.status != null)
  }

  return filtered
})

// Statistics
const stats = computed(() => {
  const accepted = props.previewData.filter((row) => row.status === 'accepted').length
  const rejected = props.previewData.filter((row) => row.status === 'rejected').length
  const localOnly = props.previewData.filter((row) => row.status === 'local-only').length
  const unresolved = props.previewData.filter(
    (row) => !row.local_key_value || row.status == null || row.status === 'proposed'
  ).length
  const errors = props.previewData.filter((row) => Boolean(row.errors?.length)).length
  return { accepted, rejected, localOnly, unresolved, errors }
})

// Helper functions
function formatColumnName(column: string): string {
  return column
    .split('_')
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(' ')
}

function getRowClass(row: ReconciliationPreviewRow): string {
  return getStatusPresentation(row)?.backgroundClass ?? 'bg-grey-lighten-5'
}

function getConfidenceColor(confidence: number): string {
  const percentage = confidence * 100
  if (percentage >= (props.entitySpec?.auto_accept_threshold ?? 0.95) * 100) return 'success'
  if (percentage >= (props.entitySpec?.review_threshold ?? 0.7) * 100) return 'warning'
  return 'error'
}

function getStatusPresentation(row: ReconciliationPreviewRow) {
  return getReconciliationStatusPresentation(getStatusLabel(row))
}

function getStatusLabel(row: ReconciliationPreviewRow): string {
  if (!row.local_key_value) return 'Unreviewable'
  if (row.errors?.length) return 'Needs attention'
  if (row.status == null || (row.status === 'proposed' && !row.candidates?.length)) return 'Unresolved'
  if (row.status === 'local-only') return 'New'
  if (row.status) return row.status.charAt(0).toUpperCase() + row.status.slice(1)
  return 'Unreviewable'
}

// Export to CSV
function exportPreview() {
  if (filteredPreviewData.value.length === 0) return

  // Build CSV header
  const headers = [
    ...displayColumns.value,
    'decision_target_id',
    'selected_candidate',
    'decision_confidence_percent',
    'decision_status',
    'row_errors',
  ]

  // Build CSV rows
  const csvRows = filteredPreviewData.value.map((row) => {
    const values = displayColumns.value.map((col) => {
      const value = sourceValue(row, col)
      // Escape quotes and wrap in quotes if contains comma or quote
      if (value == null) return ''
      const str = String(value)
      if (str.includes(',') || str.includes('"') || str.includes('\n')) {
        return `"${str.replace(/"/g, '""')}"`
      }
      return str
    })

    values.push(row.target_id?.toString() || '')
    values.push(row.matched_name == null ? '' : String(row.matched_name))
    values.push(row.confidence != null ? Math.round(row.confidence * 100).toString() : '')
    values.push(getStatusLabel(row))
    values.push(row.errors?.join('; ') || '')

    return values.join(',')
  })

  // Combine header and rows
  const csv = [headers.join(','), ...csvRows].join('\n')

  // Create download link
  const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' })
  const link = document.createElement('a')
  const url = URL.createObjectURL(blob)
  link.setAttribute('href', url)
  link.setAttribute('download', `reconciliation_preview_${Date.now()}.csv`)
  link.style.visibility = 'hidden'
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
}

// Reset filters when dialog opens
watch(show, (newValue) => {
  if (newValue) {
    showOnlyMatched.value = false
    showOnlyChanged.value = false
  }
})
</script>

<style scoped>
:deep(.v-table) {
  background-color: transparent;
}

:deep(.v-table thead th) {
  background-color: rgb(var(--v-theme-surface));
  font-weight: 600;
  position: sticky;
  top: 0;
  z-index: 1;
}

:deep(.v-table tbody tr:hover) {
  background-color: rgba(0, 0, 0, 0.02) !important;
}
</style>
