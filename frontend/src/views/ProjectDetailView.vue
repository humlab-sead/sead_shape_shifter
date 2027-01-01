<template>
  <v-container fluid class="pa-6 pt-3">
    <!-- Header -->
    <v-row>
      <v-col>
        <!-- The header wraps, so that all buttons can be reached when the Advisor makes the page narrower. -->
        <div class="d-flex flex-wrap align-center justify-space-between gap-2 mb-3">
          <div class="d-flex align-center">
            <v-btn icon="mdi-arrow-left" variant="text" @click="$router.push({ name: 'projects' })" />
            <div class="ml-2">
              <div class="d-flex align-center">
                <h1 class="text-h4">{{ projectName }}</h1>
                <v-chip
                  v-if="entityCount > 0"
                  size="small"
                  variant="outlined"
                  prepend-icon="mdi-cube-outline"
                  class="ml-2"
                >
                  {{ entityCount }} {{ entityCount === 1 ? 'entity' : 'entities' }}
                </v-chip>
              </div>
              <div v-if="validationResult" class="d-flex align-center mt-1">
                <v-chip size="small" :color="validationChipColor" variant="tonal" :prepend-icon="validationChipIcon">
                  {{ validationChipText }}
                </v-chip>
              </div>
            </div>
          </div>

          <div class="d-flex flex-wrap gap-2">
            <v-btn
              v-if="advisorEnabled"
              variant="outlined"
              prepend-icon="mdi-chat-question-outline"
              data-testid="advisor-button"
              :aria-expanded="showAdvisor"
              @click="showAdvisor = !showAdvisor"
            >
              Advisor
              <v-tooltip activator="parent">Ask questions about this project</v-tooltip>
            </v-btn>
            <v-btn variant="outlined" prepend-icon="mdi-play-circle" color="success" @click="showExecuteDialog = true">
              Execute
              <v-tooltip activator="parent">Execute the full workflow and export data</v-tooltip>
            </v-btn>
            <v-btn variant="outlined" prepend-icon="mdi-history" color="success" @click="openBackupsDialog">
              Backups
              <v-tooltip activator="parent">View and restore previous versions of this project</v-tooltip>
            </v-btn>
            <v-btn variant="outlined" prepend-icon="mdi-refresh" @click="handleRefresh">
              Refresh
              <v-tooltip activator="parent">Reload project from disk (force refresh cache)</v-tooltip>
            </v-btn>
            <v-btn
              variant="outlined"
              color="success"
              prepend-icon="mdi-content-save"
              :disabled="!hasUnsavedChanges"
              @click="handleSave"
            >
              Save Changes
              <v-tooltip activator="parent">Save changes to the project configuration</v-tooltip>
            </v-btn>
          </div>
        </div>
      </v-col>
    </v-row>

    <!-- Session Indicator -->
    <session-indicator v-if="projectName" :project-name="projectName" class="mb-4" />

    <!-- Loading State -->
    <v-row v-if="projectLoading">
      <v-col cols="12" class="text-center py-12">
        <v-progress-circular indeterminate color="primary" size="64" />
        <p class="mt-4 text-grey">Loading project...</p>
      </v-col>
    </v-row>

    <!-- Error State -->
    <v-alert v-else-if="projectError" type="error" variant="tonal">
      <v-alert-title>Error Loading Project</v-alert-title>
      {{ projectError }}
      <template #append>
        <v-btn variant="text" @click="handleRefresh">Retry</v-btn>
      </template>
    </v-alert>

    <!-- Main Content -->
    <v-row v-else-if="selectedProject">
      <v-col cols="12">
        <v-alert v-if="loadWarnings.length > 0" type="warning" variant="tonal" class="mb-4">
          <v-alert-title>Load-Time Normalizations Detected</v-alert-title>
          <div class="text-body-2 mb-2">
            Coercible fixed-entity values were normalized in memory while loading. Save the project to persist these
            changes.
          </div>
          <ul class="pl-4 mb-0">
            <li v-for="warning in loadWarnings" :key="warning">{{ warning }}</li>
          </ul>
        </v-alert>

        <v-alert v-if="loadErrors.length > 0" type="error" variant="tonal" class="mb-4">
          <v-alert-title>Project Load Errors</v-alert-title>
          <div class="text-body-2 mb-2">
            Correct these configuration errors before validating or processing this project.
          </div>
          <ul class="pl-4 mb-0">
            <li v-for="(loadError, index) in loadErrors" :key="`${loadError.code ?? loadError.message}-${index}`">
              {{ loadError.message }}
              <span v-if="loadError.suggestion"> {{ loadError.suggestion }}</span>
            </li>
          </ul>
        </v-alert>

        <v-alert v-if="taskStatusError" type="error" variant="tonal" class="mb-4">
          <v-alert-title>Task Status Unavailable</v-alert-title>
          {{ taskStatusError }}
        </v-alert>

        <v-tabs v-model="activeTab" bg-color="transparent">
          <v-tab value="entities">
            <v-icon icon="mdi-cube-outline" class="mr-2" />
            Entities
          </v-tab>
          <v-tab value="dependencies">
            <v-icon icon="mdi-graph-outline" class="mr-2" />
            Graph
          </v-tab>
          <v-tab value="reconciliation">
            <v-icon icon="mdi-link-variant" class="mr-2" />
            Reconcile
          </v-tab>
          <v-tab value="validation">
            <v-icon icon="mdi-check-circle-outline" class="mr-2" />
            Validate
            <v-badge
              v-if="validationResult && (hasErrors || hasWarnings)"
              :content="errorCount + warningCount"
              :color="hasErrors ? 'error' : 'warning'"
              inline
              class="ml-2"
            />
          </v-tab>
          <v-tab value="dispatch">
            <v-icon icon="mdi-send" class="mr-2" />
            Dispatch
          </v-tab>
          <v-tab value="data-sources">
            <v-icon icon="mdi-database-outline" class="mr-2" />
            Data Sources
          </v-tab>
          <v-tab value="metadata">
            <v-icon icon="mdi-information-outline" class="mr-2" />
            Metadata
          </v-tab>
          <v-tab value="files">
            <v-icon icon="mdi-file-upload-outline" class="mr-2" />
            Files
          </v-tab>
          <v-tab value="yaml">
            <v-icon icon="mdi-code-braces" class="mr-2" />
            YAML
          </v-tab>
        </v-tabs>

        <v-window v-model="activeTab" class="mt-4">
          <!-- Entities Tab -->
          <v-window-item value="entities">
            <entity-list-card
              :project-name="projectName"
              :entity-to-edit="entityToEdit"
              :entity-edit-focus="entityEditFocus"
              :advisor-enabled="advisorEnabled"
              @ask-advisor="(entityName) => handleAskAdvisor({ kind: 'entity', entityName })"
              @entity-updated="handleEntityUpdated"
              @entity-edit-request-consumed="handleEntityEditRequestConsumed"
            />
          </v-window-item>

          <!-- Dependencies Tab -->
          <v-window-item value="dependencies">
            <!-- Circular Dependencies Alert -->
            <circular-dependency-alert v-if="hasCircularDependencies" :cycles="cycles" class="mb-4" />

            <!-- Graph Controls -->
            <v-card variant="outlined" class="mb-4">
              <v-card-text class="d-flex align-center gap-4">
                <!-- Task Filter Dropdown -->
                <task-filter-dropdown
                  v-model="currentTaskFilter"
                  :task-status="taskStatusStore.taskStatus"
                  @initialize="handleInitializeTaskList"
                  @create-todo="handleCreateTodoEntity"
                />

                <v-divider vertical />

                <!-- Graph Layout Dropdown -->
                <graph-layout-dropdown
                  v-model:layout-type="layoutType"
                  :has-custom-layout="hasCustomLayout"
                  :saving="savingLayout"
                  @save-custom="handleSaveCustomLayout"
                  @clear-custom="handleClearCustomLayout"
                />

                <v-divider vertical />

                <!-- Color By Dropdown -->
                <v-menu offset-y>
                  <template #activator="{ props: menuProps }">
                    <v-btn
                      v-bind="menuProps"
                      size="small"
                      variant="tonal"
                      prepend-icon="mdi-palette-outline"
                      append-icon="mdi-menu-down"
                      color="primary"
                      class="text-capitalize"
                    >
                      {{ colorByOptions.find((opt) => opt.value === colorByMode)?.title || 'Task Status' }}
                    </v-btn>
                  </template>

                  <v-list density="compact" min-width="160">
                    <v-list-item
                      v-for="option in colorByOptions"
                      :key="option.value"
                      :active="colorByMode === option.value"
                      @click="colorByMode = option.value"
                    >
                      <v-list-item-title>{{ option.title }}</v-list-item-title>
                    </v-list-item>
                  </v-list>
                </v-menu>

                <v-divider vertical />

                <!-- Graph Display Options -->
                <graph-display-options-dropdown :options="displayOptions" @update:options="updateDisplayOptions" />

                <v-spacer />
              </v-card-text>
            </v-card>

            <!-- Loading State (only on initial load, not during refresh) -->
            <v-card v-if="dependenciesLoading && !dependencyGraph" variant="outlined" class="text-center py-12">
              <v-progress-circular indeterminate color="primary" size="64" />
              <p class="mt-4 text-grey">Loading dependency graph...</p>
            </v-card>

            <!-- Error State -->
            <v-alert v-else-if="dependenciesError" type="error" variant="tonal">
              <v-alert-title>Error Loading Graph</v-alert-title>
              {{ dependenciesError }}
              <template #append>
                <v-btn variant="text" @click="handleRefreshDependencies">Retry</v-btn>
              </template>
            </v-alert>

            <!-- Graph Container -->
            <v-card v-else variant="outlined" class="graph-card">
              <v-card-text class="pa-0 graph-card-content">
                <div ref="graphContainer" class="graph-container" />

                <!-- Stats Overlay (top-left) -->
                <div class="graph-stats-overlay">
                  <v-card variant="flat" class="stats-card stats-card--summary">
                    <v-card-text class="pa-2">
                      <!-- Task Completion -->
                      <div v-if="taskStatusStore.taskStatus" class="mb-2">
                        <v-row no-gutters align="center" class="mb-1">
                          <v-col cols="auto" class="mr-2">
                            <v-icon :icon="completionIcon" :color="completionColor" size="small" />
                          </v-col>
                          <v-col>
                            <div class="text-caption task-completion-summary">
                              <span class="font-weight-medium">{{ taskStats.done }}</span>
                              <span class="text-medium-emphasis"> of </span>
                              <span class="font-weight-medium">{{ taskStats.total }}</span>
                              <span class="text-medium-emphasis"> done</span>
                            </div>
                          </v-col>
                          <v-col cols="auto" class="ml-2">
                            <v-chip class="task-completion-chip" :color="completionColor" size="x-small" variant="flat">
                              {{ Math.round(taskStats.completion_percentage) }}%
                            </v-chip>
                          </v-col>
                        </v-row>
                        <v-progress-linear
                          :model-value="taskStats.completion_percentage"
                          :color="completionColor"
                          height="3"
                          rounded
                        />
                      </div>

                      <!-- Node/Edge Counts -->
                      <div class="d-flex gap-1 mb-2">
                        <v-chip size="x-small" variant="flat" color="primary">
                          <v-icon icon="mdi-cube-outline" size="x-small" class="mr-1" />
                          {{ depStatistics.nodeCount }}
                        </v-chip>
                        <v-chip size="x-small" variant="flat" color="secondary">
                          <v-icon icon="mdi-arrow-right" size="x-small" class="mr-1" />
                          {{ depStatistics.edgeCount }}
                        </v-chip>
                      </div>
                    </v-card-text>
                  </v-card>

                  <v-card
                    v-if="colorByMode === 'task' || colorByMode === 'type'"
                    variant="flat"
                    class="stats-card stats-card--legend"
                  >
                    <v-card-text class="pa-2">
                      <!-- Task Status Legend -->
                      <div v-if="colorByMode === 'task'" class="text-caption text-medium-emphasis">
                        <div class="mb-1" style="font-size: 10px; font-weight: 500">Task Status</div>
                        <div class="d-flex align-center gap-1 mb-1">
                          <div style="width: 10px; height: 10px; background-color: #fdd835; border-radius: 50%" />
                          <span style="font-size: 10px">&nbsp;Todo</span>
                        </div>
                        <div class="d-flex align-center gap-1 mb-1">
                          <div style="width: 10px; height: 10px; background-color: #2196f3; border-radius: 50%" />
                          <span style="font-size: 10px">&nbsp;Ongoing</span>
                        </div>
                        <div class="d-flex align-center gap-1 mb-1">
                          <div style="width: 10px; height: 10px; background-color: #43a047; border-radius: 50%" />
                          <span style="font-size: 10px">&nbsp;Done</span>
                        </div>
                        <div class="d-flex align-center gap-1 mb-1">
                          <div style="width: 10px; height: 10px; background-color: #9e9e9e; border-radius: 50%" />
                          <span style="font-size: 10px">&nbsp;Ignored</span>
                        </div>
                        <div class="d-flex align-center gap-1 mb-1">
                          <div
                            style="
                              position: relative;
                              width: 10px;
                              height: 10px;
                              border-radius: 50%;
                              background-color: #b0bec5;
                            "
                          >
                            <div
                              style="
                                position: absolute;
                                inset: 3px;
                                border-radius: 50%;
                                background-color: #ffffff;
                                border: 1px solid #0f172a;
                              "
                            />
                          </div>
                          <span style="font-size: 10px">&nbsp;Has note</span>
                        </div>
                      </div>

                      <!-- Entity Type Legend -->
                      <div v-else-if="colorByMode === 'type'" class="text-caption text-medium-emphasis">
                        <div class="mb-1" style="font-size: 10px; font-weight: 500">Entity Type</div>
                        <div class="d-flex align-center gap-1 mb-1">
                          <div style="width: 10px; height: 10px; background-color: #6a1b9a; border-radius: 50%" />
                          <span style="font-size: 10px">&nbsp;Fixed</span>
                        </div>
                        <div class="d-flex align-center gap-1 mb-1">
                          <div style="width: 10px; height: 10px; background-color: #2e7d32; border-radius: 50%" />
                          <span style="font-size: 10px">&nbsp;SQL</span>
                        </div>
                        <div class="d-flex align-center gap-1 mb-1">
                          <div style="width: 10px; height: 10px; background-color: #1976d2; border-radius: 50%" />
                          <span style="font-size: 10px">&nbsp;Derived</span>
                        </div>
                        <div class="d-flex align-center gap-1 mb-1">
                          <div style="width: 10px; height: 10px; background-color: #ef5350; border-radius: 50%" />
                          <span style="font-size: 10px">&nbsp;Cyclic error</span>
                        </div>
                      </div>
                    </v-card-text>
                  </v-card>
                </div>

                <!-- Floating Action Buttons -->
                <div class="graph-fab-container">
                  <v-btn icon size="small" class="graph-fab" @click="handleFit">
                    <v-icon>mdi-fit-to-screen</v-icon>
                    <v-tooltip activator="parent" location="left">Fit to Screen</v-tooltip>
                  </v-btn>

                  <v-btn icon size="small" class="graph-fab" @click="handleZoomIn">
                    <v-icon>mdi-magnify-plus</v-icon>
                    <v-tooltip activator="parent" location="left">Zoom In</v-tooltip>
                  </v-btn>

                  <v-btn icon size="small" class="graph-fab" @click="handleZoomOut">
                    <v-icon>mdi-magnify-minus</v-icon>
                    <v-tooltip activator="parent" location="left">Zoom Out</v-tooltip>
                  </v-btn>

                  <v-btn icon size="small" class="graph-fab" @click="handleResetView">
                    <v-icon>mdi-refresh</v-icon>
                    <v-tooltip activator="parent" location="left">Reset View</v-tooltip>
                  </v-btn>

                  <v-btn
                    icon
                    size="small"
                    class="graph-fab"
                    :disabled="nodeLabelFontSize <= MIN_NODE_LABEL_FONT_SIZE"
                    @click="handleDecreaseNodeLabelFontSize"
                  >
                    <v-icon>mdi-format-font-size-decrease</v-icon>
                    <v-tooltip activator="parent" location="left">
                      Decrease Label Size ({{ nodeLabelFontSize }}px)
                    </v-tooltip>
                  </v-btn>

                  <v-btn
                    icon
                    size="small"
                    class="graph-fab"
                    :disabled="nodeLabelFontSize >= MAX_NODE_LABEL_FONT_SIZE"
                    @click="handleIncreaseNodeLabelFontSize"
                  >
                    <v-icon>mdi-format-font-size-increase</v-icon>
                    <v-tooltip activator="parent" location="left">
                      Increase Label Size ({{ nodeLabelFontSize }}px)
                    </v-tooltip>
                  </v-btn>

                  <v-divider class="my-1" />

                  <v-btn icon size="small" class="graph-fab" color="primary" @click="handleCreateNewNode">
                    <v-icon>mdi-plus-circle-outline</v-icon>
                    <v-tooltip activator="parent" location="left">Create New Node</v-tooltip>
                  </v-btn>

                  <v-divider class="my-1" />

                  <v-btn icon size="small" class="graph-fab" @click="handleExportPNG">
                    <v-icon>mdi-download</v-icon>
                    <v-tooltip activator="parent" location="left">Export PNG</v-tooltip>
                  </v-btn>
                </div>
              </v-card-text>
            </v-card>

            <!-- Context Menu -->
            <graph-node-context-menu
              v-model="showContextMenu"
              :x="contextMenuX"
              :y="contextMenuY"
              :entity-name="contextMenuEntity"
              :task-status="taskStatusStore.getEntityStatus(contextMenuEntity || '')"
              @edit="handleContextMenuEdit"
              @preview="handleContextMenuPreview"
              @duplicate="handleContextMenuDuplicate"
              @delete="handleContextMenuDelete"
              @verify-entity="handleVerifyEntity"
              @mark-complete="handleMarkComplete"
              @mark-ignored="handleMarkIgnored"
              @mark-ongoing="handleMarkOngoing"
              @reset-status="handleResetStatus"
              @edit-note="handleEditNote"
              @remove-note="handleRemoveNote"
            />

            <!-- Entity Details Drawer -->
            <v-navigation-drawer v-model="showDetailsDrawer" location="right" temporary width="500">
              <template v-if="selectedNode">
                <v-toolbar color="primary" density="compact">
                  <v-toolbar-title class="text-subtitle-1">
                    <v-icon size="small" class="mr-2">mdi-dock-right</v-icon>
                    {{ selectedNode }}
                  </v-toolbar-title>
                  <v-spacer />
                  <v-btn
                    v-if="advisorEnabled && !isSelectedNodeDataSource"
                    icon
                    variant="text"
                    size="small"
                    :aria-label="`Ask the Advisor about ${selectedNode}`"
                    data-testid="details-ask-advisor"
                    @click="handleAskAdvisor({ kind: 'entity', entityName: selectedNode })"
                  >
                    <v-icon>mdi-chat-question-outline</v-icon>
                    <v-tooltip activator="parent" location="bottom">Ask the Advisor</v-tooltip>
                  </v-btn>
                  <v-btn icon="mdi-open-in-new" variant="text" size="small" @click="handleEditEntity(selectedNode)">
                    <v-tooltip activator="parent" location="bottom">Open Full Editor</v-tooltip>
                  </v-btn>
                  <v-btn icon="mdi-close" variant="text" size="small" @click="handleCloseQuickEdit" />
                </v-toolbar>

                <div class="drawer-body">
                  <div class="drawer-alerts">
                    <v-alert
                      v-if="isInCycle(selectedNode)"
                      type="warning"
                      variant="tonal"
                      density="compact"
                      class="ma-2"
                    >
                      <v-icon size="small" class="mr-1">mdi-alert</v-icon>
                      Part of circular dependency
                    </v-alert>

                    <v-tabs v-model="detailsDrawerTab" density="compact" class="px-2 pt-2">
                      <v-tab value="note">
                        <v-icon size="small" class="mr-2">mdi-note-edit-outline</v-icon>
                        Note
                      </v-tab>
                      <v-tab value="yaml" :disabled="isSelectedNodeDataSource">
                        <v-icon size="small" class="mr-2">mdi-code-braces</v-icon>
                        YAML
                      </v-tab>
                    </v-tabs>

                    <v-progress-linear v-if="activeDrawerLoading" indeterminate color="primary" />

                    <v-alert
                      v-if="activeDrawerError"
                      type="error"
                      variant="tonal"
                      density="compact"
                      class="ma-2"
                      closable
                      @click:close="clearActiveDrawerError"
                    >
                      {{ activeDrawerError }}
                    </v-alert>
                  </div>

                  <div class="drawer-editor">
                    <v-window v-model="detailsDrawerTab" class="drawer-window" :touch="false">
                      <v-window-item value="note" class="drawer-window-item">
                        <div v-if="isSelectedNodeDataSource" class="data-source-info pa-4">
                          <v-icon size="48" color="grey-lighten-1" class="mb-3">mdi-database</v-icon>
                          <div class="text-subtitle-2 mb-2">Data Source Node</div>
                          <div class="text-caption text-medium-emphasis">
                            Notes are currently available for entity nodes only.
                          </div>
                        </div>
                        <div v-else class="drawer-tab-content pa-3">
                          <div class="text-caption text-medium-emphasis mb-2">
                            Quick task notes for this entity. Markdown is supported.
                          </div>
                          <monaco-text-editor
                            v-model="drawerNoteContent"
                            language="markdown"
                            height="calc(100vh - 260px)"
                            :readonly="drawerNoteLoading || drawerNoteSaving"
                            @change="handleDrawerNoteChange"
                          />
                        </div>
                      </v-window-item>

                      <v-window-item value="yaml" class="drawer-window-item">
                        <div v-if="isSelectedNodeDataSource" class="data-source-info pa-4">
                          <v-icon size="48" color="grey-lighten-1" class="mb-3">mdi-database</v-icon>
                          <div class="text-subtitle-2 mb-2">Data Source Node</div>
                          <div class="text-caption text-medium-emphasis">
                            Data sources cannot be edited from the graph view. Configure data sources in the Data
                            Sources tab.
                          </div>
                        </div>
                        <yaml-editor
                          v-else-if="drawerYamlContent !== null"
                          v-model="drawerYamlContent"
                          height="calc(100vh - 240px)"
                          @change="handleDrawerYamlChange"
                        />
                      </v-window-item>
                    </v-window>
                  </div>
                </div>

                <div v-if="!isSelectedNodeDataSource" class="drawer-footer">
                  <v-divider />
                  <v-card-actions class="pa-3">
                    <v-btn
                      variant="text"
                      @click="handleCloseQuickEdit"
                      :disabled="drawerYamlSaving || drawerNoteSaving"
                    >
                      Cancel
                    </v-btn>
                    <v-spacer />
                    <template v-if="detailsDrawerTab === 'note'">
                      <v-btn
                        variant="text"
                        color="error"
                        :disabled="drawerNoteLoading || drawerNoteSaving || !drawerOriginalNoteContent"
                        @click="handleRemoveDrawerNote"
                      >
                        Remove Note
                      </v-btn>
                      <v-btn
                        color="primary"
                        variant="flat"
                        prepend-icon="mdi-content-save"
                        :loading="drawerNoteSaving"
                        :disabled="!drawerNoteHasChanges || drawerNoteLoading"
                        @click="handleSaveDrawerNote"
                      >
                        Save Note
                      </v-btn>
                    </template>
                    <v-btn
                      v-else
                      color="primary"
                      variant="flat"
                      prepend-icon="mdi-content-save"
                      :loading="drawerYamlSaving"
                      :disabled="!drawerYamlHasChanges || drawerYamlLoading"
                      @click="handleSaveQuickEdit"
                    >
                      Save YAML
                    </v-btn>
                  </v-card-actions>
                </div>
              </template>
            </v-navigation-drawer>
          </v-window-item>

          <!-- Reconciliation Tab -->
          <v-window-item value="reconciliation">
            <reconciliation-view v-if="isTabVisited('reconciliation')" :project-name="projectName" />
          </v-window-item>

          <!-- Data Sources Tab -->
          <v-window-item value="data-sources">
            <project-data-sources
              v-if="isTabVisited('data-sources')"
              :project-name="projectName"
              @updated="handleDataSourcesUpdated"
            />
          </v-window-item>

          <!-- Validation Tab -->
          <v-window-item value="validation">
            <validation-panel
              :project-name="projectName"
              :validation-result="mergedValidationResult"
              :loading="validationLoading"
              :data-validation-loading="dataValidationLoading"
              :conformance-validation-loading="conformanceValidationLoading"
              :available-entities="entityNames"
              :advisor-enabled="advisorEnabled"
              @ask-advisor="(message) => handleAskAdvisor({ kind: 'message', message })"
              @validate="handleValidate"
              @validate-data="handleDataValidate"
              @validate-target-model="handleConformanceValidate"
              @open-entity="handleOpenValidationEntity"
              @troubleshoot="handleTroubleshoot"
              @apply-fix="handleApplyFix"
              @apply-all-fixes="handleApplyAllFixes"
            />
          </v-window-item>

          <!-- Metadata Tab -->
          <v-window-item value="metadata">
            <metadata-editor v-if="isTabVisited('metadata')" :project-name="projectName" />
          </v-window-item>

          <!-- Files Tab -->
          <v-window-item value="files">
            <project-file-upload-card v-if="isTabVisited('files')" :project-name="projectName" />
          </v-window-item>

          <!-- Dispatch Tab -->
          <v-window-item value="dispatch">
            <v-card variant="outlined">
              <v-card-title class="d-flex align-center">
                <v-icon icon="mdi-send" class="mr-2" />
                Dispatch Data to Target System
              </v-card-title>
              <v-card-text>
                <ingester-form
                  v-if="isTabVisited('dispatch')"
                  :project-name="projectName"
                  :project-loading="projectLoading"
                />
              </v-card-text>
            </v-card>
          </v-window-item>

          <!-- YAML Tab -->
          <v-window-item value="yaml">
            <!-- The target model sub-tab is available for project-local and shared file references. -->
            <v-tabs v-if="hasTargetModelYaml" v-model="activeYamlSubTab" density="compact" class="mb-3">
              <v-tab value="project-yaml" prepend-icon="mdi-code-braces">Project YAML</v-tab>
              <v-tab value="target-model-yaml" prepend-icon="mdi-target">Target Model</v-tab>
            </v-tabs>

            <v-window v-model="activeYamlSubTab">
              <!-- Project YAML sub-tab (always present) -->
              <v-window-item value="project-yaml">
                <v-card variant="outlined">
                  <v-card-title class="d-flex align-center justify-space-between">
                    <div>
                      <v-icon icon="mdi-code-braces" class="mr-2" />
                      Edit Project YAML
                    </div>
                    <div class="d-flex gap-2">
                      <v-btn
                        variant="outlined"
                        prepend-icon="mdi-refresh"
                        size="small"
                        :loading="yamlLoading"
                        @click="handleLoadYaml"
                      >
                        Reload
                      </v-btn>
                      <v-btn
                        color="primary"
                        prepend-icon="mdi-content-save"
                        size="small"
                        :loading="yamlSaving"
                        :disabled="!yamlHasChanges"
                        @click="handleSaveYaml"
                      >
                        Save YAML
                      </v-btn>
                    </div>
                  </v-card-title>
                  <v-card-text>
                    <v-alert
                      v-if="yamlError"
                      type="error"
                      variant="tonal"
                      density="compact"
                      class="mb-4"
                      closable
                      @click:close="yamlError = null"
                    >
                      {{ yamlError }}
                    </v-alert>

                    <yaml-editor
                      v-if="rawYamlContent !== null"
                      v-model="rawYamlContent"
                      height="calc(100vh - 450px)"
                      :readonly="false"
                      :validate-on-change="true"
                      @change="handleYamlChange"
                    />

                    <div v-else class="text-center py-12">
                      <v-progress-circular indeterminate color="primary" />
                      <p class="mt-4 text-grey">Loading YAML content...</p>
                    </div>
                  </v-card-text>
                </v-card>
              </v-window-item>

              <v-window-item v-if="hasTargetModelYaml" value="target-model-yaml">
                <v-card variant="outlined">
                  <v-card-title class="d-flex align-center justify-space-between">
                    <div>
                      <v-icon icon="mdi-target" class="mr-2" />
                      {{ isSharedTargetModel ? 'View Target Model YAML' : 'Edit Target Model YAML' }}
                    </div>
                    <div class="d-flex gap-2">
                      <v-menu>
                        <template v-slot:activator="{ props }">
                          <v-btn
                            variant="outlined"
                            prepend-icon="mdi-download"
                            size="small"
                            :loading="targetModelDocsDownloading"
                            v-bind="props"
                          >
                            Download Docs
                          </v-btn>
                        </template>
                        <v-list density="compact">
                          <v-list-item @click="handleDownloadTargetModelDocs('html')">
                            <v-list-item-title>
                              <v-icon icon="mdi-web" size="small" class="mr-2" />HTML (Interactive)
                            </v-list-item-title>
                          </v-list-item>
                          <v-list-item @click="handleDownloadTargetModelDocs('markdown')">
                            <v-list-item-title>
                              <v-icon icon="mdi-language-markdown" size="small" class="mr-2" />Markdown
                            </v-list-item-title>
                          </v-list-item>
                          <v-list-item @click="handleDownloadTargetModelDocs('excel')">
                            <v-list-item-title>
                              <v-icon icon="mdi-file-excel" size="small" class="mr-2" />Excel Spreadsheet
                            </v-list-item-title>
                          </v-list-item>
                          <v-list-item @click="handleDownloadTargetModelDocs('schema-reference')">
                            <v-list-item-title>
                              <v-icon icon="mdi-file-document-outline" size="small" class="mr-2" />Schema Reference
                              (Markdown)
                            </v-list-item-title>
                          </v-list-item>
                        </v-list>
                      </v-menu>
                      <v-btn
                        variant="outlined"
                        prepend-icon="mdi-refresh"
                        size="small"
                        :loading="targetModelYamlLoading"
                        @click="handleLoadTargetModelYaml"
                      >
                        Reload
                      </v-btn>
                      <v-btn
                        v-if="!isSharedTargetModel"
                        data-testid="save-target-model-yaml"
                        color="primary"
                        prepend-icon="mdi-content-save"
                        size="small"
                        :loading="targetModelYamlSaving"
                        :disabled="!targetModelYamlHasChanges"
                        @click="handleSaveTargetModelYaml"
                      >
                        Save YAML
                      </v-btn>
                    </div>
                  </v-card-title>
                  <v-card-text>
                    <v-alert v-if="isSharedTargetModel" type="info" variant="tonal" density="compact" class="mb-4">
                      This shared target model is read-only. Download its documentation or edit the managed file outside
                      this project.
                    </v-alert>
                    <v-alert
                      v-if="targetModelYamlError"
                      type="error"
                      variant="tonal"
                      density="compact"
                      class="mb-4"
                      closable
                      @click:close="targetModelYamlError = null"
                    >
                      {{ targetModelYamlError }}
                    </v-alert>

                    <yaml-editor
                      v-if="targetModelYamlContent !== null"
                      v-model="targetModelYamlContent"
                      height="calc(100vh - 450px)"
                      :readonly="isSharedTargetModel"
                      :validate-on-change="true"
                      mode="target-model"
                      @change="handleTargetModelYamlChange"
                    />

                    <div v-else class="text-center py-12">
                      <v-progress-circular indeterminate color="primary" />
                      <p class="mt-4 text-grey">Loading target model YAML content...</p>
                    </div>
                  </v-card-text>
                </v-card>
              </v-window-item>
            </v-window>
          </v-window-item>
        </v-window>
      </v-col>
    </v-row>

    <!-- Backups Dialog -->
    <v-dialog v-model="showBackupsDialog" max-width="600">
      <v-card>
        <v-card-title>
          <v-icon icon="mdi-history" class="mr-2" />
          Project Backups
        </v-card-title>
        <v-card-text>
          <v-list v-if="backups.length > 0">
            <v-list-item
              v-for="backup in backups"
              :key="backup.file_name"
              @click="handleRestoreBackup(backup.file_name)"
            >
              <template #prepend>
                <v-icon icon="mdi-file-clock-outline" />
              </template>
              <v-list-item-title>{{ backup.file_name }}</v-list-item-title>
              <v-list-item-subtitle>
                {{ formatBackupDate(backup.created_at) }}
              </v-list-item-subtitle>
              <template #append>
                <v-btn
                  icon="mdi-restore"
                  variant="text"
                  size="small"
                  @click.stop="handleRestoreBackup(backup.file_name)"
                />
              </template>
            </v-list-item>
          </v-list>
          <v-alert v-else type="info" variant="tonal"> No backups available for this project. </v-alert>
        </v-card-text>
        <v-card-actions>
          <v-spacer />
          <v-btn variant="text" @click="showBackupsDialog = false"> Close </v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>

    <!-- Preview Fixes Modal -->
    <preview-fixes-modal
      v-model:show="showPreviewModal"
      :preview="fixPreview"
      :loading="fixPreviewLoading"
      :error="fixPreviewError"
      @apply="handleApplyFixesConfirmed"
      @cancel="handleCancelPreview"
    />

    <v-dialog v-model="showCreateTodoDialog" max-width="560">
      <v-card>
        <v-card-title>Add Todo Entity</v-card-title>
        <v-card-text>
          <v-alert v-if="createTodoError" type="error" variant="tonal" class="mb-4">
            {{ createTodoError }}
          </v-alert>

          <v-text-field
            v-model="createTodoEntityName"
            label="Entity name"
            placeholder="sample_type"
            hint="Use a new snake_case name for a planned entity."
            persistent-hint
            :error="createTodoEntityName.trim().length > 0 && !isCreateTodoNameValid"
            :error-messages="createTodoNameError ? [createTodoNameError] : []"
            :disabled="createTodoSaving"
            @keydown.enter.prevent="handleSubmitCreateTodo"
          />

          <v-textarea
            v-model="createTodoNote"
            label="Optional task note"
            placeholder="Add context about why this entity is planned or still missing."
            rows="4"
            auto-grow
            :disabled="createTodoSaving"
          />
        </v-card-text>
        <v-card-actions>
          <v-spacer />
          <v-btn variant="text" :disabled="createTodoSaving" @click="closeCreateTodoDialog">Cancel</v-btn>
          <v-btn
            color="primary"
            variant="flat"
            :loading="createTodoSaving"
            :disabled="!canSubmitCreateTodo"
            @click="handleSubmitCreateTodo"
          >
            Add Todo Entity
          </v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>

    <link-troubleshooter-dialog
      v-if="troubleshootMessage"
      v-model="showLinkTroubleshooter"
      :project-name="projectName"
      :message="troubleshootMessage"
    />

    <!-- AI Project Advisor -->
    <advisor-drawer
      v-if="advisorEnabled"
      v-model="showAdvisor"
      :has-unsaved-changes="hasUnsavedChanges || yamlHasChanges"
    />

    <!-- Execute Dialog -->
    <execute-dialog v-model="showExecuteDialog" :project-name="projectName" @executed="handleExecuted" />

    <!-- Entity Editor Overlay (for graph double-click) -->
    <entity-form-dialog
      v-if="entityStore.overlayEntityName"
      v-model="entityStore.showEditorOverlay"
      :project-name="projectName"
      :entity="overlayEntity"
      :initial-tab="entityStore.overlayInitialTab"
      mode="edit"
      @saved="handleOverlayEntitySaved"
      @update:modelValue="handleOverlayClose"
    />

    <!-- Success Snackbar with Animation -->
    <v-scale-transition>
      <template #default>
        <v-snackbar v-if="showSuccessSnackbar" v-model="showSuccessSnackbar" color="success" timeout="3000">
          {{ successMessage }}
          <template #actions>
            <v-btn variant="text" @click="showSuccessSnackbar = false"> Close </v-btn>
          </template>
        </v-snackbar>
      </template>
    </v-scale-transition>
    <v-snackbar v-model="showErrorSnackbar" color="error" timeout="6000">
      {{ errorMessage }}
      <template #actions>
        <v-btn variant="text" @click="showErrorSnackbar = false">Close</v-btn>
      </template>
    </v-snackbar>
  </v-container>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, watch, nextTick } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useTheme } from 'vuetify'
