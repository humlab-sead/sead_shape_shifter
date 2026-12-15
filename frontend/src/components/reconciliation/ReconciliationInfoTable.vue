<template>
  <section data-testid="info-compare">
    <v-progress-linear v-if="state === 'loading'" indeterminate data-testid="info-loading" />
    <v-alert v-if="state === 'error'" type="warning" variant="tonal" density="compact" data-testid="info-error">
      {{ error }}
    </v-alert>
    <p v-if="targetId === null && noRecordReason" class="text-body-2 text-medium-emphasis" data-testid="info-no-record">
      {{ noRecordReason }}
    </p>

    <v-checkbox
      v-model="matchedOnly"
      label="Show only columns used in matching or edited"
      density="compact"
      hide-details
      data-testid="info-matched-only"
    />

    <table class="info-table">
      <thead>
        <tr>
          <th scope="col">Column</th>
          <th scope="col">Source row</th>
          <th v-if="showSead" scope="col" data-testid="info-heading">{{ heading }}</th>
          <th v-if="showEdited" scope="col" data-testid="info-edited-heading">Edited value</th>
        </tr>
      </thead>
      <tbody>
        <tr
          v-for="line in visibleSource"
          :key="line.column"
          :class="{ 'info-matched': line.matches.length > 0 }"
          :data-testid="line.matches.length > 0 ? 'info-matched-row' : 'info-source-line'"
        >
          <th scope="row">
            <v-icon
              v-if="line.matches.length > 0"
              icon="mdi-link-variant"
              size="x-small"
              class="mr-1"
              :title="`Used in matching: ${line.matches.map((match) => match.property).join(', ')}`"
              :aria-label="`Used in matching: ${line.matches.map((match) => match.property).join(', ')}`"
            />
            {{ line.column }}
            <span v-if="matchLabel(line)" class="text-medium-emphasis">({{ matchLabel(line) }})</span>
          </th>
          <td>{{ formatInfoValue(line.sourceValue) }}</td>
          <td v-if="showSead">{{ seadText(line) }}</td>
          <td v-if="showEdited">{{ line.hasEdit ? formatCurationValue(line.editedValue) : '' }}</td>
        </tr>
        <tr v-if="distance !== null" data-testid="info-distance">
          <th scope="row">Distance</th>
          <td></td>
          <td v-if="showSead">{{ distance.toFixed(2) }} km</td>
          <td v-if="showEdited"></td>
        </tr>

        <template v-if="showSead && lines.seadOnly.length">
          <tr class="info-group" data-testid="info-sead-only">
            <th scope="colgroup" :colspan="columnCount">Only in SEAD</th>
          </tr>
          <tr v-for="line in lines.seadOnly" :key="line.property">
            <th scope="row">{{ line.property }}</th>
            <td></td>
            <td>{{ formatInfoValue(line.value) }}</td>
            <td v-if="showEdited"></td>
          </tr>
        </template>

        <template v-if="lines.editedOnly.length">
          <tr class="info-group" data-testid="info-edited-only">
            <th scope="colgroup" :colspan="columnCount">New values for other columns</th>
          </tr>
          <tr v-for="line in lines.editedOnly" :key="line.column">
            <th scope="row">{{ line.column }}</th>
            <td>{{ formatInfoValue(line.sourceValue) }}</td>
            <td v-if="showSead"></td>
            <td>{{ formatCurationValue(line.editedValue) }}</td>
          </tr>
        </template>
      </tbody>
    </table>
  </section>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import type { ReconciliationPreviewRow, ReconciliationRecordDetails } from '@/types/reconciliation'
import { formatCurationValue } from '@/utils/reconciliationDrafts'
import {
  distanceKm,
  formatInfoValue,
  infoTableLines,
  type RecordOrigin,
  type RowTableSourceLine,
} from '@/utils/reconciliationInfo'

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
    /** Insert values of a saved or staged New decision. */
    curatedValues?: Record<string, unknown>
  }>(),
  { curatedValues: () => ({}) }
)

const ORIGIN_LABELS: Record<RecordOrigin, string> = {
  'selected candidate': 'selected candidate',
  'selected record': 'selected record',
  staged: 'staged target',
  saved: 'saved target',
  current: 'active ID',
}

const matchedOnly = ref(false)

const heading = computed(() => {
  if (props.targetId === null) return 'SEAD'
  const named = props.record?.name ? `${props.record.name} (${props.targetId})` : String(props.targetId)
  return props.origin ? `SEAD: ${named}, ${ORIGIN_LABELS[props.origin]}` : `SEAD: ${named}`
})

const lines = computed(() =>
  infoTableLines(
    props.row,
    props.targetField,
    props.propertyMappings,
    props.record,
    props.curatedValues,
    props.row.curation_source_values ?? {}
  )
)
const distance = computed(() => distanceKm(props.row, props.propertyMappings, props.record))

/** The SEAD column is shown while there is a record to compare with. */
const showSead = computed(() => props.targetId !== null)
const showEdited = computed(() => Object.keys(props.curatedValues).length > 0)
const columnCount = computed(() => 2 + Number(showSead.value) + Number(showEdited.value))

const visibleSource = computed(() =>
  matchedOnly.value ? lines.value.source.filter((line) => line.matches.length > 0 || line.hasEdit) : lines.value.source
)

/** The SEAD values compared with a column: the value alone, or `property: value` lines when there are several. */
function seadText(line: RowTableSourceLine): string {
  if (line.matches.length === 0) return ''
  if (line.matches.length === 1) return formatInfoValue(line.matches[0]!.value)
  return line.matches.map((match) => `${match.property}: ${formatInfoValue(match.value)}`).join('\n')
}

/** The SEAD property names that differ from the column name. */
function matchLabel(line: RowTableSourceLine): string {
  return line.matches
    .map((match) => match.property)
    .filter((property) => property !== line.column)
    .join(', ')
}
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

.info-matched th {
  font-weight: 600;
}

.info-group th {
  padding-top: 10px;
  color: rgba(var(--v-theme-on-surface), var(--v-medium-emphasis-opacity));
}
</style>
