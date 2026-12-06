<template>
  <div class="info-tab">
    <ReconciliationInfoTable
      :row="row"
      :target-field="targetField"
      :property-mappings="propertyMappings"
      :target-id="targetId"
      :origin="origin"
      :no-record-reason="noRecordReason"
      :record="record"
      :state="state"
      :error="error"
      :curated-values="curatedValues"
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
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { ReconciliationPreviewRow, ReconciliationRecordDetails } from '@/types/reconciliation'
import type { CurrentIdSource } from '@/utils/reconciliationCurrentId'
import { formatInfoValue, type RecordOrigin } from '@/utils/reconciliationInfo'
import ReconciliationInfoTable from './ReconciliationInfoTable.vue'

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