import { storeToRefs } from 'pinia'
import { api } from '@/api'
import { useProjects, useEntities, useValidation, useDependencies, useCytoscape } from '@/composables'
import { useDataValidation } from '@/composables/useDataValidation'
import { useConformanceValidation } from '@/composables/useConformanceValidation'
import { useEntityPreview } from '@/composables/useEntityPreview'
import { useSession } from '@/composables/useSession'
import { getTaskStatusNodeClasses, shouldShowNodeForTaskFilter } from '@/utils/taskGraph'
import { useAdvisorStore, type AdvisorSelection } from '@/stores/advisor'
import { useEntityStore } from '@/stores/entity'
import { useTaskStatusStore } from '@/stores/taskStatus'
import { getErrorMessage, isHttpError } from '@/utils/errors'
import { mergeValidationResults } from '@/utils/mergeValidationResults'
import type { CustomGraphLayout, ValidationEntityFocus, ValidationError, ValidationResult } from '@/types'
import type { GraphColorByMode } from '@/utils/taskGraph'
import type { TaskFilter } from '@/components/dependencies/TaskFilterDropdown.vue'
import AdvisorDrawer from '@/components/advisor/AdvisorDrawer.vue'
import EntityListCard from '@/components/entities/EntityListCard.vue'
import EntityFormDialog from '@/components/entities/EntityFormDialog.vue'
import ValidationPanel from '@/components/validation/ValidationPanel.vue'
import LinkTroubleshooterDialog from '@/components/validation/LinkTroubleshooterDialog.vue'
import PreviewFixesModal from '@/components/validation/PreviewFixesModal.vue'
import ProjectDataSources from '@/components/ProjectDataSources.vue'
import SessionIndicator from '@/components/SessionIndicator.vue'
import CircularDependencyAlert from '@/components/dependencies/CircularDependencyAlert.vue'
import GraphNodeContextMenu from '@/components/dependencies/GraphNodeContextMenu.vue'
import TaskFilterDropdown from '@/components/dependencies/TaskFilterDropdown.vue'
import GraphDisplayOptionsDropdown from '@/components/dependencies/GraphDisplayOptionsDropdown.vue'
import type { GraphDisplayOptions } from '@/components/dependencies/GraphDisplayOptionsDropdown.vue'
import GraphLayoutDropdown from '@/components/dependencies/GraphLayoutDropdown.vue'
import ReconciliationView from '@/components/reconciliation/ReconciliationView.vue'
import MetadataEditor from '@/components/MetadataEditor.vue'
import YamlEditor from '@/components/common/YamlEditor.vue'
import MonacoTextEditor from '@/components/common/MonacoTextEditor.vue'
import ExecuteDialog from '@/components/execute/ExecuteDialog.vue'
import IngesterForm from '@/components/ingester/IngesterForm.vue'
import ProjectFileUploadCard from '@/components/projects/ProjectFileUploadCard.vue'

