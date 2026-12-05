<template>
  <div class="workspace-mode-body">
    <v-text-field
      v-model="searchQuery"
      data-testid="workspace-search-input"
      label="Search targets, or id: 42 for an exact lookup"
      variant="outlined"
      density="compact"
      hide-details
      :loading="searchState === 'loading'"
      @update:model-value="onQueryChange"
      @keydown.enter="handleSearchKeydown"
      @compositionstart="composing = true"
      @compositionend="composing = false"
    />

    <!-- Status messages are laid over the grid, so that they never move it. -->
    <div class="workspace-search-results workspace-grid-fill mt-2" data-testid="workspace-search-results">
      <SelectionBrowseGrid
        :class="{ 'workspace-search-stale': searchState === 'loading' }"
        :items="searchResults"
        :columns="browseColumns"
        :match-mode="searchMode"
        :selected-id="selectedRecord?.id ?? null"
        @select="selectRecord"
      />

      <div class="workspace-search-status" role="status">
        <v-chip v-if="searchState === 'loading'" color="info" variant="flat" data-testid="workspace-search-loading">
          <v-progress-circular indeterminate size="16" width="2" class="mr-2" />
          Searching...
        </v-chip>
        <v-alert
          v-else-if="searchState === 'invalid'"
          type="error"
          variant="tonal"
          data-testid="workspace-search-invalid"
        >
          {{ searchError }}
        </v-alert>
        <v-alert
          v-else-if="searchState === 'unsupported'"
          type="warning"
          variant="tonal"
          data-testid="workspace-search-unsupported"
        >
          {{ searchError }}
        </v-alert>
        <v-alert v-else-if="searchState === 'error'" type="error" variant="tonal" data-testid="workspace-search-error">
          {{ searchError }}
        </v-alert>
        <v-alert v-else-if="searchState === 'empty'" type="info" variant="tonal" data-testid="workspace-search-empty">
          No targets matched. A miss does not mean this row is new.
        </v-alert>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
/** The record Search field and its results, driven by `useRecordSelection`. */
import SelectionBrowseGrid from './SelectionBrowseGrid.vue'
import type { RecordSelection } from '@/composables/useRecordSelection'

const props = defineProps<{ selection: RecordSelection }>()

const {
  composing,
  searchQuery,
  searchState,
  searchError,
  searchMode,
  searchResults,
  selectedRecord,
  browseColumns,
  onQueryChange,
  handleSearchKeydown,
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

/*
 * Takes the height left in its pane. The grid inside is positioned absolutely, so its number of rows does not
 * affect the pane height.
 */
.workspace-mode-body > .workspace-grid-fill {
  position: relative;
  flex: 1 0 0;
  min-height: 180px;
}

.workspace-grid-fill > :deep(.selection-browse-grid) {
  position: absolute;
  inset: 0;
}

.workspace-search-stale {
  opacity: 0.5;
  pointer-events: none;
}

.workspace-search-status {
  position: absolute;
  /* Starts below the column headers. */
  inset: 36px 0 0;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 16px;
  overflow: auto;
  pointer-events: none;
}

.workspace-search-status > * {
  flex: 0 1 auto;
  pointer-events: auto;
}

@media (max-width: 960px) {
  .workspace-mode-body > .workspace-grid-fill {
    min-height: 320px;
  }
}
</style>
