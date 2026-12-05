<template>
  <div class="info-tab">
    <section data-testid="info-compare">
      <v-progress-linear v-if="state === 'loading'" indeterminate data-testid="info-loading" />
      <v-alert v-if="state === 'error'" type="warning" variant="tonal" density="compact" data-testid="info-error">
        {{ error }}
      </v-alert>
      <p v-if="targetId === null" class="text-body-2 text-medium-emphasis" data-testid="info-no-record">
        {{ noRecordReason }}
      </p>
      <table class="info-table">
        <thead>
          <tr>
            <th scope="col">Compare</th>
            <th scope="col">Source row</th>
            <th scope="col" data-testid="info-heading">{{ heading }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="line in lines" :key="line.label">
            <th scope="row">
              {{ line.label }}
              <span v-if="line.sourceColumn" class="text-medium-emphasis">({{ line.sourceColumn }})</span>
            </th>
            <td>{{ formatInfoValue(line.sourceValue) }}</td>
            <td>{{ formatInfoValue(line.recordValue) }}</td>
          </tr>
          <tr v-if="distance !== null" data-testid="info-distance">
            <th scope="row">Distance</th>
            <td></td>
            <td>{{ distance.toFixed(2) }} km</td>
          </tr>
        </tbody>
      </table>
    </section>

    <section>
      <h3 class="text-subtitle-2">Status</h3>
      <dl class="info-status">
        <div v-for="line in statusLines" :key="line.testid" :data-testid="line.testid">
          <dt>{{ line.label }}:</dt>
          <dd>{{ line.value }}</dd>
        </div>
      </dl>
    </section>

    <section data-testid="info-source-row">
      <h3 class="text-subtitle-2">Source row</h3>
      <table class="info-table">
        <tbody>
          <tr v-for="[column, value] in sourceColumns(row)" :key="column">
            <th scope="row">{{ column }}</th>
            <td>{{ formatInfoValue(value) }}</td>
          </tr>
        </tbody>
      </table>
    </section>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { ReconciliationPreviewRow, ReconciliationRecordDetails } from '@/types/reconciliation'
import type { CurrentIdSource } from '@/utils/reconciliationCurrentId'
import { compareLines, distanceKm, formatInfoValue, sourceColumns, type RecordOrigin } from '@/utils/reconciliationInfo'

const props = defineProps<{
  row: ReconciliationPreviewRow
  targetField: string
  propertyMappings: Record<string, string>
  targetId: number | null
  origin: RecordOrigin | null
  /** Why there is no record to compare with. */
  noRecordReason: string
  record: ReconciliationRecordDetails | null
  state: 'idle' | 'loading' | 'ready' | 'error'
  error: string
  saved: string
  unsaved: string
  currentId: { id: unknown; source: CurrentIdSource } | null
  parentLabel: string | null
}>()

const ORIGIN_LABELS: Record<RecordOrigin, string> = {
  'selected candidate': 'selected candidate',
  'selected record': 'selected record',
  staged: 'staged target',
  saved: 'saved target',
  current: 'current ID',
}

const heading = computed(() => {
  if (props.targetId === null) return 'SEAD'
  const named = props.record?.name ? `${props.record.name} (${props.targetId})` : String(props.targetId)
  return props.origin ? `SEAD: ${named}, ${ORIGIN_LABELS[props.origin]}` : `SEAD: ${named}`
})

const lines = computed(() => compareLines(props.row, props.targetField, props.propertyMappings, props.record))
const distance = computed(() => distanceKm(props.row, props.propertyMappings, props.record))

const currentIdText = computed(() => {
  if (props.currentId?.source.label === 'Unavailable') return 'Unavailable'
  const id = formatInfoValue(props.currentId?.id)
  return props.currentId && id !== '—' ? `${id} (${props.currentId.source.label})` : '—'
})

const statusLines = computed(() => {
  const lines = [
    { testid: 'info-saved', label: 'Saved', value: props.saved },
    { testid: 'info-unsaved', label: 'Unsaved', value: props.unsaved },
    { testid: 'info-current-id', label: 'Current ID', value: currentIdText.value },
    { testid: 'info-saved-notes', label: 'Notes', value: formatInfoValue(props.row.notes) },
  ]
  if (props.parentLabel !== null) lines.push({ testid: 'info-parent', label: 'Parent', value: props.parentLabel })
  return lines
})
</script>

<style scoped>
.info-tab {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.info-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.8125rem;
}

.info-table th,
.info-table td {
  padding: 3px 8px 3px 0;
  text-align: left;
  vertical-align: top;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  border-bottom: 1px solid rgba(var(--v-border-color), var(--v-border-opacity));
}

.info-table th {
  font-weight: 500;
}

.info-status {
  font-size: 0.8125rem;
}

.info-status div {
  display: flex;
  gap: 8px;
}

.info-status dt {
  min-width: 6.5rem;
  font-weight: 500;
}

.info-status dd {
  overflow-wrap: anywhere;
}
</style>