const route = useRoute()
const router = useRouter()
const theme = useTheme()
const projectName = computed(() => route.params.name as string)

// Composables
const {
  selectedProject,
  loading: projectLoading,
  error: projectError,
  hasUnsavedChanges,
  backups,
  select,
  refresh,
  clearError,
  fetchBackups,
  restore,
  markAsChanged,
} = useProjects({ autoFetch: false })

const {
  entityCount,
  entities,
  fetch: fetchEntities,
} = useEntities({
  projectName: projectName.value,
  autoFetch: true,
})

const entityNames = computed(() => {
  return entities.value?.map((e) => e.name) ?? []
})

// Dependencies management
const {
  dependencyGraph,
  loading: dependenciesLoading,
  error: dependenciesError,
  hasCircularDependencies,
  cycles,
  statistics: depStatistics,
  fetch: fetchDependencies,
  isInCycle,
  clearError: clearDependenciesError,
} = useDependencies({
  projectName: projectName.value,
  autoFetch: true,
})

// Session management
const { startSession, saveWithVersionCheck, hasActiveSession } = useSession()

// Entity preview
const { previewEntity } = useEntityPreview()

const {
  validationResult,
  loading: validationLoading,
  hasErrors,
  hasWarnings,
  errorCount,
  warningCount,
  validate,
  validateEntity,
} = useValidation({
  projectName: projectName.value,
  autoValidate: false,
})

