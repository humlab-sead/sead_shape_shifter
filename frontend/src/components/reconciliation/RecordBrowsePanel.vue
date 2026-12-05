<template>
  <div class="workspace-mode-body">
    <v-alert v-if="browseState === 'too-large'" type="warning" variant="tonal" data-testid="workspace-browse-too-large">
      This list is too large to browse completely, so no partial list is shown. Use Search instead.
    </v-alert>
    <v-alert
      v-else-if="browseState === 'unsupported'"
      type="warning"
      variant="tonal"
      data-testid="workspace-browse-unsupported"
    >
      {{ browseError }}
    </v-alert>
    <v-alert v-else-if="browseState === 'error'" type="error" variant="tonal" data-testid="workspace-browse-error">
      {{ browseError }}
    </v-alert>

    <template v-else>
      <div class="d-flex align-center mb-2 workspace-gap">
        <v-text-field
          v-model="browseText"
          data-testid="workspace-browse-filter"
          label="Filter this complete list"
          variant="outlined"
          density="compact"
          hide-details
          @update:model-value="onBrowseFilterChange"
        />
        <v-btn
          data-testid="workspace-browse-refresh"
          variant="tonal"
          size="small"
          :loading="browseState === 'loading'"
          @click="loadBrowse"
        >
          Refresh
        </v-btn>
      </div>
      <div class="text-caption mb-2" data-testid="workspace-browse-summary">
        {{
          browseState === 'loading'
            ? 'Loading the complete list...'
            : `${filteredBrowseItems.length} of ${browseItems.length} complete records`
        }}
      </div>

      <div v-if="visibleBrowseItems.length" class="workspace-grid-fill" data-testid="workspace-browse-results">
        <SelectionBrowseGrid
          :items="visibleBrowseItems"
          :columns="browseColumns"
          :selected-id="selectedRecord?.id ?? null"
          @select="selectRecord"
        />
      </div>
      <div
        v-else-if="browseState === 'ready'"
        class="text-caption text-medium-emphasis"
        data-testid="workspace-browse-empty"
      >
        No record matches the filter.
      </div>
    </template>
  </div>
</template>

<script setup lang="ts">
/** The complete record list with its filter, driven by `useRecordSelection`. */
import SelectionBrowseGrid from './SelectionBrowseGrid.vue'
import type { RecordSelection } from '@/composables/useRecordSelection'

const props = defineProps<{ selection: RecordSelection }>()

const {
  browseState,
  browseError,
  browseItems,
  browseText,
  browseColumns,
  filteredBrowseItems,
  visibleBrowseItems,
  selectedRecord,
  loadBrowse,
  onBrowseFilterChange,
  selectRecord,
} = props.selection
</script>

<style scoped>
.workspace-mode-body {
  display: flex;
  flex-direction: column;
}

.workspace-mode-body > * {
  flex: 0 0 auto;
}

/* See RecordSearchPanel: the grid takes the height left in the pane. */
.workspace-mode-body > .workspace-grid-fill {
  position: relative;
  flex: 1 0 0;
  min-height: 180px;
}

.workspace-grid-fill > :deep(.selection-browse-grid) {
  position: absolute;
  inset: 0;
}

/* Vuetify has no base gap utility, so `gap-2` alone leaves rows flush. */
.workspace-gap {
  gap: 8px;
}

@media (max-width: 960px) {
  .workspace-mode-body > .workspace-grid-fill {
    min-height: 320px;
  }
}
</style>
