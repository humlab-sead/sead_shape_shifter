<template>
  <div class="info-tab">
    <section class="info-status" data-testid="info-status">
      <div class="info-status-chips">
        <v-chip
          :color="savedChip.color"
          :prepend-icon="savedChip.icon"
          variant="tonal"
          label
          data-testid="info-saved"
          :title="`Saved decision: ${savedChip.text}`"
        >
          {{ savedChip.text }}
        </v-chip>
        <template v-if="hasUnsaved">
          <v-icon icon="mdi-arrow-right" size="small" aria-hidden="true" />
          <v-chip
            color="warning"
            prepend-icon="mdi-pencil-outline"
            variant="flat"
            label
            data-testid="info-unsaved"
            title="A change that is staged and not saved yet"
          >
            Unsaved change: {{ unsaved }}
          </v-chip>
        </template>
      </div>
      <dl class="info-status-details">
        <div v-for="line in detailLines" :key="line.testid" :data-testid="line.testid">
          <dt>{{ line.label }}:</dt>
          <dd>{{ line.value }}</dd>
        </div>
      </dl>
    </section>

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
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type {
  ReconciliationDecisionStatus,
  ReconciliationPreviewRow,
  ReconciliationRecordDetails,
} from '@/types/reconciliation'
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
    /** The status of the saved decision, or null when the row has none. */
    savedStatus?: ReconciliationDecisionStatus | null
    unsaved: string
    currentId: { id: unknown; source: CurrentIdSource } | null
    parentLabel: string | null
    /** Insert values of a saved or staged New decision. */
    curatedValues?: Record<string, unknown>
  }>(),
  { curatedValues: () => ({}), savedStatus: null }
)

const currentIdText = computed(() => {
  if (props.currentId?.source.label === 'Unavailable') return 'Unavailable'
  const id = formatInfoValue(props.currentId?.id)
  return props.currentId && id !== '—' ? `${id} (${props.currentId.source.label})` : '—'
})

/** Icon and color for the saved decision, so the state can be read without the text. */
const SAVED_CHIPS: Record<ReconciliationDecisionStatus, { icon: string; color: string }> = {
  accepted: { icon: 'mdi-check-circle', color: 'success' },
  'local-only': { icon: 'mdi-plus-circle', color: 'info' },
  rejected: { icon: 'mdi-close-circle', color: 'error' },
  proposed: { icon: 'mdi-help-circle-outline', color: 'warning' },
}

const savedChip = computed(() => {
  const chip = props.savedStatus ? SAVED_CHIPS[props.savedStatus] : { icon: 'mdi-circle-outline', color: 'default' }
  return { ...chip, text: props.savedStatus ? props.saved : 'No decision' }
})

const hasUnsaved = computed(() => props.unsaved !== 'None')

const detailLines = computed(() => {
  const lines = [
    { testid: 'info-key', label: 'Key', value: formatInfoValue(props.row.local_key_value) },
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

.info-status-chips {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}

.info-status-details {
  font-size: 0.8125rem;
}

.info-status-details div {
  display: flex;
  gap: 8px;
}

.info-status-details dt {
  min-width: 6.5rem;
  font-weight: 500;
}

.info-status-details dd {
  overflow-wrap: anywhere;
}
</style>