const {
  loading: dataValidationLoading,
  result: dataValidationResult,
  validateData,
  previewFixes,
  applyFixes,
  autoFixableIssues,
} = useDataValidation()

const {
  loading: conformanceValidationLoading,
  result: conformanceValidationResult,
  validateConformance,
} = useConformanceValidation()

// Local state
const activeTab = ref('entities')

// Tabs whose content loads data in onMounted. Their content mounts only after the
// operator first opens the tab, so opening a project does not run reconciliation,
// data-source, metadata, file, or ingester loading for tabs nobody looked at.
const visitedTabs = ref<Record<string, boolean>>({ [activeTab.value]: true })

function isTabVisited(tab: string): boolean {
  return visitedTabs.value[tab] === true
}

const activeYamlSubTab = ref('project-yaml')
const showBackupsDialog = ref(false)
const showExecuteDialog = ref(false)
const showLinkTroubleshooter = ref(false)
const troubleshootMessage = ref<ValidationError | null>(null)
const showSuccessSnackbar = ref(false)
const successMessage = ref('')
const showErrorSnackbar = ref(false)
const errorMessage = ref('')
const showPreviewModal = ref(false)
const showCreateTodoDialog = ref(false)
const fixPreview = ref<any>(null)
const fixPreviewLoading = ref(false)
const fixPreviewError = ref<string | null>(null)
const entityToEdit = ref<string | null>(null)
const entityEditFocus = ref<ValidationEntityFocus | null>(null)
const createTodoEntityName = ref('')
const createTodoNote = ref('')
const createTodoSaving = ref(false)
const createTodoError = ref<string | null>(null)

watch(showLinkTroubleshooter, (isOpen) => {
  if (!isOpen) {
    troubleshootMessage.value = null
  }
})

// Graph state
const graphContainer = ref<HTMLElement | null>(null)
const layoutType = ref<'hierarchical' | 'force' | 'custom'>('force')
const customLayout = ref<CustomGraphLayout | null>(null)
const hasCustomLayout = ref(false)
const savingLayout = ref(false)
const displayOptions = ref<GraphDisplayOptions>({
  nodeLabels: true,
  edgeLabels: true,
  showForeignKeyEdges: true,
  showProvidesEdges: true,
  showSources: false,
  showSourceEntities: false,
})
const highlightCycles = ref(true)
const showDetailsDrawer = ref(false)
const selectedNode = ref<string | null>(null)
const detailsDrawerTab = ref<'note' | 'yaml'>('note')

// AI Project Advisor. The store clears the chat when another project is opened.
const advisorStore = useAdvisorStore()
const { enabled: advisorEnabled } = storeToRefs(advisorStore)
const showAdvisor = ref(false)

watch(
  projectName,
  (name) => {
    if (name) void advisorStore.openProject(name)
  },
  { immediate: true }
)

function handleAskAdvisor(selection: AdvisorSelection) {
  advisorStore.select(selection)
  showAdvisor.value = true
}

// Both drawers open on the right, so only one of them is open at a time.
watch(showAdvisor, (isOpen) => {
  if (isOpen) showDetailsDrawer.value = false
})
watch(showDetailsDrawer, (isOpen) => {
  if (isOpen) showAdvisor.value = false
})

// Quick YAML editor state (drawer)
const drawerYamlContent = ref<string | null>(null)
const drawerOriginalYamlContent = ref<string | null>(null)
const drawerYamlLoading = ref(false)
const drawerYamlSaving = ref(false)
const drawerYamlError = ref<string | null>(null)
const drawerYamlHasChanges = ref(false)
const drawerYamlLoadedEntity = ref<string | null>(null)

// Drawer note state
const drawerNoteContent = ref('')
const drawerOriginalNoteContent = ref('')
const drawerNoteLoading = ref(false)
const drawerNoteSaving = ref(false)
const drawerNoteError = ref<string | null>(null)
const drawerNoteHasChanges = ref(false)
const drawerNoteLoadedEntity = ref<string | null>(null)

// Context menu state
const showContextMenu = ref(false)
const contextMenuX = ref(0)
const contextMenuY = ref(0)
const contextMenuEntity = ref<string | null>(null)

// Task status state
const currentTaskFilter = ref<TaskFilter>('all')
const defaultColorByMode: GraphColorByMode = 'task'
const colorByMode = ref<GraphColorByMode>(defaultColorByMode)
const DEFAULT_NODE_LABEL_FONT_SIZE = 30
const MIN_NODE_LABEL_FONT_SIZE = 12
const MAX_NODE_LABEL_FONT_SIZE = 48
const NODE_LABEL_FONT_SIZE_STEP = 2
const nodeLabelFontSize = ref(DEFAULT_NODE_LABEL_FONT_SIZE)
const colorByOptions = [
  { title: 'Task Status', value: 'task' as const },
  { title: 'Entity Type', value: 'type' as const },
]
const colorByStorageKey = computed(() => `shapeshifter.graph.colorBy.${projectName.value || 'default'}`)
const nodeLabelFontSizeStorageKey = computed(
  () => `shapeshifter.graph.nodeLabelFontSize.${projectName.value || 'default'}`
)

function getSavedColorByMode(savedMode: string | null): GraphColorByMode {
  return savedMode === 'type' ? 'type' : defaultColorByMode
}

function clampNodeLabelFontSize(value: number): number {
  return Math.min(MAX_NODE_LABEL_FONT_SIZE, Math.max(MIN_NODE_LABEL_FONT_SIZE, value))
}

function getSavedNodeLabelFontSize(savedValue: string | null): number {
  const parsedValue = Number(savedValue)
  if (!Number.isFinite(parsedValue)) {
    return DEFAULT_NODE_LABEL_FONT_SIZE
  }

  return clampNodeLabelFontSize(Math.round(parsedValue))
}

const rawYamlContent = ref<string | null>(null)
const originalYamlContent = ref<string | null>(null)
const yamlLoading = ref(false)
const yamlSaving = ref(false)
const yamlError = ref<string | null>(null)
const yamlHasChanges = ref(false)

const targetModelYamlContent = ref<string | null>(null)
const originalTargetModelYamlContent = ref<string | null>(null)
const targetModelYamlLoading = ref(false)
const targetModelYamlSaving = ref(false)
const targetModelYamlError = ref<string | null>(null)
const targetModelYamlHasChanges = ref(false)
const targetModelDocsDownloading = ref(false)

function getTargetModelLocation(
  targetModel: string | Record<string, unknown> | null | undefined
): 'project' | 'shared' | null {
  if (typeof targetModel !== 'string' || !targetModel.trim()) {
    return null
  }

  let targetModelPath = targetModel.trim()
  for (const prefix of ['@load:', '@include:']) {
    if (targetModelPath.startsWith(prefix)) {
      targetModelPath = targetModelPath.slice(prefix.length).trim()
      break
    }
  }

  if (targetModelPath.startsWith('${GLOBAL_TARGET_MODEL_DIR}/')) {
    return 'shared'
  }

  return targetModelPath.includes('/') || targetModelPath.includes('\\') ? null : 'project'
}

const targetModelLocation = computed(() =>
  getTargetModelLocation(selectedProject.value?.metadata?.target_model ?? null)
)
const hasTargetModelYaml = computed(() => targetModelLocation.value !== null)
const isSharedTargetModel = computed(() => targetModelLocation.value === 'shared')

// Computed
const mergedValidationResult = computed(() =>
  mergeValidationResults(
    validationResult.value ?? null,
    dataValidationResult.value ?? null,
    conformanceValidationResult.value ?? null
  )
)

const validationChipColor = computed(() => {
  if (!mergedValidationResult.value) return 'default'
  if (hasErrors.value) return 'error'
  if (hasWarnings.value) return 'warning'
  return 'success'
})

const validationChipIcon = computed(() => {
  if (!validationResult.value) return 'mdi-help-circle'
  if (hasErrors.value) return 'mdi-alert-circle'
  if (hasWarnings.value) return 'mdi-alert'
  return 'mdi-check-circle'
})

const validationChipText = computed(() => {
  if (!validationResult.value) return 'Not validated'
  if (hasErrors.value) return `${errorCount.value} errors`
  if (hasWarnings.value) return `${warningCount.value} warnings`
  return 'Valid'
})

const loadWarnings = computed(() => selectedProject.value?.load_warnings ?? [])
const loadErrors = computed(() => selectedProject.value?.load_errors ?? [])

const isDark = computed(() => theme.global.current.value.dark)

const isSelectedNodeDataSource = computed(() => {
  if (!selectedNode.value || !dependencyGraph.value) return false
  const sourceNodes = dependencyGraph.value.source_nodes || []
  return sourceNodes.some((sn: any) => sn.name === selectedNode.value)
})

