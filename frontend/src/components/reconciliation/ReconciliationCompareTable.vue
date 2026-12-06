<template>
  <section data-testid="info-compare">
    <v-progress-linear v-if="state === 'loading'" indeterminate data-testid="info-loading" />
    <v-alert v-if="state === 'error'" type="warning" variant="tonal" density="compact" data-testid="info-error">
      {{ error }}
    </v-alert>
    <p v-if="targetId === null && noRecordReason" class="text-body-2 text-medium-emphasis" data-testid="info-no-record">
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
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { ReconciliationPreviewRow, ReconciliationRecordDetails } from '@/types/reconciliation'
import { compareLines, distanceKm, formatInfoValue, type RecordOrigin } from '@/utils/reconciliationInfo'

const props = defineProps<{
  row: ReconciliationPreviewRow
  targetField: string
  propertyMappings: Record<string, string>
  targetId: number | null
  origin: RecordOrigin | null
  /** Why there is no record to compare with. Empty when the row simply has no target ID. */
  noRecordReason: string
  record: ReconciliationRecordDetails | null
  state: 'idle' | 'loading' | 'ready' | 'error'
  error: string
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
</script>

<style scoped>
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
</style>
