<template>
  <div class="info-tab">
    <ReconciliationCompareTable
      :row="row"
      :target-field="targetField"
      :property-mappings="propertyMappings"
      :target-id="targetId"
      :origin="origin"
      :no-record-reason="noRecordReason"
      :record="record"
      :state="state"
      :error="error"
    />

    <section>
      <h3 class="text-subtitle-2">Status</h3>
      <dl class="info-status">
        <div v-for="line in statusLines" :key="line.testid" :data-testid="line.testid">
          <dt>{{ line.label }}:</dt>
          <dd>{{ line.value }}</dd>
        </div>
      </dl>
    </section>

    <section v-if="Object.keys(curatedValues).length" data-testid="info-curated-values">
      <h3 class="text-subtitle-2">Saved or staged New insert values</h3>
      <table class="info-table">
        <tbody>
          <tr v-for="(value, column) in curatedValues" :key="column">
            <th scope="row">{{ column }}</th>
            <td>{{ formatCurationValue(value) }}</td>
          </tr>
        </tbody>
      </table>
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
import { formatCurationValue } from '@/utils/reconciliationDrafts'
import { formatInfoValue, sourceColumns, type RecordOrigin } from '@/utils/reconciliationInfo'
import ReconciliationCompareTable from './ReconciliationCompareTable.vue'

const props = withDefaults(
  defineProps<{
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
    saved: string
    unsaved: string
    currentId: { id: unknown; source: CurrentIdSource } | null
    parentLabel: string | null
    /** Insert values of a saved or staged New decision. */
    curatedValues?: Record<string, unknown>
  }>(),
  { curatedValues: () => ({}) }
)

const currentIdText = computed(() => {
  if (props.currentId?.source.label === 'Unavailable') return 'Unavailable'
  const id = formatInfoValue(props.currentId?.id)
  return props.currentId && id !== '—' ? `${id} (${props.currentId.source.label})` : '—'
})

const statusLines = computed(() => {
  const lines = [
    { testid: 'info-key', label: 'Key', value: formatInfoValue(props.row.local_key_value) },
    { testid: 'info-saved', label: 'Saved', value: props.saved },
    { testid: 'info-unsaved', label: 'Unsaved', value: props.unsaved },
    { testid: 'info-current-id', label: 'Active ID', value: currentIdText.value },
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