const activeDrawerLoading = computed(() =>
  detailsDrawerTab.value === 'note' ? drawerNoteLoading.value : drawerYamlLoading.value
)
const activeDrawerError = computed(() =>
  detailsDrawerTab.value === 'note' ? drawerNoteError.value : drawerYamlError.value
)

// Cytoscape integration
const entityStore = useEntityStore()
const taskStatusStore = useTaskStatusStore()
const taskStatusError = computed(() => taskStatusStore.error)

const normalizedCreateTodoName = computed(() => createTodoEntityName.value.trim())

const overlayEntity = computed(() => {
  if (!entityStore.overlayEntityName) {
    return null
  }

  return entityStore.entities.find((entity) => entity.name === entityStore.overlayEntityName) || null
})

const createTodoNameError = computed(() => {
  const entityName = normalizedCreateTodoName.value

  if (!entityName) return 'Entity name is required'
  if (!/^[a-z][a-z0-9_]*$/.test(entityName)) {
    return 'Entity name must be snake_case and start with a lowercase letter'
  }
  if (entityNames.value.includes(entityName)) {
    return 'An entity with this name already exists in the project'
  }
  if (taskStatusStore.getEntityStatus(entityName)) {
    return 'This entity name is already present in the task list'
  }

  return null
})

const isCreateTodoNameValid = computed(() => createTodoNameError.value === null)
const canSubmitCreateTodo = computed(() => !createTodoSaving.value && isCreateTodoNameValid.value)

// Task completion stats
const taskStats = computed(() => {
  if (!taskStatusStore.taskStatus) {
    return {
      total: 0,
      done: 0,
      ignored: 0,
      todo: 0,
      required_total: 0,
      required_done: 0,
      required_todo: 0,
      completion_percentage: 0,
    }
  }
  return taskStatusStore.taskStatus.completion_stats
})

const completionColor = computed(() => {
  const percentage = taskStats.value.completion_percentage
  if (percentage === 100) return 'success'
  if (percentage >= 75) return 'info'
  if (percentage >= 50) return 'warning'
  return 'error'
})

const completionIcon = computed(() => {
  const percentage = taskStats.value.completion_percentage
  if (percentage === 100) return 'mdi-check-circle'
  if (percentage >= 75) return 'mdi-progress-check'
  if (percentage >= 25) return 'mdi-progress-clock'
  return 'mdi-clock-outline'
})

const {
  cy,
  fit,
  zoomIn,
  zoomOut,
  reset,
  render: renderGraph,
  exportPNG,
  getCurrentPositions,
} = useCytoscape({
  container: graphContainer,
  graphData: dependencyGraph,
  layoutType,
  customPositions: customLayout,
  showNodeLabels: computed(() => displayOptions.value.nodeLabels),
  showEdgeLabels: computed(() => displayOptions.value.edgeLabels),
  nodeLabelFontSize,
  showForeignKeyEdges: computed(() => displayOptions.value.showForeignKeyEdges),
  showProvidesEdges: computed(() => displayOptions.value.showProvidesEdges),
  highlightCycles,
  showSources: computed(() => displayOptions.value.showSources),
  showSourceEntities: computed(() => displayOptions.value.showSourceEntities),
  cycles,
  isDark,
  onNodeClick: async (nodeId: string) => {
    selectedNode.value = nodeId
    detailsDrawerTab.value = 'note'
    await loadDrawerNote(nodeId)
    showDetailsDrawer.value = true
  },
  onNodeDoubleClick: (nodeId: string, isCtrlKey: boolean) => {
    // Open entity editor overlay on double-click
    // Ctrl/Cmd+double-click opens YAML tab directly (power user shortcut)
    const initialTab = isCtrlKey ? 'yaml' : 'form'
    console.debug('[ProjectDetailView] Opening overlay for entity:', nodeId, { initialTab })
    entityStore.openEditorOverlay(nodeId, initialTab)
  },
  onNodeRightClick: (nodeId: string, x: number, y: number) => {
    // Open context menu on right-click
    console.debug('[ProjectDetailView] Context menu for entity:', nodeId, 'at', x, y)
    console.debug('[ProjectDetailView] Setting context menu state...')
    contextMenuEntity.value = nodeId
    contextMenuX.value = x
    contextMenuY.value = y
    showContextMenu.value = true
    console.debug('[ProjectDetailView] Context menu state:', {
      entity: contextMenuEntity.value,
      x: contextMenuX.value,
      y: contextMenuY.value,
      show: showContextMenu.value,
    })
  },
  onBackgroundClick: () => {
    selectedNode.value = null
    showDetailsDrawer.value = false
  },
})

// Load custom layout when project loads
watch(
  () => projectName.value,
  async (name) => {
    if (!name) return

    try {
      const { layout, has_custom_layout } = await api.projects.getLayout(name)
      customLayout.value = layout
      hasCustomLayout.value = has_custom_layout

      // Auto-switch to custom layout if it exists and has positions
      if (has_custom_layout && Object.keys(layout).length > 0) {
        layoutType.value = 'custom'
      }
    } catch (error) {
      console.warn('Failed to load custom layout:', error)
      // Not a critical error, just continue without custom layout
    }
  },
  { immediate: true }
)

// Save current layout as custom
// Graph display options handlers
function updateDisplayOptions(options: GraphDisplayOptions) {
  displayOptions.value = options
}

async function handleSaveCustomLayout() {
  if (!projectName.value || !getCurrentPositions) return

  savingLayout.value = true
  try {
    const positions = getCurrentPositions()
    await api.projects.saveLayout(projectName.value, positions)
    customLayout.value = positions
    hasCustomLayout.value = true
    layoutType.value = 'custom'

    successMessage.value = `Custom layout saved with ${Object.keys(positions).length} entity positions`
    showSuccessSnackbar.value = true
  } catch (error) {
    console.error('Failed to save custom layout:', error)
  } finally {
    savingLayout.value = false
  }
}

// Clear custom layout
async function handleClearCustomLayout() {
  if (!projectName.value) return

  try {
    await api.projects.clearLayout(projectName.value)
    customLayout.value = null
    hasCustomLayout.value = false

    // Switch back to default layout
    if (layoutType.value === 'custom') {
      layoutType.value = 'force'
    }

    successMessage.value = 'Custom layout cleared'
    showSuccessSnackbar.value = true
  } catch (error) {
    console.error('Failed to clear custom layout:', error)
  }
}

// Methods
function showValidationOutcome(result: ValidationResult, successText: string): void {
  if (!result.is_valid) {
    const firstError = result.errors[0]
    errorMessage.value = firstError
      ? `${firstError.message}${firstError.suggestion ? ` — ${firstError.suggestion}` : ''}`
      : result.status_reason || 'Validation did not complete successfully.'
    showErrorSnackbar.value = true
    return
  }

  successMessage.value =
    result.warning_count > 0 ? `${successText} with ${result.warning_count} warning(s)` : successText
  showSuccessSnackbar.value = true
}

async function handleValidate() {
  try {
    const result = await validate(projectName.value)
    // Refresh task status after validation since status depends on validation results
    await taskStatusStore.refresh()
    showValidationOutcome(result, 'Project validation passed')
  } catch (err) {
    console.error('Validation failed:', err)
    errorMessage.value = getErrorMessage(err)
    showErrorSnackbar.value = true
  }
}

async function handleDataValidate(config?: any) {
  try {
    const entityNames = config?.entities
    const validationMode = config?.validationMode || 'complete'
    const validators = Array.isArray(config?.validators) ? config.validators : undefined
    const result = await validateData(projectName.value, entityNames, validationMode, validators, config?.sampleSize)
    // Refresh task status after validation
    await taskStatusStore.refresh()
    showValidationOutcome(result, 'Data validation passed')
  } catch (err) {
    console.error('Data validation failed:', err)
    errorMessage.value = getErrorMessage(err)
    showErrorSnackbar.value = true
  }
}

async function handleConformanceValidate() {
  try {
    const result = await validateConformance(projectName.value)
    await taskStatusStore.refresh()
    showValidationOutcome(result, 'Conformance check passed')
  } catch (err) {
    console.error('Conformance validation failed:', err)
    errorMessage.value = getErrorMessage(err)
    showErrorSnackbar.value = true
  }
}

async function handleApplyFix(issue: any) {
  // Single fix - show preview modal
  await handlePreviewFixes([issue])
}

async function handleApplyAllFixes() {
  // All auto-fixable issues - show preview modal
  const issues = autoFixableIssues.value
  if (issues.length === 0) {
    successMessage.value = 'No auto-fixable issues found'
    showSuccessSnackbar.value = true
    return
  }
  await handlePreviewFixes(issues)
}

async function handlePreviewFixes(issues: any[]) {
  try {
    fixPreviewLoading.value = true
    fixPreviewError.value = null
    showPreviewModal.value = true

    const preview = await previewFixes(projectName.value, issues)
    fixPreview.value = preview
  } catch (err) {
    fixPreviewError.value = err instanceof Error ? err.message : 'Failed to preview fixes'
    console.error('Preview fixes error:', err)
  } finally {
    fixPreviewLoading.value = false
  }
}

async function handleApplyFixesConfirmed() {
  try {
    const issues = autoFixableIssues.value
    const result = await applyFixes(projectName.value, issues)

    showPreviewModal.value = false
    successMessage.value = `Successfully applied ${result.fixes_applied} fixes. Backup: ${result.backup_path}`
    showSuccessSnackbar.value = true

    // Reload project and re-validate
    await handleRefresh()
    await handleValidate()
  } catch (err) {
    fixPreviewError.value = err instanceof Error ? err.message : 'Failed to apply fixes'
    console.error('Apply fixes error:', err)
  }
}

function handleCancelPreview() {
  showPreviewModal.value = false
  fixPreview.value = null
  fixPreviewError.value = null
}

function handleExecuted(result: any) {
  successMessage.value = `Workflow executed successfully: ${result.message}`
  showSuccessSnackbar.value = true
}

async function handleSave() {
  if (!selectedProject.value) return

  try {
    // Start session if not already active
    if (!hasActiveSession.value) {
      await startSession(projectName.value)
    }

    // Save with version check
    const saved = await saveWithVersionCheck()

    if (saved) {
      successMessage.value = 'Project saved successfully'
      showSuccessSnackbar.value = true
    } else {
      // Version conflict - show error
      successMessage.value = 'Save failed: Version conflict detected. Another user modified this project.'
      showSuccessSnackbar.value = true
    }
  } catch (err) {
    console.error('Failed to save project:', err)
    successMessage.value = err instanceof Error ? err.message : 'Failed to save project'
    showSuccessSnackbar.value = true
  }
}

async function handleRefresh() {
  clearError()
  if (projectName.value) {
    try {
      await refresh(projectName.value)
      // Also refresh entity list to sync with updated project
      await fetchEntities()

      // Keep dependency graph in sync with refreshed project.
      // If the graph tab is visible, re-render after data refresh.
      try {
        await fetchDependencies(projectName.value)
        if (activeTab.value === 'dependencies') {
          await nextTick()
          renderGraph()
        }
      } catch (depErr) {
        console.warn('Project refreshed but failed to refresh dependencies:', depErr)
      }

      successMessage.value = 'Project refreshed from disk'
      showSuccessSnackbar.value = true
    } catch (err: any) {
      // Error will be shown from projectStore.error
      console.error('Failed to refresh project:', err)
    }
  }
}

async function handleEntityUpdated() {
  await fetchEntities()

  if (projectName.value) {
    await fetchDependencies(projectName.value)

    if (activeTab.value === 'dependencies') {
      await nextTick()
      renderGraph()
    }
  }
}

function handleEditEntity(entityName: string) {
  // Switch to entities tab and trigger entity editor
  activeTab.value = 'entities'
  showDetailsDrawer.value = false
  entityEditFocus.value = null
  entityToEdit.value = entityName
}

function handleOpenValidationEntity(entityName: string, focus?: ValidationEntityFocus) {
  // Start from the plain entity edit request, then add the focus so a manual
  // edit still opens without guidance.
  handleEditEntity(entityName)
  entityEditFocus.value = focus ?? null
}

function handleTroubleshoot(message: ValidationError) {
  troubleshootMessage.value = message
  showLinkTroubleshooter.value = true
}

function handleEntityEditRequestConsumed(entityName: string) {
  if (entityToEdit.value === entityName) {
    entityToEdit.value = null
  }
  entityEditFocus.value = null
}

async function handleOverlayEntitySaved(_entityName: string, mappingPending = false) {
  // Refresh entity-backed state after saving from overlay without remounting the page.
  await fetchEntities()

  if (!mappingPending) {
    successMessage.value = 'Entity saved successfully'
    showSuccessSnackbar.value = true
  }

  // Refresh the dependency graph if we're on the dependencies tab
  if (activeTab.value === 'dependencies' && projectName.value) {
    await fetchDependencies(projectName.value)
  }
}

function handleOverlayClose(isOpen: boolean) {
  if (!isOpen) {
    entityStore.closeEditorOverlay()
  }
}

// Context menu handlers
function handleContextMenuEdit(entityName: string) {
  console.debug('[ProjectDetailView] Context menu edit for entity:', entityName)
  entityStore.openEditorOverlay(entityName, 'form')
}

async function handleContextMenuPreview(entityName: string) {
  console.debug('[ProjectDetailView] Preview entity:', entityName)
  // Open entity editor to preview data
  entityStore.openEditorOverlay(entityName, 'form')
}

async function handleEditNote(entityName: string) {
  selectedNode.value = entityName
  detailsDrawerTab.value = 'note'
  await loadDrawerNote(entityName)
  showDetailsDrawer.value = true
}

async function handleRemoveNote(entityName: string) {
  try {
    const response = await api.tasks.removeNote(projectName.value, entityName)
    taskStatusStore.setEntityHasNote(entityName, false)
    applyTaskStatusToNodes()

    if (selectedNode.value === entityName) {
      drawerOriginalNoteContent.value = ''
      drawerNoteContent.value = ''
      drawerNoteHasChanges.value = false
      drawerNoteError.value = null
    }

    successMessage.value = response.message || `Note removed for "${entityName}"`
    showSuccessSnackbar.value = true
  } catch (err) {
    console.error('Failed to remove note:', err)
    successMessage.value = err instanceof Error ? err.message : 'Failed to remove note'
    showSuccessSnackbar.value = true
  }
}

async function handleContextMenuDuplicate(entityName: string) {
  console.log('=========================================')
  console.log('[ProjectDetailView] handleContextMenuDuplicate CALLED')
  console.log('Entity name:', entityName)
  console.log('=========================================')
  console.log('[1] Starting duplicate process')

  console.log('[2] Looking for source entity:', entityName)
  const sourceEntity = entityStore.entities.find((e) => e.name === entityName)
  console.log('[3] Source entity found:', sourceEntity ? 'YES' : 'NO')
  if (!sourceEntity) {
    console.error('Source entity not found:', entityName)
    return
  }

  console.log('[4] Generating new entity name')
  // Create a new entity name
  let newName = `${entityName}_copy`
  let counter = 1
  while (entityStore.entities.find((e) => e.name === newName)) {
    newName = `${entityName}_copy${counter++}`
  }
  console.log('[5] New entity name:', newName)

  try {
    console.log('[6] About to create entity...')
    // Create duplicate entity with copied data
    await entityStore.createEntity(projectName.value, {
      name: newName,
      entity_data: {
        ...sourceEntity.entity_data,
        // Clear any reconciliation specs that might reference the old name
        reconciliation: undefined,
      },
    })
    console.log('[7] Entity created successfully')

    console.log('[8] About to fetch dependencies...')
    // Refresh dependencies to update the graph (silently, without showing loading state)
    await fetchDependencies(projectName.value)
    console.log('[9] Dependencies fetched, graph data:', dependencyGraph.value)

    console.log('[10] Setting success message first...')
    successMessage.value = `Entity "${newName}" created from "${entityName}"`
    showSuccessSnackbar.value = true
    markAsChanged()

    console.log('[11] Waiting for Vue updates to settle...')
    await nextTick()

    console.log('[12] About to render graph...')
    renderGraph()
    console.log('[13] Graph rendered')
    console.log('[14] Duplicate complete!')

    // Diagnostic: Check if container/graph still exists after a short delay
    setTimeout(() => {
      console.log('[DIAGNOSTIC] Post-duplicate state:', {
        hasContainer: !!graphContainer.value,
        containerInDOM: graphContainer.value ? document.contains(graphContainer.value) : false,
        dependencyGraphExists: !!dependencyGraph.value,
        nodesCount: dependencyGraph.value?.nodes?.length ?? 0,
      })

      // Additional Cytoscape diagnostics
      if (graphContainer.value) {
        const rect = graphContainer.value.getBoundingClientRect()
        console.log('[DIAGNOSTIC] Container dimensions:', {
          width: rect.width,
          height: rect.height,
          visible: rect.width > 0 && rect.height > 0,
        })

        // Check for canvas element
        const canvas = graphContainer.value.querySelector('canvas')
        if (canvas) {
          const canvasRect = canvas.getBoundingClientRect()
          console.log('[DIAGNOSTIC] Canvas found:', {
            width: canvasRect.width,
            height: canvasRect.height,
            visible: canvasRect.width > 0 && canvasRect.height > 0,
          })
        } else {
          console.warn('[DIAGNOSTIC] No canvas element found in container!')
        }
      }
    }, 500)
  } catch (err) {
    console.error('[ERROR] Failed to duplicate entity:', err)
    successMessage.value = err instanceof Error ? err.message : 'Failed to duplicate entity'
    showSuccessSnackbar.value = true
  }
}

async function handleContextMenuDelete(entityName: string) {
  console.log('=========================================')
  console.log('[ProjectDetailView] handleContextMenuDelete CALLED')
  console.log('Entity name:', entityName)
  console.log('=========================================')
  const confirmed = confirm(`Are you sure you want to delete entity "${entityName}"?`)
  if (!confirmed) return

  try {
    console.debug('[ProjectDetailView] Deleting entity:', entityName)
    await entityStore.deleteEntity(projectName.value, entityName)

    console.log('[ProjectDetailView] Entity deleted, syncing project state...')
    await handleEntityUpdated()
    console.log('[ProjectDetailView] Project state synced, graph data:', dependencyGraph.value)

    console.log('[ProjectDetailView] Setting success message first...')
    successMessage.value = `Entity "${entityName}" deleted`
    showSuccessSnackbar.value = true

    console.log('[ProjectDetailView] Waiting for Vue updates to settle...')
    await nextTick()

    // Force graph re-render after Vue's DOM updates settle
    console.log('[ProjectDetailView] Forcing graph re-render...')
    renderGraph()
    console.log('[ProjectDetailView] Graph rendered')
    console.log('[ProjectDetailView] Delete complete!')

    // Diagnostic: Check if container/graph still exists after a short delay
    setTimeout(() => {
      console.log('[DIAGNOSTIC] Post-delete state:', {
        hasContainer: !!graphContainer.value,
        containerInDOM: graphContainer.value ? document.contains(graphContainer.value) : false,
        dependencyGraphExists: !!dependencyGraph.value,
        nodesCount: dependencyGraph.value?.nodes?.length ?? 0,
      })

      // Additional Cytoscape diagnostics
      if (graphContainer.value) {
        const rect = graphContainer.value.getBoundingClientRect()
        console.log('[DIAGNOSTIC] Container dimensions:', {
          width: rect.width,
          height: rect.height,
          visible: rect.width > 0 && rect.height > 0,
        })

        // Check for canvas element
        const canvas = graphContainer.value.querySelector('canvas')
        if (canvas) {
          const canvasRect = canvas.getBoundingClientRect()
          console.log('[DIAGNOSTIC] Canvas found:', {
            width: canvasRect.width,
            height: canvasRect.height,
            visible: canvasRect.width > 0 && canvasRect.height > 0,
          })
        } else {
          console.warn('[DIAGNOSTIC] No canvas element found in container!')
        }
      }
    }, 500)
  } catch (err) {
    console.error('Failed to delete entity:', err)
    successMessage.value = err instanceof Error ? err.message : 'Failed to delete entity'
    showSuccessSnackbar.value = true
  }
}

// Task status handlers
async function handleVerifyEntity(entityName: string) {
  const verifyingMessage = `Verifying entity "${entityName}"...`
  successMessage.value = verifyingMessage
  showSuccessSnackbar.value = true

  try {
    // Step 1: Validate the entity
    console.log(`Validating entity "${entityName}"...`)
    const validationResult = await validateEntity(projectName.value, entityName)

    if (!validationResult.is_valid) {
      const errorCount = validationResult.errors.length
      const errorMessages = validationResult.errors
        .slice(0, 3)
        .map((e) => e.message)
        .join('; ')
      throw new Error(`Validation failed with ${errorCount} error(s): ${errorMessages}`)
    }

    // Step 2: Generate preview (which caches it)
    console.log(`Generating preview for entity "${entityName}"...`)
    const previewResult = await previewEntity(projectName.value, entityName, 1)

    if (!previewResult) {
      throw new Error('Preview generation failed')
    }

    // Step 3: Refresh task status to update preview_available flag
    console.log(`Refreshing task status for "${projectName.value}"...`)
    await taskStatusStore.refresh()

    // Step 4: Check if entity can now be marked as done
    const entityStatus = taskStatusStore.getEntityStatus(entityName)

    // Debug logging
    console.log(`Entity status for "${entityName}":`, {
      exists: entityStatus?.exists,
      validation_passed: entityStatus?.validation_passed,
      preview_available: entityStatus?.preview_available,
      status: entityStatus?.status,
    })

    const canMarkDone = entityStatus?.exists && entityStatus?.validation_passed && entityStatus?.preview_available

    // Success message with details
    if (canMarkDone) {
      successMessage.value = `✓ Entity "${entityName}" verified successfully. You can now mark it as done!`
    } else {
      // Build detailed message about what's missing
      const missing: string[] = []
      if (!entityStatus?.exists) missing.push('entity does not exist')
      if (!entityStatus?.validation_passed) missing.push('validation failed')
      if (!entityStatus?.preview_available) missing.push('preview not available')

      if (missing.length > 0) {
        successMessage.value = `Entity "${entityName}" verified, but: ${missing.join(', ')}`
      } else {
        successMessage.value = `Entity "${entityName}" verified, but some requirements are not met yet.`
      }
    }
    showSuccessSnackbar.value = true

    // Refresh graph to show updated badges
    applyTaskStatusToNodes()
  } catch (err) {
    console.error('Failed to verify entity:', err)
    successMessage.value = err instanceof Error ? err.message : `Failed to verify entity "${entityName}"`
    showSuccessSnackbar.value = true
  }
}

async function handleMarkComplete(entityName: string) {
  try {
    const success = await taskStatusStore.markComplete(entityName)
    if (success) {
      successMessage.value = `Entity "${entityName}" marked as complete`
      showSuccessSnackbar.value = true
      // Refresh graph to show updated badges
      applyTaskStatusToNodes()
    }
  } catch (err) {
    console.error('Failed to mark entity as complete:', err)
    successMessage.value = err instanceof Error ? err.message : 'Failed to mark entity as complete'
    showSuccessSnackbar.value = true
  }
}

async function handleMarkIgnored(entityName: string) {
  try {
    const success = await taskStatusStore.markIgnored(entityName)
    if (success) {
      successMessage.value = `Entity "${entityName}" marked as ignored`
      showSuccessSnackbar.value = true
      // Refresh graph to show updated badges
      applyTaskStatusToNodes()
    }
  } catch (err) {
    console.error('Failed to mark entity as ignored:', err)
    successMessage.value = err instanceof Error ? err.message : 'Failed to mark entity as ignored'
    showSuccessSnackbar.value = true
  }
}

async function handleMarkOngoing(entityName: string) {
  try {
    const success = await taskStatusStore.markOngoing(entityName)
    if (success) {
      successMessage.value = `Entity "${entityName}" marked as ongoing`
      showSuccessSnackbar.value = true
      // Refresh graph to show updated badges
      applyTaskStatusToNodes()
    }
  } catch (err) {
    console.error('Failed to mark entity as ongoing:', err)
    successMessage.value = err instanceof Error ? err.message : 'Failed to mark entity as ongoing'
    showSuccessSnackbar.value = true
  }
}

async function handleResetStatus(entityName: string) {
  try {
    const success = await taskStatusStore.resetStatus(entityName)
    if (success) {
      successMessage.value = `Status reset for entity "${entityName}"`
      showSuccessSnackbar.value = true
      // Refresh graph to show updated badges
      applyTaskStatusToNodes()
    }
  } catch (err) {
    console.error('Failed to reset entity status:', err)
    successMessage.value = err instanceof Error ? err.message : 'Failed to reset entity status'
    showSuccessSnackbar.value = true
  }
}

async function handleInitializeTaskList() {
  try {
    const result = await api.tasks.initialize(projectName.value, 'dependency-order')

    if (result.success) {
      successMessage.value = result.message || 'Task list initialized successfully'
      showSuccessSnackbar.value = true

      // Refresh task status to show updated task list
      await taskStatusStore.refresh()

      // Refresh graph to show updated badges
      applyTaskStatusToNodes()
    }
  } catch (err) {
    console.error('Failed to initialize task list:', err)
    successMessage.value = err instanceof Error ? err.message : 'Failed to initialize task list'
    showSuccessSnackbar.value = true
  }
}

function closeCreateTodoDialog() {
  showCreateTodoDialog.value = false
  createTodoEntityName.value = ''
  createTodoNote.value = ''
  createTodoError.value = null
}

function handleCreateTodoEntity() {
  createTodoError.value = null
  showCreateTodoDialog.value = true
}

async function handleSubmitCreateTodo() {
  const entityName = normalizedCreateTodoName.value

  if (!canSubmitCreateTodo.value || !entityName) {
    createTodoError.value = createTodoNameError.value
    return
  }

  createTodoSaving.value = true
  createTodoError.value = null

  try {
    const success = await taskStatusStore.markTodo(entityName)
    if (!success) {
      throw new Error(taskStatusStore.error || `Failed to add todo entity "${entityName}"`)
    }

    const noteText = createTodoNote.value.trim()
    if (noteText) {
      await api.tasks.setNote(projectName.value, entityName, noteText)
    }

    await taskStatusStore.refresh()
    await fetchDependencies(projectName.value)
    await nextTick()
    applyTaskStatusToNodes()

    successMessage.value = noteText
      ? `Todo entity "${entityName}" added with note`
      : `Todo entity "${entityName}" added`
    showSuccessSnackbar.value = true
    closeCreateTodoDialog()
  } catch (err) {
    console.error('Failed to create todo entity:', err)
    createTodoError.value = err instanceof Error ? err.message : 'Failed to create todo entity'
  } finally {
    createTodoSaving.value = false
  }
}

function clearActiveDrawerError() {
  if (detailsDrawerTab.value === 'note') {
    drawerNoteError.value = null
    return
  }

  drawerYamlError.value = null
}

async function loadDrawerNote(entityName: string) {
  if (isSelectedNodeDataSource.value) {
    drawerNoteContent.value = ''
    drawerOriginalNoteContent.value = ''
    drawerNoteHasChanges.value = false
    drawerNoteLoadedEntity.value = entityName
    return
  }

  if (drawerNoteLoadedEntity.value === entityName && drawerNoteContent.value !== '' && !drawerNoteLoading.value) {
    return
  }

  drawerNoteLoading.value = true
  drawerNoteError.value = null

  try {
    const response = await api.tasks.getNote(projectName.value, entityName)
    drawerNoteContent.value = response.note || ''
    drawerOriginalNoteContent.value = response.note || ''
    drawerNoteHasChanges.value = false
    drawerNoteLoadedEntity.value = entityName
  } catch (err) {
    console.error('Failed to load note:', err)
    drawerNoteError.value = err instanceof Error ? err.message : 'Failed to load note'
  } finally {
    drawerNoteLoading.value = false
  }
}

function handleDrawerNoteChange() {
  drawerNoteHasChanges.value = drawerNoteContent.value !== drawerOriginalNoteContent.value
}

async function handleSaveDrawerNote() {
  if (!selectedNode.value) return

  drawerNoteSaving.value = true
  drawerNoteError.value = null

  try {
    const response = drawerNoteContent.value.trim()
      ? await api.tasks.setNote(projectName.value, selectedNode.value, drawerNoteContent.value)
      : await api.tasks.removeNote(projectName.value, selectedNode.value)
    taskStatusStore.setEntityHasNote(selectedNode.value, response.has_note)
    applyTaskStatusToNodes()

    const savedNote = response.note || ''
    drawerNoteContent.value = savedNote
    drawerOriginalNoteContent.value = savedNote
    drawerNoteHasChanges.value = false

    successMessage.value = response.message || 'Note saved'
    showSuccessSnackbar.value = true
  } catch (err) {
    console.error('Failed to save note:', err)
    drawerNoteError.value = err instanceof Error ? err.message : 'Failed to save note'
  } finally {
    drawerNoteSaving.value = false
  }
}

async function handleRemoveDrawerNote() {
  if (!selectedNode.value) return
  await handleRemoveNote(selectedNode.value)
}

// Apply task status styling to graph nodes
function applyTaskStatusToNodes() {
  if (!cy.value || !taskStatusStore.taskStatus) return

  cy.value.nodes().forEach((node) => {
    const entityName = node.id()
    const status = taskStatusStore.getEntityStatus(entityName)

    // Remove existing task classes
    node.removeClass(
      'task-todo task-done task-ignored task-ongoing task-blocked task-critical task-ready task-flagged task-has-note'
    )

    // In type mode, keep default entity/source type color classes only.
    if (colorByMode.value !== 'task' || !status) {
      return
    }

    const taskClasses = getTaskStatusNodeClasses(status)
    if (taskClasses.length > 0) {
      node.addClass(taskClasses.join(' '))
    }
  })
}

async function handleRefreshDependencies() {
  clearDependenciesError()
  if (projectName.value) {
    await fetchDependencies(projectName.value)
  }
}

function handleFit() {
  fit()
}

function handleZoomIn() {
  zoomIn()
}

function handleZoomOut() {
  zoomOut()
}

function handleResetView() {
  reset()
}

function handleIncreaseNodeLabelFontSize() {
  nodeLabelFontSize.value = clampNodeLabelFontSize(nodeLabelFontSize.value + NODE_LABEL_FONT_SIZE_STEP)
}

function handleDecreaseNodeLabelFontSize() {
  nodeLabelFontSize.value = clampNodeLabelFontSize(nodeLabelFontSize.value - NODE_LABEL_FONT_SIZE_STEP)
}

async function syncGraphViewState() {
  if (activeTab.value !== 'dependencies') {
    return
  }

  await nextTick()
  renderGraph()
  await nextTick()
  applyTaskStatusToNodes()
  applyTaskFilter()
}

function handleExportPNG() {
  const png = exportPNG()
  if (png) {
    const link = document.createElement('a')
    link.download = `dependency-graph-${projectName.value}.png`
    link.href = png
    link.click()
  }
}

function handleCreateNewNode() {
  // Switch to entities tab to create a new entity
  activeTab.value = 'entities'
  // Note: The entity creation dialog will be triggered by the EntityListCard component
  // We could emit an event or use a shared state if we want to auto-open the dialog
}

// Quick YAML editor handlers
async function loadEntityYamlForDrawer(entityName: string) {
  // Check if this is a data source node
  if (dependencyGraph.value) {
    const sourceNodes = dependencyGraph.value.source_nodes || []
    const isDataSource = sourceNodes.some((sn: any) => sn.name === entityName)
    if (isDataSource) {
      // Don't load YAML for data sources
      drawerYamlContent.value = null
      drawerOriginalYamlContent.value = null
      drawerYamlHasChanges.value = false
      drawerYamlLoadedEntity.value = entityName
      return
    }
  }

  if (drawerYamlLoadedEntity.value === entityName && drawerYamlContent.value !== null && !drawerYamlLoading.value) {
    return
  }

  drawerYamlLoading.value = true
  drawerYamlError.value = null
  try {
    const entity = entityStore.entities.find((e) => e.name === entityName)
    if (!entity) {
      throw new Error(`Entity '${entityName}' not found`)
    }

    // Convert entity data to YAML
    const yaml = await import('js-yaml')
    const yamlContent = yaml.dump(entity.entity_data, { indent: 2, lineWidth: -1 })
    drawerYamlContent.value = yamlContent
    drawerOriginalYamlContent.value = yamlContent
    drawerYamlHasChanges.value = false
    drawerYamlLoadedEntity.value = entityName
  } catch (err) {
    drawerYamlError.value = err instanceof Error ? err.message : 'Failed to load entity YAML'
    console.error('Failed to load entity YAML:', err)
  } finally {
    drawerYamlLoading.value = false
  }
}

function handleDrawerYamlChange() {
  drawerYamlHasChanges.value = drawerYamlContent.value !== drawerOriginalYamlContent.value
}

async function handleSaveQuickEdit() {
  if (!selectedNode.value || !drawerYamlContent.value) return

  drawerYamlSaving.value = true
  drawerYamlError.value = null

  try {
    // Parse YAML to validate
    const yaml = await import('js-yaml')
    const entityData = yaml.load(drawerYamlContent.value)

    if (typeof entityData !== 'object' || entityData === null) {
      throw new Error('Invalid YAML: must be an object')
    }

    // Update entity
    await entityStore.updateEntity(projectName.value, selectedNode.value, {
      entity_data: entityData as any,
    })

    // Update original content to match saved content
    drawerOriginalYamlContent.value = drawerYamlContent.value
    drawerYamlHasChanges.value = false

    // Mark project as changed
    markAsChanged()

    // Refresh dependencies and graph
    await fetchDependencies(projectName.value)
    await nextTick()
    renderGraph()

    successMessage.value = `Entity '${selectedNode.value}' saved successfully`
    showSuccessSnackbar.value = true
  } catch (err) {
    drawerYamlError.value = err instanceof Error ? err.message : 'Failed to save entity'
    console.error('Failed to save quick edit:', err)
  } finally {
    drawerYamlSaving.value = false
  }
}

function handleCloseQuickEdit() {
  if (drawerYamlHasChanges.value || drawerNoteHasChanges.value) {
    if (!confirm('You have unsaved changes. Are you sure you want to close?')) {
      return
    }
  }

  showDetailsDrawer.value = false
  selectedNode.value = null
  detailsDrawerTab.value = 'note'
  drawerYamlContent.value = null
  drawerOriginalYamlContent.value = null
  drawerYamlHasChanges.value = false
  drawerYamlError.value = null
  drawerYamlLoadedEntity.value = null
  drawerNoteContent.value = ''
  drawerOriginalNoteContent.value = ''
  drawerNoteHasChanges.value = false
  drawerNoteError.value = null
  drawerNoteLoadedEntity.value = null
}

async function handleLoadYaml() {
  if (!projectName.value) return

  yamlLoading.value = true
  yamlError.value = null
  try {
    const response = await api.projects.getRawYaml(projectName.value)
    rawYamlContent.value = response.yaml_content
    originalYamlContent.value = response.yaml_content
    yamlHasChanges.value = false
  } catch (err) {
    yamlError.value = err instanceof Error ? err.message : 'Failed to load YAML content'
    console.error('Failed to load raw YAML:', err)
  } finally {
    yamlLoading.value = false
  }
}

function handleYamlChange(content: string) {
  yamlHasChanges.value = content !== originalYamlContent.value
}

async function handleSaveYaml() {
  if (!projectName.value || !rawYamlContent.value) return

  yamlSaving.value = true
  yamlError.value = null
  try {
    await api.projects.updateRawYaml(projectName.value, rawYamlContent.value)
    originalYamlContent.value = rawYamlContent.value
    yamlHasChanges.value = false

    // Refresh project to update selected project
    await handleRefresh()

    successMessage.value = 'YAML saved successfully'
    showSuccessSnackbar.value = true

    // Optionally re-validate
    await handleValidate()
  } catch (err) {
    yamlError.value = err instanceof Error ? err.message : 'Failed to save YAML'
    console.error('Failed to save raw YAML:', err)
  } finally {
    yamlSaving.value = false
  }
}

async function handleLoadTargetModelYaml() {
  if (!projectName.value) return

  targetModelYamlLoading.value = true
  targetModelYamlError.value = null
  try {
    const response = await api.projects.getTargetModelYaml(projectName.value)
    targetModelYamlContent.value = response.yaml_content
    originalTargetModelYamlContent.value = response.yaml_content
    targetModelYamlHasChanges.value = false
  } catch (err) {
    targetModelYamlError.value = err instanceof Error ? err.message : 'Failed to load target model YAML'
    console.error('Failed to load target model YAML:', err)
  } finally {
    targetModelYamlLoading.value = false
  }
}

function handleTargetModelYamlChange(content: string) {
  if (isSharedTargetModel.value) return
  targetModelYamlHasChanges.value = content !== originalTargetModelYamlContent.value
}

async function handleSaveTargetModelYaml() {
  if (!projectName.value || !targetModelYamlContent.value || isSharedTargetModel.value) return

  targetModelYamlSaving.value = true
  targetModelYamlError.value = null
  try {
    await api.projects.updateTargetModelYaml(projectName.value, targetModelYamlContent.value)
    originalTargetModelYamlContent.value = targetModelYamlContent.value
    targetModelYamlHasChanges.value = false

    successMessage.value = 'Target model YAML saved successfully'
    showSuccessSnackbar.value = true

    await handleValidate()
  } catch (err) {
    targetModelYamlError.value = err instanceof Error ? err.message : 'Failed to save target model YAML'
    console.error('Failed to save target model YAML:', err)
  } finally {
    targetModelYamlSaving.value = false
  }
}

async function handleDownloadTargetModelDocs(format: 'html' | 'markdown' | 'excel' | 'schema-reference') {
  if (!projectName.value) return

  targetModelDocsDownloading.value = true
  try {
    const blob = await api.projects.downloadTargetModelDocs(projectName.value, format)

    // Create download link
    const url = window.URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url

    const filenames = {
      html: `${projectName.value}_target_model.html`,
      markdown: `${projectName.value}_target_model.md`,
      excel: `${projectName.value}_target_model.xlsx`,
      'schema-reference': `${projectName.value}_target_model_schema_reference.md`,
    }
    link.download = filenames[format]

    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
    window.URL.revokeObjectURL(url)

    successMessage.value = `Target model documentation downloaded (${format})`
    showSuccessSnackbar.value = true
  } catch (err) {
    targetModelYamlError.value = err instanceof Error ? err.message : 'Failed to download documentation'
    console.error('Failed to download target model docs:', err)
  } finally {
    targetModelDocsDownloading.value = false
  }
}

async function handleDataSourcesUpdated() {
  // Reload project after data source changes
  await handleRefresh()
}

async function handleRestoreBackup(backupName: string) {
  try {
    await restore(projectName.value, backupName)
    successMessage.value = 'Backup restored successfully'
    showSuccessSnackbar.value = true
    showBackupsDialog.value = false
  } catch (err) {
    console.error('Failed to restore backup:', err)
  }
}

function formatBackupDate(timestamp: number): string {
  return new Date(timestamp * 1000).toLocaleString()
}

async function openBackupsDialog() {
  showBackupsDialog.value = true

  if (!projectName.value) {
    return
  }

  try {
    await fetchBackups(projectName.value)
  } catch (err) {
    console.error('Failed to refresh backups:', err)
  }
}

/**
 * Starts an edit session, which needs edit access. Without it, the page stays open for reading.
 *
 * The backend answers 404 to a user who can only read the project. Call this after the project has been loaded, so that
 * 404 cannot mean that the project does not exist.
 */
async function startSessionIfAllowed(): Promise<void> {
  try {
    await startSession(projectName.value)
  } catch (err) {
    if (!isHttpError(err, 403) && !isHttpError(err, 404)) throw err
  }
}

// Lifecycle
onMounted(async () => {
  // Ensure we have a project name from route params
  if (!projectName.value) {
    console.warn('ProjectDetailView: No project name in route params')
    await router.push({ name: 'projects' })
    return
  }

  try {
    colorByMode.value = getSavedColorByMode(window.localStorage.getItem(colorByStorageKey.value))
    nodeLabelFontSize.value = getSavedNodeLabelFontSize(window.localStorage.getItem(nodeLabelFontSizeStorageKey.value))

    console.debug(`ProjectDetailView: Initializing for project "${projectName.value}"`)

    // Always load the project on mount to ensure fresh data
    console.debug(`ProjectDetailView: Loading project "${projectName.value}"`)
    await select(projectName.value)

    await fetchBackups(projectName.value)
    await startSessionIfAllowed()

    // Initialize task status
    await taskStatusStore.initialize(projectName.value)

    console.debug(`ProjectDetailView: Successfully initialized for project "${projectName.value}"`)
  } catch (err) {
    console.error('ProjectDetailView: Failed to initialize project view:', err)
    // Only navigate back if we're still on this route (avoid navigation loops)
    if (router.currentRoute.value.name === 'project-detail') {
      await router.push({ name: 'projects' })
    }
  }
})

// Watch for project name changes
watch(
  () => projectName.value,
  async (newName, oldName) => {
    if (!newName) return

    // Avoid re-loading on initial mount (onMounted handles that)
    if (!oldName) return

    colorByMode.value = getSavedColorByMode(window.localStorage.getItem(colorByStorageKey.value))
    nodeLabelFontSize.value = getSavedNodeLabelFontSize(window.localStorage.getItem(nodeLabelFontSizeStorageKey.value))

    console.debug(`ProjectDetailView: Project changed from "${oldName}" to "${newName}"`)

    try {
      // Always load the project to ensure fresh data
      console.debug(`ProjectDetailView: Loading new project "${newName}"`)
      await select(newName)
      await fetchBackups(newName)
      // Reinitialize task status for new project
      await taskStatusStore.initialize(newName)
    } catch (err) {
      console.error(`ProjectDetailView: Failed to load project "${newName}":`, err)
      // Only navigate back if we're still on this route
      if (router.currentRoute.value.name === 'project-detail') {
        await router.push({ name: 'projects' })
      }
    }
  }
)

// Watch for tab changes to load YAML when YAML tab is activated
watch(activeTab, async (newTab) => {
  visitedTabs.value[newTab] = true

  if (newTab === 'yaml' && rawYamlContent.value === null) {
    await handleLoadYaml()
  }

  if (newTab === 'dependencies') {
    await syncGraphViewState()
  }

  // Update route query to enable context-sensitive help
  const currentTab = route.query.tab
  if (currentTab !== newTab) {
    router.replace({ query: { ...route.query, tab: newTab } })
  }
})

watch(activeYamlSubTab, async (newSubTab) => {
  if (newSubTab === 'target-model-yaml' && hasTargetModelYaml.value && targetModelYamlContent.value === null) {
    await handleLoadTargetModelYaml()
  }
})

watch(hasTargetModelYaml, (hasTargetModel) => {
  if (!hasTargetModel && activeYamlSubTab.value === 'target-model-yaml') {
    activeYamlSubTab.value = 'project-yaml'
  }
})

// Watch for project changes to reload YAML when project is externally refreshed
// This keeps YAML in sync when entities are created/updated/deleted
watch(
  () => selectedProject.value,
  async (newProject, oldProject) => {
    const hasLocalYamlEdits = rawYamlContent.value !== originalYamlContent.value

    // Reload the raw YAML buffer if it has been loaded already and there are no
    // local YAML edits to preserve.
    if (
      rawYamlContent.value !== null &&
      !hasLocalYamlEdits &&
      oldProject !== null &&
      newProject !== null &&
      newProject !== oldProject
    ) {
      await handleLoadYaml()
    }
  },
  { deep: false } // Shallow watch - we only care if the project object reference changes
)

// Watch for entity query parameter (from dependency graph deep links)
watch(
  () => route.query.entity,
  (entityName) => {
    if (entityName && typeof entityName === 'string') {
      activeTab.value = 'entities'
      entityToEdit.value = entityName
      // Clear query param after triggering
      router.replace({ query: { ...route.query, entity: undefined } })
    }
  },
  { immediate: true }
)

// Watch for task status updates to apply styling
watch(
  () => taskStatusStore.taskStatus,
  () => {
    applyTaskStatusToNodes()
  },
  { deep: true }
)

// Watch for dependency graph updates to apply task status
watch(
  () => dependencyGraph.value,
  async () => {
    await syncGraphViewState()
  }
)

// Watch for task filter changes to show/hide nodes
watch(
  () => currentTaskFilter.value,
  () => {
    applyTaskFilter()
  }
)

watch(
  () => colorByMode.value,
  (mode) => {
    window.localStorage.setItem(colorByStorageKey.value, mode)
    applyTaskStatusToNodes()
  }
)

watch(
  () => nodeLabelFontSize.value,
  (fontSize) => {
    window.localStorage.setItem(nodeLabelFontSizeStorageKey.value, String(fontSize))
  }
)

watch(
  () => detailsDrawerTab.value,
  async (tab) => {
    if (!selectedNode.value) return
    if (tab === 'yaml' && drawerYamlLoadedEntity.value !== selectedNode.value) {
      await loadEntityYamlForDrawer(selectedNode.value)
    }
    if (tab === 'note' && drawerNoteLoadedEntity.value !== selectedNode.value) {
      await loadDrawerNote(selectedNode.value)
    }
  }
)

// Apply task filter to show/hide nodes based on status
function applyTaskFilter() {
  if (!cy.value || !taskStatusStore.taskStatus) return

  const filter = currentTaskFilter.value

  cy.value.nodes().forEach((node) => {
    const entityName = node.id()
    const status = taskStatusStore.getEntityStatus(entityName)

    if (!status) {
      // If no status info, show by default
      node.style('display', 'element')
      return
    }

    const shouldShow = shouldShowNodeForTaskFilter(status, filter)

    node.style('display', shouldShow ? 'element' : 'none')
  })

  // Also hide edges connected to hidden nodes
  cy.value.edges().forEach((edge) => {
    const source = edge.source()
    const target = edge.target()
    const sourceHidden = source.style('display') === 'none'
    const targetHidden = target.style('display') === 'none'

    edge.style('display', sourceHidden || targetHidden ? 'none' : 'element')
  })
}
</script>

<style scoped>
.gap-2 {
  gap: 0.5rem;
}

.gap-4 {
  gap: 1rem;
}

.graph-card {
  display: flex;
  flex-direction: column;
  height: calc(100vh - 360px);
  min-height: 500px;
}

.graph-card-content {
  flex: 1;
  display: flex;
  overflow: hidden;
  position: relative;
}

.graph-container {
  width: 100%;
  height: 100%;
  position: relative;
  background: transparent;
}

.graph-stats-overlay {
  position: absolute;
  top: 16px;
  left: 16px;
  z-index: 10;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 8px;
  pointer-events: none;
}

.stats-card {
  display: inline-block;
  align-self: flex-start;
  background: transparent !important;
  backdrop-filter: blur(8px);
  box-shadow: none;
  border: none;
  border-radius: 8px;
}

.stats-card--summary {
  width: 280px;
  max-width: calc(100vw - 32px);
}

.stats-card--legend {
  width: max-content;
  max-width: calc(100vw - 32px);
}

.task-completion-summary {
  font-size: 1.125rem;
  line-height: 1.2;
}

.task-completion-chip {
  width: 1.75rem;
  min-width: 1.75rem;
  max-width: 1.75rem;
  padding-inline: 0;
  justify-content: center;
}

.task-completion-chip :deep(.v-chip__content) {
  width: 100%;
  justify-content: center;
  padding: 0;
  font-size: 0.625rem;
}

.graph-fab-container {
  position: absolute;
  bottom: 16px;
  right: 16px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  z-index: 10;
}

.graph-fab {
  background: rgba(var(--v-theme-surface), 0.9) !important;
  backdrop-filter: blur(8px);
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.15);
  transition: all 0.2s ease;
}

.graph-fab:hover {
  background: rgba(var(--v-theme-surface), 1) !important;
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.25);
  transform: translateY(-2px);
}

/* Quick edit drawer styles */
.drawer-body {
  display: flex;
  flex-direction: column;
  height: calc(100vh - 112px); /* viewport - toolbar - footer */
  overflow: hidden;
}

.drawer-alerts {
  flex-shrink: 0; /* Don't shrink alerts */
}

.drawer-editor {
  flex: 1;
  min-height: 0; /* Critical for flex */
  overflow: hidden;
}

.drawer-window {
  height: 100%;
}

.drawer-window-item {
  height: 100%;
}

.drawer-window-item :deep(.v-window-item__content) {
  height: 100%;
}

.drawer-tab-content {
  height: 100%;
}

.drawer-footer {
  position: sticky;
  bottom: 0;
  background: rgb(var(--v-theme-surface));
  z-index: 10;
}

.drawer-editor :deep(.monaco-editor-container) {
  height: 100% !important;
}

.data-source-info {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  height: 100%;
  text-align: center;
}
</style>
