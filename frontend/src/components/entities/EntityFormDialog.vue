<template>
  <v-dialog
    v-model="dialogModel"
    location="top"
    :offset="DIALOG_TOP_OFFSET"
    :width="dialogContainerWidth"
    :max-width="dialogContainerWidth"
    :height="dialogContainerHeight"
    persistent
    scrollable
  >
    <v-card class="entity-dialog-card" style="height: 100%">
      <v-toolbar color="primary" density="compact">
        <v-toolbar-title>
          <v-icon :icon="mode === 'create' ? 'mdi-plus-circle' : 'mdi-pencil'" class="mr-2" />
          {{ mode === 'create' ? 'Create Entity' : `Edit ${entity?.name}` }}
        </v-toolbar-title>

        <!-- External Storage Badge -->
        <v-chip
          v-if="hasExternalValues && mode === 'edit'"
          color="white"
          variant="outlined"
          size="small"
          prepend-icon="mdi-database-outline"
          class="ml-2"
        >
          External Storage
        </v-chip>

        <v-spacer />

        <!-- Three-state view toggle -->
        <v-btn-toggle v-model="viewMode" mandatory density="compact" :disabled="mode === 'create'" class="mr-2">
          <v-btn value="form" size="small">
            <v-icon size="small">mdi-form-select</v-icon>
            <v-tooltip activator="parent" location="bottom">Form Only</v-tooltip>
          </v-btn>
          <v-btn value="both" size="small">
            <v-icon size="small">mdi-view-split-vertical</v-icon>
            <v-tooltip activator="parent" location="bottom">Split View (Ctrl+Shift+P)</v-tooltip>
          </v-btn>
          <v-btn value="preview" size="small">
            <v-icon size="small">mdi-table</v-icon>
            <v-tooltip activator="parent" location="bottom">Preview Only</v-tooltip>
          </v-btn>
        </v-btn-toggle>
      </v-toolbar>

      <v-tabs v-model="activeTab" bg-color="primary">
        <v-tab value="basic">Basic</v-tab>
        <v-tab v-if="isMergedEntityType" value="branches" :disabled="false">
          <v-icon icon="mdi-source-branch" class="mr-1" size="small" />
          Branches
          <v-tooltip activator="parent" location="bottom">Primary configuration for merged entities</v-tooltip>
        </v-tab>
        <v-tab value="relationships" :disabled="mode === 'create'">Foreign Keys</v-tab>
        <v-tab value="filters" :disabled="mode === 'create'">Filters</v-tab>
        <v-tab value="unnest" :disabled="mode === 'create'">Unnest</v-tab>
        <v-tab v-if="!isMergedEntityType" value="append" :disabled="mode === 'create'">Append</v-tab>
        <v-tab value="extra_columns" :disabled="mode === 'create'">Extra Columns</v-tab>
        <v-tab value="replacements" :disabled="mode === 'create'">Replace</v-tab>
        <v-tab value="yaml" :disabled="mode === 'create'">
          <v-icon icon="mdi-code-braces" class="mr-1" size="small" />
          YAML
        </v-tab>
      </v-tabs>

      <v-card-text class="pa-0 dialog-content" :class="{ 'split-container': viewMode !== 'form' }">
        <!-- Loading overlay while fetching entity data -->
        <v-overlay v-model="loading" contained persistent class="align-center justify-center">
          <v-progress-circular indeterminate size="64" color="primary" />
          <div class="mt-4 text-h6">Loading entity data...</div>
        </v-overlay>

        <div :class="viewMode !== 'form' ? 'split-layout' : ''" :data-view-mode="viewMode">
          <!-- Left: Entity Form -->
          <div
            v-show="viewMode === 'form' || viewMode === 'both'"
            :class="viewMode === 'both' ? 'form-panel' : 'pt-6 px-4 form-content'"
          >
            <v-alert
              v-if="columnAvailabilityError"
              data-testid="column-availability-error"
              type="error"
              variant="tonal"
              density="compact"
              class="mb-4"
            >
              <div class="text-body-2">{{ columnAvailabilityError.message }}</div>
              <div v-if="columnAvailabilityError.tips?.length" class="mt-2">
                <div class="text-caption font-weight-bold">Suggestions:</div>
                <ul class="text-caption mt-1 pl-4">
                  <li v-for="(tip, index) in columnAvailabilityError.tips" :key="index">{{ tip }}</li>
                </ul>
              </div>
            </v-alert>

            <v-alert v-if="draft" type="info" variant="tonal" density="compact" class="mb-4" data-testid="draft-notice">
              Suggested by the Advisor and not saved yet. Changed:
              <template v-for="(setting, index) in draft.changedSettings" :key="setting"
                ><template v-if="index > 0">, </template><code>{{ setting }}</code></template
              >. Review the change before you save it.
            </v-alert>

            <v-window v-model="activeTab">
              <v-window-item value="basic">
                <v-defaults-provider
                  :defaults="{
                    VTextField: { density: 'compact', variant: 'outlined' },
                    VSelect: { density: 'compact', variant: 'outlined' },
                    VAutocomplete: { density: 'compact', variant: 'outlined' },
                    VCombobox: { density: 'compact', variant: 'outlined' },
                    VCheckbox: { density: 'compact', hideDetails: true },
                  }"
                >
                  <v-form ref="formRef" v-model="formValid" class="compact-form">
                    <div
                      v-if="
                        mode === 'create' &&
                        (targetModelEntitiesLoading ||
                          targetModelEntityOptionsError ||
                          targetModelEntityOptions.length > 0)
                      "
                      class="form-row"
                    >
                      <v-autocomplete
                        v-if="targetModelEntityOptions.length > 0"
                        :model-value="selectedTargetEntityName"
                        :items="targetModelEntityOptions"
                        item-title="name"
                        item-value="name"
                        label="Start from target model"
                        variant="outlined"
                        clearable
                        :loading="targetModelEntitiesLoading"
                        @update:model-value="handleTargetEntitySelection"
                      />
                      <div v-else-if="targetModelEntitiesLoading" class="text-caption">
                        Loading target-model entities...
                      </div>
                      <v-alert v-if="targetModelEntityOptionsError" type="warning" variant="tonal" density="compact">
                        {{ targetModelEntityOptionsError }}
                      </v-alert>
                    </div>

                    <!-- Entity Name, Type, and Source/Data Source on same row -->
                    <div class="form-row">
                      <v-row no-gutters>
                        <v-col cols="4" class="pr-2">
                          <v-text-field
                            ref="entityNameField"
                            v-model="formData.name"
                            label="Entity Name *"
                            :rules="nameRules"
                            :readonly="Boolean(selectedTargetEntity)"
                            variant="outlined"
                            required
                          />
                        </v-col>

                        <v-col cols="4" class="px-1">
                          <!-- Entity Type -->
                          <v-select
                            :model-value="entityTypeValue"
                            :items="entityTypeOptionsForSelection"
                            label="Type *"
                            :rules="entityTypeRules"
                            variant="outlined"
                            required
                            hide-details="auto"
                            @update:model-value="handleEntityTypeSelection"
                          >
                            <template #append-inner>
                              <v-tooltip location="top" text="How this entity gets its data">
                                <template #activator="{ props }">
                                  <v-icon
                                    v-bind="props"
                                    icon="mdi-help-circle-outline"
                                    size="small"
                                    class="text-medium-emphasis"
                                    tabindex="0"
                                  />
                                </template>
                              </v-tooltip>
                            </template>
                          </v-select>
                        </v-col>

                        <v-col cols="4" class="pl-2">
                          <!-- Source Entity (only for 'entity' type) -->
                          <v-autocomplete
                            v-if="formData.type === 'entity'"
                            v-model="formData.source"
                            :items="availableSourceEntities"
                            label="Source Entity"
                            variant="outlined"
                            :disabled="isSourceEntityFieldDisabled"
                            clearable
                            persistent-placeholder
                          >
                            <template v-if="sourceReferenceColumn" #append-inner>
                              <v-tooltip location="top" max-width="400">
                                <template #activator="{ props }">
                                  <v-icon
                                    v-bind="props"
                                    icon="mdi-help-circle-outline"
                                    size="small"
                                    class="text-medium-emphasis field-help-icon"
                                    tabindex="0"
                                    data-testid="source-entity-help"
                                  />
                                </template>
                                <div class="text-body-2">
                                  Selecting <strong>{{ sourceReferenceColumn }}</strong> in Columns adds a parent
                                  reference. Values come from the source entity's <strong>system_id</strong>, matching
                                  FK behavior.
                                </div>
                              </v-tooltip>
                            </template>
                          </v-autocomplete>

                          <!-- Data Source (only for 'sql' type) -->
                          <v-autocomplete
                            v-if="formData.type === 'sql'"
                            v-model="formData.data_source"
                            :items="availableDataSources"
                            label="Data Source *"
                            :rules="formData.type === 'sql' ? requiredRule : []"
                            variant="outlined"
                            clearable
                          />
                        </v-col>
                      </v-row>
                    </div>

                    <v-alert
                      v-if="
                        selectedTargetEntity &&
                        (!sourceTypeExplicitlySelected || selectedTargetEntity.role === 'classifier')
                      "
                      type="info"
                      variant="tonal"
                      density="compact"
                      class="mb-4"
                    >
                      <div v-if="!sourceTypeExplicitlySelected">
                        Select a Shape Shifter type before saving this target entity. The default
                        <code>entity</code> value does not count as a selection.
                      </div>
                      <div v-if="selectedTargetEntity.role === 'classifier'">
                        Classifiers must use <code>fixed</code> values or an <code>sql</code> query.
                      </div>
                    </v-alert>

                    <v-card
                      v-if="selectedTargetEntity"
                      class="mb-4"
                      variant="tonal"
                      data-testid="target-model-requirements"
                    >
                      <v-card-title class="text-subtitle-1">Target model requirements</v-card-title>
                      <v-card-text class="pt-0">
                        <p v-if="selectedTargetEntity.role"><strong>Role:</strong> {{ selectedTargetEntity.role }}</p>
                        <p v-if="selectedTargetEntity.description">
                          <strong>Description:</strong> {{ selectedTargetEntity.description }}
                        </p>
                        <p v-if="selectedTargetEntity.target_table">
                          <strong>Target table:</strong> <code>{{ selectedTargetEntity.target_table }}</code>
                        </p>

                        <div class="mt-2">
                          <div class="font-weight-medium">Required columns</div>
                          <ul v-if="selectedTargetEntity.required_columns.length" class="pl-4">
                            <li v-for="column in selectedTargetEntity.required_columns" :key="column">
                              <code>{{ column }}</code>
                            </li>
                          </ul>
                          <p v-else class="mb-0">No required columns.</p>
                        </div>

                        <div class="mt-2">
                          <div class="font-weight-medium">Required links</div>
                          <ul v-if="selectedTargetEntity.required_links.length" class="pl-4">
                            <li v-for="(link, linkIndex) in selectedTargetEntity.required_links" :key="linkIndex">
                              <span>{{ link.path.length > 1 ? 'Path' : 'Target' }}: </span>
                              <template
                                v-for="(entityName, entityIndex) in link.path"
                                :key="`${linkIndex}-${entityIndex}`"
                              >
                                <span v-if="entityIndex > 0" aria-hidden="true"> → </span>
                                <span>
                                  {{ entityName }}
                                  <span v-if="link.missing_entities.includes(entityName)" class="text-medium-emphasis">
                                    (not in project)
                                  </span>
                                </span>
                              </template>
                              <div v-if="link.required_when_has_new_rows" class="mt-1">
                                <v-chip size="x-small" color="info" variant="tonal">Conditional</v-chip>
                                Required only if final reconciliation selects one or more rows from
                                <code>{{ link.required_when_has_new_rows }}</code> for insertion.
                              </div>
                            </li>
                          </ul>
                          <p v-else class="mb-0">No required links.</p>
                        </div>
                      </v-card-text>
                    </v-card>

                    <!-- File Options Row (for CSV, Excel types) -->
                    <div class="form-row" v-if="isFileType">
                      <v-row no-gutters>
                        <!-- Filename -->
                        <v-col :cols="formData.type === 'csv' ? 8 : 12" :class="formData.type === 'csv' ? 'pr-2' : ''">
                          <v-autocomplete
                            v-model="formData.options.filename"
                            :items="availableProjectFiles"
                            item-title="name"
                            item-value="name"
                            label="File *"
                            :rules="requiredRule"
                            variant="outlined"
                            clearable
                            :loading="filesLoading"
                            @update:model-value="handleExcelFileSelection"
                          >
                            <template v-slot:item="{ props, item }">
                              <v-list-item v-bind="props">
                                <template v-slot:append>
                                  <v-chip
                                    :color="item.raw.location === 'global' ? 'primary' : 'secondary'"
                                    size="x-small"
                                    variant="flat"
                                  >
                                    {{ item.raw.location === 'global' ? 'Global' : 'Project' }}
                                  </v-chip>
                                </template>
                              </v-list-item>
                            </template>
                          </v-autocomplete>
                        </v-col>

                        <!-- CSV Delimiter -->
                        <v-col v-if="formData.type === 'csv'" cols="4" class="pl-2">
                          <v-select
                            v-model="formData.options.sep"
                            :items="delimiterOptions"
                            label="Delimiter *"
                            :rules="requiredRule"
                            variant="outlined"
                          />
                        </v-col>
                      </v-row>

                      <!-- Excel Options (sheet name and range) -->
                      <v-row no-gutters v-if="isExcelType" class="mt-2">
                        <!-- Sheet Name -->
                        <v-col
                          :cols="formData.type === 'openpyxl' ? 6 : 12"
                          :class="formData.type === 'openpyxl' ? 'pr-2' : ''"
                        >
                          <v-autocomplete
                            v-model="formData.options.sheet_name"
                            :items="sheetOptions"
                            label="Sheet Name"
                            variant="outlined"
                            placeholder="Sheet1"
                            clearable
                            :loading="sheetOptionsLoading"
                            @update:model-value="handleSheetSelection"
                          />
                        </v-col>

                        <!-- Range (OpenPyxl only) -->
                        <v-col v-if="formData.type === 'openpyxl'" cols="6" class="pl-2">
                          <v-text-field
                            v-model="formData.options.range"
                            label="Cell Range"
                            variant="outlined"
                            placeholder="A1:G99"
                          />
                        </v-col>
                      </v-row>
                    </div>

                    <v-alert v-if="isMergedEntityType" type="info" variant="tonal" density="compact" class="mb-4">
                      <div class="text-caption">
                        <strong>Merged entity configuration</strong><br />
                        Use the <strong>Branches</strong> tab as the primary configuration surface for merged entities.
                      </div>
                      <ul class="text-caption mt-2 pl-4">
                        <li>
                          Available post-merge: <code>columns</code>, <code>keys</code>, <code>foreign_keys</code>,
                          <code>extra_columns</code>, <code>depends_on</code>, and <code>drop_duplicates</code>
                        </li>
                        <li>
                          Hidden because they do not apply to merged entities: <code>source</code>,
                          <code>data_source</code>, <code>query</code>, file options, and <code>append</code>
                        </li>
                        <li>
                          Preview headers describe which branch provides each column and which branches receive
                          null-filled values.
                        </li>
                      </ul>
                    </v-alert>

                    <!-- Identity Section: system_id (info), public_id (required), keys (required) -->
                    <div class="form-row">
                      <v-row no-gutters>
                        <!-- System ID (info only - always "system_id") -->
                        <v-col cols="4" class="pr-2">
                          <v-text-field
                            model-value="system_id"
                            label="System ID"
                            variant="outlined"
                            readonly
                            class="system-id-field"
                          >
                            <template #append-inner>
                              <v-tooltip location="top" max-width="400">
                                <template #activator="{ props }">
                                  <v-icon
                                    v-bind="props"
                                    icon="mdi-information-outline"
                                    size="small"
                                    class="text-medium-emphasis"
                                  />
                                </template>
                                <div class="text-body-2">
                                  <strong>System ID (Local Scope)</strong><br />
                                  Auto-incrementing local identifier (1, 2, 3...).<br />
                                  Always named 'system_id' - not configurable.
                                </div>
                              </v-tooltip>
                            </template>
                          </v-text-field>
                        </v-col>

                        <!-- Public ID (target system PK, defines FK columns) -->
                        <v-col cols="4" class="px-1">
                          <v-text-field
                            v-model="formData.public_id"
                            label="Public ID *"
                            variant="outlined"
                            placeholder="e.g., sample_type_id"
                            :rules="publicIdRules"
                            required
                          >
                            <template #append-inner>
                              <v-tooltip location="top" max-width="400">
                                <template #activator="{ props }">
                                  <v-icon
                                    v-bind="props"
                                    icon="mdi-information-outline"
                                    size="small"
                                    class="text-medium-emphasis"
                                  />
                                </template>
                                <div class="text-body-2">
                                  <strong>Public ID (Global Scope)</strong><br />
                                  1. Target system primary key name<br />
                                  2. Defines FK column names in child entities<br />
                                  Must end with '_id' (e.g., 'sample_type_id').
                                </div>
                              </v-tooltip>
                            </template>
                          </v-text-field>
                        </v-col>

                        <v-col cols="4" class="pl-2">
                          <!-- Keys (business keys) -->
                          <v-combobox
                            v-model="formData.keys"
                            :items="getReferenceAwareItems(columnAvailability?.business_keys ?? [])"
                            label="Business Keys *"
                            variant="outlined"
                            multiple
                            chips
                            closable-chips
                            persistent-placeholder
                          >
                            <template #chip="{ item, props: chipProps }">
                              <ValueReferenceChip
                                v-if="typeof item.raw === 'string' && item.raw.trim().startsWith('@value:')"
                                :value="item.raw"
                                :chip-props="chipProps"
                                :entities="completedCacheEntities"
                              />
                              <v-chip v-else v-bind="chipProps">{{ item.title }}</v-chip>
                            </template>
                          </v-combobox>
                        </v-col>
                      </v-row>
                    </div>

                    <!-- Missing direct target-ID output column guidance -->
                    <v-alert
                      v-if="activeFocus?.field === 'columns'"
                      type="info"
                      variant="tonal"
                      density="compact"
                      class="mb-4"
                      data-testid="direct-target-id-column-guidance"
                    >
                      <span v-if="activeFocus.column">
                        This entity does not produce the target ID column <code>{{ activeFocus.column }}</code
                        >. Add it to Columns or the SQL query, or clear the selection in Direct target IDs.
                      </span>
                      <span v-else>
                        This entity does not produce a target ID column for a selected target. Add the column or clear
                        the selection in Direct target IDs.
                      </span>
                    </v-alert>

                    <!-- Columns (for entity/fixed/file/merged types) -->
                    <div
                      class="form-row"
                      v-if="formData.type === 'entity' || formData.type === 'fixed' || isFileType || isMergedEntityType"
                    >
                      <v-combobox
                        ref="columnsField"
                        v-model="formData.columns"
                        :items="
                          formData.type === 'fixed'
                            ? (columnAvailability?.columns ?? [])
                            : getReferenceAwareItems(columnAvailability?.columns ?? [])
                        "
                        label="Columns"
                        variant="outlined"
                        multiple
                        chips
                        closable-chips
                        persistent-placeholder
                        :rules="formData.type === 'fixed' ? columnsRules : []"
                      >
                        <template v-if="formData.type === 'fixed' || isMergedEntityType" #append-inner>
                          <v-tooltip location="top" max-width="400">
                            <template #activator="{ props }">
                              <v-icon
                                v-bind="props"
                                icon="mdi-help-circle-outline"
                                size="small"
                                class="text-medium-emphasis"
                                tabindex="0"
                                data-testid="columns-help"
                              />
                            </template>
                            <div class="text-body-2">
                              <span v-if="formData.type === 'fixed'">
                                Fixed values grid fields. Business keys select produced fields but do not add grid
                                columns; system_id and public_id stay implicit in the stored schema.
                              </span>
                              <span v-else>
                                Optional post-merge column restriction. Leave empty to keep the full union returned by
                                all branches.
                              </span>
                            </div>
                          </v-tooltip>
                        </template>
                        <template #chip="{ item, props: chipProps }">
                          <ValueReferenceChip
                            v-if="
                              formData.type !== 'fixed' &&
                              typeof item.raw === 'string' &&
                              item.raw.trim().startsWith('@value:')
                            "
                            :value="item.raw"
                            :chip-props="chipProps"
                            :entities="completedCacheEntities"
                          />
                          <v-chip v-else v-bind="chipProps">{{ item.title }}</v-chip>
                        </template>
                      </v-combobox>
                    </div>

                    <!-- Detected Columns (for sql type, readonly display) -->
                    <div
                      class="form-row"
                      v-if="formData.type === 'sql' && (columnsOptions.length > 0 || columnsLoading)"
                    >
                      <v-combobox
                        ref="columnsField"
                        :model-value="columnsOptions"
                        label="Detected Columns"
                        variant="outlined"
                        multiple
                        chips
                        readonly
                        :loading="columnsLoading"
                        persistent-placeholder
                      />

                      <v-alert
                        v-if="sqlColumnSyncPending"
                        type="warning"
                        variant="tonal"
                        density="compact"
                        class="mt-2"
                      >
                        Detected SQL columns are not stored on this entity yet. Save is enabled so they can be
                        persisted.
                      </v-alert>

                      <v-alert v-else-if="sqlColumnMismatch" type="info" variant="tonal" density="compact" class="mt-2">
                        <div class="d-flex align-center justify-space-between ga-2 flex-wrap">
                          <span
                            >Stored columns differ from the current query result. They will remain unchanged until you
                            explicitly replace them.</span
                          >
                          <v-btn
                            size="small"
                            variant="outlined"
                            color="info"
                            :disabled="columnsLoading || detectedSqlColumns.length === 0"
                            @click="applyDetectedSqlColumns"
                          >
                            Use detected columns
                          </v-btn>
                        </div>
                      </v-alert>
                    </div>

                    <!-- Depends On and Direct target IDs (foreign_key_value_sources) on same row -->
                    <div class="form-row">
                      <v-row no-gutters>
                        <v-col cols="4" class="pr-2">
                          <v-combobox
                            v-model="formData.depends_on"
                            label="Depends On"
                            :items="availableSourceEntities"
                            variant="outlined"
                            multiple
                            chips
                            closable-chips
                            persistent-placeholder
                          />
                        </v-col>
                        <v-col v-if="directTargetIdsVisible" cols="8" class="pl-2" data-testid="direct-target-ids">
                          <v-select
                            v-if="directTargetIdsUiState === 'ready'"
                            v-model="selectedDirectTargetIds"
                            label="Direct target IDs"
                            :items="directForeignKeyItems"
                            item-title="title"
                            item-value="value"
                            variant="outlined"
                            multiple
                            chips
                            closable-chips
                            persistent-placeholder
                          >
                            <template #append-inner>
                              <v-tooltip
                                location="top"
                                max-width="400"
                                text="Sets foreign_key_value_sources.&lt;target&gt; to public_id. Project Foreign Keys are not created."
                              >
                                <template #activator="{ props }">
                                  <v-icon
                                    v-bind="props"
                                    icon="mdi-help-circle-outline"
                                    size="small"
                                    class="text-medium-emphasis"
                                    tabindex="0"
                                    data-testid="direct-target-ids-help"
                                  />
                                </template>
                              </v-tooltip>
                            </template>
                          </v-select>
                          <v-alert
                            v-if="directTargetIdsUiState === 'unresolvable'"
                            type="error"
                            variant="tonal"
                            density="compact"
                          >
                            The project target model could not be resolved. Direct target IDs are unavailable.
                          </v-alert>
                          <v-alert
                            v-else-if="directTargetIdsUiState === 'error'"
                            type="error"
                            variant="tonal"
                            density="compact"
                          >
                            {{ directForeignKeysError }}
                          </v-alert>

                          <div
                            v-if="preservedValueSourceEntries.length > 0"
                            class="mt-2"
                            data-testid="direct-target-ids-preserved"
                          >
                            <div class="text-caption text-medium-emphasis">Preserved value sources</div>
                            <div v-for="entry in preservedValueSourceEntries" :key="entry.target" class="text-caption">
                              <code>{{ entry.target }}</code
                              >: {{ entry.reason }}
                            </div>
                          </div>
                        </v-col>
                      </v-row>
                    </div>

                    <!-- Fixed Values Grid (only for fixed type) -->
                    <div class="form-row" v-if="formData.type === 'fixed'">
                      <!-- External Values Status Badge -->
                      <div v-if="hasExternalValues" class="mb-2 d-flex align-center">
                        <v-chip color="primary" size="small" prepend-icon="mdi-database-outline" variant="tonal">
                          External Data Storage
                          <v-tooltip activator="parent" location="bottom">
                            <div class="text-body-2">
                              <strong>Values stored in separate file</strong>
                              <div class="mt-1">
                                • Data loaded from external storage on open<br />
                                • Changes saved back to file on save<br />
                                • Reduces project file size for large datasets
                              </div>
                            </div>
                          </v-tooltip>
                        </v-chip>
                        <span class="text-caption text-medium-emphasis ml-2"> Values loaded from file (editable) </span>
                      </div>

                      <v-alert
                        v-if="mode === 'edit' && fixedValuesConverted"
                        type="info"
                        variant="tonal"
                        density="compact"
                        class="mb-2"
                      >
                        Some stored values have been converted to the types of their columns. Save to store the
                        converted values.
                      </v-alert>

                      <!-- Loading Indicator for External Values -->
                      <v-alert v-if="loadingExternalValues" type="info" variant="tonal" density="compact" class="mb-2">
                        <div class="d-flex align-center">
                          <v-progress-circular indeterminate size="20" width="2" class="mr-2" />
                          <span>Loading external values...</span>
                        </div>
                      </v-alert>

                      <!-- Error Loading External Values -->
                      <v-alert
                        v-else-if="externalValuesError"
                        type="error"
                        variant="tonal"
                        density="compact"
                        class="mb-2"
                      >
                        <v-alert-title>Failed to Load External Values</v-alert-title>
                        <div class="d-flex align-center justify-space-between">
                          <span>{{ externalValuesError }}</span>
                          <v-btn
                            size="small"
                            color="error"
                            variant="outlined"
                            prepend-icon="mdi-refresh"
                            @click="currentEntity && loadExternalValuesIfNeeded(currentEntity)"
                          >
                            Retry
                          </v-btn>
                        </div>
                      </v-alert>

                      <!-- Fixed Values Grid -->
                      <FixedValuesGrid
                        v-else-if="fixedValuesColumns.length > 0"
                        v-model="formData.values"
                        v-model:column-types="formData.column_types"
                        :columns="fixedValuesColumns"
                        :public-id="formData.public_id"
                        height="400px"
                        @values-converted="fixedValuesConverted = true"
                      />
                      <v-alert v-else type="info" variant="tonal" density="compact" class="mb-2">
                        <v-alert-title>No Columns Defined</v-alert-title>
                        Add produced columns above to define the grid structure for fixed values. Business keys do not
                        create grid columns.
                      </v-alert>
                    </div>

                    <!-- Drop Duplicates and Drop Empty Rows on same row -->
                    <div class="form-row">
                      <v-row no-gutters>
                        <!-- Drop Duplicates -->
                        <v-col cols="6" class="pr-2">
                          <v-row no-gutters class="mb-2">
                            <v-col cols="4">
                              <v-checkbox
                                v-model="formData.drop_duplicates.enabled"
                                label="Drop Duplicates"
                                hide-details
                              />
                            </v-col>
                            <v-col cols="8" class="pl-1">
                              <v-checkbox
                                v-model="formData.check_functional_dependency"
                                label="Check Functional Dependency"
                                hide-details
                                :disabled="!formData.drop_duplicates.enabled"
                              />
                            </v-col>
                          </v-row>

                          <v-combobox
                            v-model="formData.drop_duplicates.columns"
                            :items="getReferenceAwareItems(columnAvailability?.drop_duplicates ?? [])"
                            label="Deduplication Columns"
                            variant="outlined"
                            multiple
                            chips
                            closable-chips
                            persistent-placeholder
                            :placeholder="formData.drop_duplicates.enabled ? 'All columns' : undefined"
                            :disabled="!formData.drop_duplicates.enabled"
                          >
                            <template #chip="{ item, props: chipProps }">
                              <ValueReferenceChip
                                v-if="typeof item.raw === 'string' && item.raw.trim().startsWith('@value:')"
                                :value="item.raw"
                                :chip-props="chipProps"
                                :entities="completedCacheEntities"
                              />
                              <v-chip v-else v-bind="chipProps">{{ item.title }}</v-chip>
                            </template>
                          </v-combobox>
                        </v-col>

                        <!-- Drop Empty Rows -->
                        <v-col cols="6" class="pl-2">
                          <v-row no-gutters class="mb-2">
                            <v-col cols="12" class="pr-1">
                              <v-checkbox
                                v-model="formData.drop_empty_rows.enabled"
                                label="Drop Empty Rows"
                                hide-details
                              />
                            </v-col>
                          </v-row>
                          <v-combobox
                            v-model="formData.drop_empty_rows.columns"
                            :items="getReferenceAwareItems(columnAvailability?.drop_empty_rows ?? [])"
                            label="Columns to Check for Empty Values"
                            variant="outlined"
                            multiple
                            chips
                            closable-chips
                            persistent-placeholder
                            :placeholder="formData.drop_empty_rows.enabled ? 'All columns' : undefined"
                            :disabled="!formData.drop_empty_rows.enabled"
                          >
                            <template #chip="{ item, props: chipProps }">
                              <ValueReferenceChip
                                v-if="typeof item.raw === 'string' && item.raw.trim().startsWith('@value:')"
                                :value="item.raw"
                                :chip-props="chipProps"
                                :entities="completedCacheEntities"
                              />
                              <v-chip v-else v-bind="chipProps">{{ item.title }}</v-chip>
                            </template>
                          </v-combobox>
                        </v-col>
                      </v-row>
                    </div>

                    <!-- Smart Suggestions Panel -->
                    <div class="form-row" v-if="(showSuggestions || suggestionsLoading) && fkSuggestionsEnabled">
                      <v-progress-linear v-if="suggestionsLoading" indeterminate color="primary" class="mb-2" />

                      <SuggestionsPanel
                        v-if="suggestions && !suggestionsLoading"
                        :suggestions="suggestions"
                        @accept-foreign-key="handleAcceptForeignKey"
                        @reject-foreign-key="handleRejectForeignKey"
                        @accept-dependency="handleAcceptDependency"
                        @reject-dependency="handleRejectDependency"
                      />
                    </div>

                    <!-- SQL Query -->
                    <div class="form-row" v-if="formData.type === 'sql'">
                      <SqlEditor
                        v-model="formData.query"
                        height="250px"
                        help-text="SQL query to execute against the selected data source"
                        :error="formValid === false && !formData.query ? 'SQL query is required' : ''"
                      />
                    </div>

                    <v-alert v-if="error" type="error" variant="tonal" class="mt-4 project-save-error">
                      {{ error }}
                      <template v-if="renameConflictDependents.length">
                        <div class="mt-2">Referenced by: {{ renameConflictDependents.join(', ') }}.</div>
                        <div class="mt-2">
                          Cancel the rename or update these dependencies first. To rename them together, edit the
                          project YAML and update the matching task sidecar keys.
                        </div>
                      </template>
                    </v-alert>
                  </v-form>
                </v-defaults-provider>
              </v-window-item>

              <v-window-item value="relationships">
                <foreign-key-editor
                  :model-value="formData.foreign_keys"
                  :available-entities="availableSourceEntities"
                  :project-name="projectName"
                  :entity-name="formData.name"
                  :column-candidates="columnAvailability?.foreign_keys ?? []"
                  :reference-entities="completedCacheEntities"
                  :reference-suggestions="referenceSuggestions"
                  :is-entity-saved="mode === 'edit'"
                  :has-unsaved-changes="hasUnsavedValues"
                  @update:model-value="handleForeignKeysUpdate"
                />
              </v-window-item>

              <v-window-item value="filters">
                <filters-editor v-model="formData.advanced.filters" :available-entities="availableSourceEntities" />
              </v-window-item>

              <v-window-item value="unnest">
                <unnest-editor
                  v-model="formData.advanced.unnest"
                  :id-var-columns="columnAvailability?.unnest.id_vars ?? []"
                  :value-var-columns="columnAvailability?.unnest.value_vars ?? []"
                  :reference-entities="completedCacheEntities"
                  :reference-suggestions="referenceSuggestions"
                />
              </v-window-item>

              <v-window-item v-if="!isMergedEntityType" value="append">
                <append-editor
                  v-model="formData.advanced.append"
                  :available-entities="availableSourceEntities"
                  :data-source-names="availableDataSources"
                  :parent-columns="effectiveEntityColumns"
                  :parent-public-id="formData.public_id"
                  :fixed-values-columns="fixedValuesColumns"
                  :source-entity-columns="sourceEntityColumnsMap"
                  :source-entity-public-ids="sourceEntityPublicIdMap"
                />
              </v-window-item>

              <v-window-item value="branches">
                <branch-editor
                  v-model="formData.advanced.branches"
                  :available-entities="availableSourceEntities"
                  :parent-entity="formData.name"
                  :source-entity-columns="sourceEntityColumnsMap"
                  :source-entity-public-ids="sourceEntityPublicIdMap"
                />
              </v-window-item>

              <v-window-item value="extra_columns">
                <extra-columns-editor
                  v-model="formData.advanced.extra_columns"
                  :available-columns="columnAvailability?.extra_columns.sources ?? []"
                  :reserved-names="extraColumnsReservedNames"
                  :public-id-name="extraColumnsPublicIdName"
                />
              </v-window-item>

              <v-window-item value="replacements">
                <replacements-editor
                  v-model="formData.advanced.replacements"
                  :available-columns="columnAvailability?.replacements ?? []"
                />
              </v-window-item>

              <v-window-item value="yaml">
                <v-alert type="info" variant="tonal" density="compact" class="mb-4">
                  <div class="text-caption">
                    <v-icon icon="mdi-information" size="small" class="mr-1" />
                    Edit the entity in YAML format. Changes will be synced with the form editor.
                  </div>
                </v-alert>

                <yaml-editor
                  v-model="yamlContent"
                  height="500px"
                  mode="entity"
                  :validation-context="validationContext"
                  :validate-on-change="true"
                  @validate="handleYamlValidation"
                  @change="handleYamlChange"
                />

                <v-alert v-if="yamlError" type="error" density="compact" variant="tonal" class="mt-2">
                  {{ yamlError }}
                </v-alert>
              </v-window-item>
            </v-window>
          </div>

          <!-- Right: Live Preview Panel -->
          <div v-show="viewMode === 'both' || viewMode === 'preview'" class="preview-panel">
            <div class="preview-header">
              <div class="d-flex align-center justify-space-between pa-2">
                <div class="preview-toolbar-controls d-flex align-center">
                  <v-select
                    v-model="previewLimit"
                    :items="previewLimitOptions"
                    item-title="title"
                    item-value="value"
                    label="Rows"
                    density="compact"
                    variant="outlined"
                    style="max-width: 150px"
                    hide-details
                    @update:model-value="refreshPreview"
                  />

                  <v-btn
                    size="small"
                    variant="tonal"
                    @click="refreshPreview"
                    :loading="previewLoading"
                    :disabled="!canPreview"
                  >
                    <v-icon start size="small">mdi-refresh</v-icon>
                    Refresh
                  </v-btn>

                  <v-chip v-if="livePreviewData" size="small" color="primary" variant="tonal">
                    {{ livePreviewData.total_rows_in_preview || 0 }} rows
                  </v-chip>

                  <v-select
                    v-if="formData.type === 'merged'"
                    v-model="previewTargetMode"
                    :items="previewTargetOptions"
                    item-title="title"
                    item-value="value"
                    label="Preview"
                    density="compact"
                    variant="outlined"
                    style="max-width: 190px"
                    hide-details
                    @update:model-value="refreshPreview"
                  />

                  <v-select
                    v-if="previewTargetMode === 'source' && previewSourceBranchOptions.length > 0"
                    v-model="selectedPreviewSourceBranch"
                    :items="previewSourceBranchOptions"
                    item-title="title"
                    item-value="value"
                    label="Source branch"
                    density="compact"
                    variant="outlined"
                    style="max-width: 240px"
                    hide-details
                    @update:model-value="refreshPreview"
                  />

                  <v-select
                    v-if="mergedPreviewHasBranchFilter"
                    v-model="selectedPreviewBranch"
                    :items="previewBranchOptions"
                    item-title="title"
                    item-value="value"
                    label="Branch"
                    density="compact"
                    variant="outlined"
                    style="max-width: 190px"
                    hide-details
                  />

                  <v-chip v-if="livePreviewLastRefresh" size="small" variant="text">
                    <v-icon start size="x-small">mdi-clock-outline</v-icon>
                    {{ formatRefreshTime(livePreviewLastRefresh) }}
                  </v-chip>
                </div>

                <v-checkbox
                  v-model="autoRefreshEnabled"
                  label="Auto-refresh"
                  density="compact"
                  hide-details
                  class="mt-0"
                />
              </div>

              <v-alert
                v-if="previewError"
                type="error"
                density="compact"
                closable
                class="ma-2"
                @click:close="previewError = null"
              >
                <div v-if="typeof previewError === 'string'">{{ previewError }}</div>
                <div v-else-if="previewError?.detail?.message">
                  <div class="font-weight-bold mb-1">{{ previewError.detail.error_type || 'Error' }}</div>
                  <div class="text-caption" style="white-space: pre-wrap">{{ previewError.detail.message }}</div>
                  <div v-if="previewError.detail.tips?.length" class="mt-2">
                    <div class="text-caption font-weight-bold">Suggestions:</div>
                    <ul class="text-caption mt-1">
                      <li v-for="(tip, idx) in previewError.detail.tips" :key="idx">{{ tip }}</li>
                    </ul>
                  </div>
                </div>
                <div v-else-if="previewError?.message">
                  {{ previewError.message }}
                </div>
                <div v-else>{{ previewError }}</div>
              </v-alert>

              <v-alert v-if="!canPreview" type="info" density="compact" class="ma-2">
                Entity must be saved before preview is available
              </v-alert>
            </div>

            <div class="preview-content">
              <v-progress-linear v-if="previewLoading" indeterminate color="primary" />

              <div
                v-if="!previewLoading && isPreviewingBranchSource && selectedPreviewSourceBranchOption"
                class="d-flex flex-wrap align-center ga-2 px-2 pt-2"
              >
                <v-chip size="small" color="teal" variant="tonal">
                  <v-icon start size="x-small">mdi-source-branch</v-icon>
                  Previewing source rows for {{ selectedPreviewSourceBranchOption.value }}
                </v-chip>
                <v-chip size="small" color="secondary" variant="outlined">
                  <v-icon start size="x-small">mdi-database-eye</v-icon>
                  {{ selectedPreviewSourceBranchOption.source }}
                </v-chip>
              </div>

              <div v-if="livePreviewData && !previewLoading" class="preview-table-container">
                <div class="preview-grid-wrapper">
                  <ag-grid-vue
                    class="ag-theme-alpine preview-ag-grid"
                    :style="{ height: '100%', width: '100%' }"
                    :columnDefs="previewColumnDefs"
                    :rowData="previewRowData"
                    :defaultColDef="previewDefaultColDef"
                    :animateRows="true"
                    :suppressCellFocus="true"
                    :headerHeight="32"
                    :rowHeight="28"
                  />
                </div>
              </div>

              <div
                v-else-if="!previewLoading && !livePreviewData"
                class="d-flex align-center justify-center pa-8 text-disabled"
              >
                <div class="text-center">
                  <v-icon size="64" color="disabled">mdi-table-off</v-icon>
                  <div class="mt-2">No preview data</div>
                  <div class="text-caption">Click Refresh to load preview</div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </v-card-text>

      <v-card-actions>
        <!-- Pending fixed-row mapping sync notice -->
        <template v-if="mappingSyncPending">
          <v-chip color="warning" size="small" prepend-icon="mdi-alert-circle" class="ml-2">
            Rows saved; mapping changes pending
          </v-chip>
          <v-btn
            color="warning"
            variant="text"
            size="small"
            :loading="mappingSyncRetrying"
            @click="handleRetryMappingSync"
          >
            Retry mapping
          </v-btn>
          <span v-if="mappingSyncConflictKeys.length" class="text-caption text-error ml-2">
            Changed keys: {{ mappingSyncConflictKeys.join(', ') }}
          </span>
        </template>
        <!-- Materialization buttons (edit mode only, not create) -->
        <!-- DEBUG: mode={{ mode }}, currentEntity={{ !!currentEntity }}, materialized={{ currentEntity?.materialized?.enabled }} -->
        <template v-if="mode === 'edit' && currentEntity">
          <v-btn
            v-if="currentEntity.materialized?.enabled"
            color="warning"
            variant="text"
            prepend-icon="mdi-database-arrow-up"
            @click="showUnmaterializeDialog = true"
            :disabled="loading"
          >
            Unmaterialize
          </v-btn>
          <v-btn
            v-else-if="currentEntity.entity_data.type !== 'fixed'"
            color="primary"
            variant="text"
            prepend-icon="mdi-database-arrow-down"
            @click="showMaterializeDialog = true"
            :disabled="loading"
          >
            Materialize
          </v-btn>
        </template>

        <!-- Save success indicator -->
        <v-fade-transition>
          <v-chip v-if="showSaveSuccess" color="success" size="small" prepend-icon="mdi-check-circle" class="ml-2">
            Saved successfully
            <v-tooltip v-if="hasExternalValues" activator="parent" location="bottom">
              Configuration and external values saved
            </v-tooltip>
          </v-chip>
        </v-fade-transition>

        <v-spacer />
        <v-btn variant="text" @click="handleCancel" :disabled="loading"> Close </v-btn>
        <v-btn color="primary" variant="flat" :loading="loading" :disabled="isSaveDisabled" @click="handleSubmit">
          <v-icon start>mdi-content-save</v-icon>
          Save
        </v-btn>
        <v-btn
          color="primary"
          variant="outlined"
          :loading="loading"
          :disabled="isSaveDisabled"
          @click="handleSubmitAndClose"
        >
          Save & Close
        </v-btn>
      </v-card-actions>

      <!-- Materialization Dialogs -->
      <MaterializeDialog
        v-model="showMaterializeDialog"
        :project-name="projectName"
        :entity-name="entity?.name || ''"
        @materialized="handleMaterialized"
      />
      <UnmaterializeDialog
        v-model="showUnmaterializeDialog"
        :project-name="projectName"
        :entity-name="entity?.name || ''"
        @unmaterialized="handleUnmaterialized"
      />

      <button
        v-if="!isCompactScreen"
        type="button"
        class="dialog-resize-handle"
        aria-label="Resize editor dialog"
        title="Drag to resize"
        @mousedown="startDialogResize"
      />
    </v-card>
  </v-dialog>
</template>

<script setup lang="ts">
/**
 * EntityFormDialog - Create and edit entities
 *
 * Supports dual-mode editing: visual form and raw YAML
 * Includes live preview panel for saved entities
 *
 * STATE MANAGEMENT STRATEGY:
 * - On dialog open, ALWAYS fetches fresh entity data from API (edit mode)
 * - This ensures we display the latest data from the YAML file (source of truth)
 * - Avoids issues with stale state in Pinia store or reactive prop chains
 * - Adds minimal overhead (~10-50ms API call) for guaranteed data consistency
 */
import { ref, computed, watch, watchEffect, onMounted, onUnmounted } from 'vue'
import { useDebounceFn } from '@vueuse/core'
import { useEntities, useSuggestions, useEntityPreview, useSettings, useColumnAvailability } from '@/composables'
import { useNotification } from '@/composables/useNotification'
import { useProjectStore, useEntityStore } from '@/stores'
import type { EntityResponse, FixedSchema, MappingSyncPending, MappingSyncRetryResult } from '@/api/entities'
import type { EntityDraft } from '@/stores/entity'
import type { ForeignKeySuggestion, DependencySuggestion } from '@/composables'
import * as yaml from 'js-yaml'
import { AgGridVue } from 'ag-grid-vue3'
import type { ColDef } from 'ag-grid-community'
import 'ag-grid-community/styles/ag-grid.css'
import 'ag-grid-community/styles/ag-theme-alpine.css'
import ForeignKeyEditor from './ForeignKeyEditor.vue'
import ValueReferenceChip from './ValueReferenceChip.vue'
import FiltersEditor from './FiltersEditor.vue'
import UnnestEditor from './UnnestEditor.vue'
import AppendEditor from './AppendEditor.vue'
import BranchEditor from './BranchEditor.vue'
import ExtraColumnsEditor from './ExtraColumnsEditor.vue'
import ReplacementsEditor from './ReplacementsEditor.vue'
import SuggestionsPanel from './SuggestionsPanel.vue'
// import EntityPreviewPanel from './EntityPreviewPanel.vue'
import YamlEditor from '../common/YamlEditor.vue'
import SqlEditor from '../common/SqlEditor.vue'
import MaterializeDialog from './MaterializeDialog.vue'
import UnmaterializeDialog from './UnmaterializeDialog.vue'
import type { ValidationContext } from '@/utils/projectYamlValidator'
import type { ValidationEntityFocus } from '@/types'
import { normalizeForeignKeyKeys, type ForeignKeyKeyInput } from './foreignKeyEditorUtils'
import { defineAsyncComponent, nextTick } from 'vue'
import { api } from '@/api'
import { getValueReferenceSuggestions } from '@/utils/valueReferenceColumns'
import type { EntityTypeInfo } from '@/api/data-sources'
import type { TargetModelDirectForeignKeysResponse, TargetModelEntityOption } from '@/api/projects'
import { queryApi } from '@/api/query'
import {
  buildFixedFullColumns,
  applyMaterializationRoundTripToFixedEntity,
  extractMaterializationRoundTripState,
  getExternalValuesUpdateColumns,
  normalizeFixedValuesRowsForForm,
  remapFixedValuesRowsToColumns,
  normalizeEditableFixedColumns,
} from './entityFormMaterialization'
import type { ExtraColumnValue } from './extraColumnsEditorUtils'

const DIALOG_SIZE_STORAGE_KEY = 'shape-shifter:entity-dialog-size:v1'
const DEFAULT_DIALOG_WIDTH = 1100
const DEFAULT_DIALOG_HEIGHT = 820
const MIN_DIALOG_WIDTH = 900
const MIN_DIALOG_HEIGHT = 640
const DIALOG_TOP_OFFSET = 56
const DIALOG_BOTTOM_GAP = 16
const SHOULD_DEBUG_ENTITY_FORM_DIALOG = import.meta.env.DEV && import.meta.env.MODE !== 'test'

function debugEntityForm(...args: unknown[]): void {
  if (SHOULD_DEBUG_ENTITY_FORM_DIALOG) {
    console.debug(...args)
  }
}

function warnEntityForm(...args: unknown[]): void {
  if (SHOULD_DEBUG_ENTITY_FORM_DIALOG) {
    console.warn(...args)
  }
}

// Lazy load FixedValuesGrid to avoid ag-grid loading unless needed
const FixedValuesGrid = defineAsyncComponent(() => import('./FixedValuesGrid.vue'))

interface Props {
  modelValue: boolean
  projectName: string
  entity?: EntityResponse | null
  mode: 'create' | 'edit'
  initialTab?: 'form' | 'yaml'
  initialFocus?: ValidationEntityFocus | null
  /** A change to the entity that is loaded as an unsaved change. Only used in edit mode, when the dialog opens. */
  draft?: EntityDraft | null
}

interface Emits {
  (e: 'update:modelValue', value: boolean): void
  (e: 'saved', entityName: string, mappingPending?: boolean): void
}

// Error type that can be a string, an API error response, or null
type PreviewError =
  | string
  | {
      detail?: {
        message: string
        error_type?: string
        tips?: string[]
      }
      message?: string
    }
  | null

const props = defineProps<Props>()
const emit = defineEmits<Emits>()

const { entities, create, update } = useEntities({
  projectName: props.projectName,
  autoFetch: false,
})

const { getSuggestionsForEntity, loading: suggestionsLoading } = useSuggestions()
const {
  availability: columnAvailability,
  error: columnAvailabilityError,
  refresh: refreshColumnAvailability,
} = useColumnAvailability()
const appSettings = useSettings()
const fkSuggestionsEnabled = computed(() => appSettings.enableFkSuggestions.value)

const { error: showError, warning: showWarning } = useNotification()

const projectStore = useProjectStore()

// Split-pane and preview state
type ViewMode = 'form' | 'both' | 'preview'
type PreviewTargetMode = 'merged' | 'source'
const viewMode = ref<ViewMode>('form')
const autoRefreshEnabled = ref(false)
const previewLimit = ref<number | null>(100)

// Live preview composable (separate from the preview tab)
const {
  previewData: livePreviewData,
  loading: previewLoading,
  error: livePreviewError,
  lastRefresh: livePreviewLastRefresh,
  previewEntity,
  debouncedPreviewEntity,
  clearPreview,
} = useEntityPreview()

const previewLimitOptions = [
  { title: '10 rows', value: 10 },
  { title: '25 rows', value: 25 },
  { title: '50 rows', value: 50 },
  { title: '100 rows', value: 100 },
  { title: '200 rows', value: 200 },
  { title: '500 rows', value: 500 },
  { title: '1,000 rows', value: 1000 },
  { title: 'All rows', value: null },
]

const previewError = ref<PreviewError>(null)

// Form state
const formRef = ref()
const entityNameField = ref()
const formValid = ref(false)
const loading = ref(false)
const error = ref<string | null>(null)
const targetModelEntityOptions = ref<TargetModelEntityOption[]>([])
const targetModelEntitiesLoading = ref(false)
const targetModelEntityOptionsError = ref<string | null>(null)
const selectedTargetEntityName = ref<string | null>(null)
const sourceTypeExplicitlySelected = ref(false)
const targetEntityIdentityBaseline = ref<{ name: string; publicId: string | null } | null>(null)
let targetModelEntityOptionsRequestId = 0
// Read-only direct target-model FK metadata for the current entity name.
const directForeignKeys = ref<TargetModelDirectForeignKeysResponse | null>(null)
const directForeignKeysLoading = ref(false)
const directForeignKeysError = ref<string | null>(null)
let directForeignKeysRequestId = 0
const renameConflictDependents = ref<string[]>([])
const showSaveSuccess = ref(false)
let saveSuccessTimeout: ReturnType<typeof setTimeout> | null = null
const suggestions = ref<any>(null)
const showSuggestions = ref(false)
const yamlContent = ref('')
const yamlError = ref<string | null>(null)
const yamlValid = ref(true)

// Materialization dialogs
const showMaterializeDialog = ref(false)
const showUnmaterializeDialog = ref(false)

// Store complete entity data (including materialized metadata) for UI checks
const currentEntity = ref<EntityResponse | null>(null)

// External values state (for @load: directives)
const loadingExternalValues = ref(false)
const hasExternalValues = ref(false)
const externalValuesError = ref<string | null>(null)
const externalValuesEtag = ref<string | null>(null)
// Preserve non-inline values/materialization metadata so Save round-trips config correctly.
const externalValuesDirective = ref<string | null>(null)
const materializedConfig = ref<Record<string, any> | null>(null)
const initialFormSnapshot = ref<string | null>(null)
const hasPendingChanges = ref(false)
// The grid converts stored values to the column types. It can do so before the form records its unchanged
// state, and then hasPendingChanges does not show that the stored values differ.
const fixedValuesConverted = ref(false)
const hasUnsavedValues = computed(() => hasPendingChanges.value || fixedValuesConverted.value)
const suppressFixedSchemaRemap = ref(false)
// Backend `fixed_schema` metadata loaded for the current fixed entity, if any.
// It is retained for identity/key roles and order provenance, but never used as
// a second ordering rule: the active order always comes from produced columns.
const loadedFixedSchema = ref<FixedSchema | null>(null)
// Set when external values cannot be mapped onto the active full order. Blocks a
// positional save instead of guessing a legacy layout.
const fixedValuesLayoutError = ref<string | null>(null)
// Pending fixed-row mapping sync: rows saved but the mapping sidecar was not written.
const mappingSyncPending = ref<MappingSyncPending | null>(null)
const mappingSyncRetrying = ref(false)
const mappingSyncConflictKeys = ref<string[]>([])

interface FormData {
  name: string
  type: string
  system_id: string // Always "system_id"
  public_id: string // Target system PK name and FK column pattern
  surrogate_id: string // Deprecated - for backward compatibility
  keys: string[]
  columns: string[]
  column_types: Record<string, string>
  values: any[][] // For fixed type entities
  source: string | null
  data_source: string
  query: string
  trim_strings?: boolean
  options: {
    filename: string
    sep: string
    encoding: string
    sheet_name: string
    range: string
    location: 'global' | 'local'
  }
  foreign_keys: any[]
  // Carried verbatim. This dialog does not interpret eligibility or normalize values.
  foreign_key_value_sources: Record<string, unknown>
  depends_on: string[]
  drop_duplicates: {
    enabled: boolean
    columns: string[]
  }
  drop_empty_rows: {
    enabled: boolean
    columns: string[]
  }
  check_functional_dependency: boolean
  advanced: {
    filters?: any[]
    unnest?: any | null
    append?: any[]
    branches?: any[]
    extra_columns?: Record<string, ExtraColumnValue>
    replacements?: Record<string, any>
  }
}

const SUPPORTED_FIXED_COLUMN_TYPES = new Set(['int', 'string', 'float', 'bool', 'date'])

const EXCEL_TYPES = ['xlsx', 'openpyxl']
const FILE_TYPES = ['csv', ...EXCEL_TYPES]

/** The settings that the form reads and writes. All others are saved as they were loaded. */
const FORM_SETTINGS = new Set([
  'name',
  'type',
  'system_id',
  'public_id',
  'surrogate_id',
  'keys',
  'columns',
  'column_types',
  'values',
  'materialized',
  'trim_strings',
  'source',
  'data_source',
  'query',
  'options',
  'foreign_keys',
  'foreign_key_value_sources',
  'depends_on',
  'drop_duplicates',
  'check_functional_dependency',
  'drop_empty_rows',
  'filters',
  'unnest',
  'append',
  'branches',
  'extra_columns',
  'replacements',
])

/** The fields of a link that the form reads and writes. */
const FORM_LINK_FIELDS = new Set([
  'entity',
  'local_keys',
  'remote_keys',
  'how',
  'constraints',
  'extra_columns',
  'drop_remote_id',
])

/** The options that the form reads and writes for a file type. It shows no options for other types. */
const FORM_FILE_OPTIONS = new Set(['filename', 'location', 'sep', 'encoding', 'sheet_name', 'range'])

/** Returns the fields that the form does not know, so that saving does not lose them. */
function pickOtherFields(value: unknown, known: Set<string>): Record<string, unknown> {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) return {}
  return Object.fromEntries(Object.entries(value).filter(([name]) => !known.has(name)))
}

function normalizeFixedColumnTypes(value: unknown, allowedColumns: string[] = []): Record<string, string> {
  if (!value || typeof value !== 'object' || Array.isArray(value)) {
    return {}
  }

  const allowed = new Set(allowedColumns)

  return Object.fromEntries(
    Object.entries(value as Record<string, unknown>)
      .map(([columnName, typeName]) => [columnName, String(typeName).trim().toLowerCase()] as const)
      .filter(([columnName, typeName]) => {
        if (!SUPPORTED_FIXED_COLUMN_TYPES.has(typeName)) {
          return false
        }

        return allowed.size === 0 || allowed.has(columnName)
      })
  )
}

function normalizeChipField(value: unknown): string[] {
  if (Array.isArray(value)) {
    return value
      .map((item) => {
        if (typeof item === 'string') return item.trim()
        if (typeof item === 'object' && item !== null && 'value' in item) {
          const chipValue = (item as { value?: unknown }).value
          return typeof chipValue === 'string' ? chipValue.trim() : String(chipValue ?? '').trim()
        }
        return String(item ?? '').trim()
      })
      .filter((item) => item.length > 0)
  }

  if (typeof value === 'string') {
    const trimmed = value.trim()
    return trimmed.length > 0 ? [trimmed] : []
  }

  return []
}

type RawChipFieldValue = string | string[]

interface RawChipFieldRepresentation {
  value: RawChipFieldValue | undefined
  normalized: string[]
  present: boolean
  restorable: boolean
}

interface RawDropFieldRepresentation {
  value: RawChipFieldValue | boolean | undefined
  enabled: boolean
  columns: string[]
  present: boolean
  restorable: boolean
}

interface RawFieldRepresentations {
  keys: RawChipFieldRepresentation
  columns: RawChipFieldRepresentation
  foreignKeys: Array<{
    localKeys: RawChipFieldRepresentation
    remoteKeys: RawChipFieldRepresentation
  }>
  unnest: {
    idVars: RawChipFieldRepresentation
    valueVars: RawChipFieldRepresentation
  } | null
  dropDuplicates: RawDropFieldRepresentation
  dropEmptyRows: RawDropFieldRepresentation
  append: unknown
  branches: unknown
  otherSettings: Record<string, unknown>
  otherOptions: Record<string, unknown>
}

function normalizeForeignKeyChipField(value: unknown): string[] {
  if (typeof value === 'string') {
    return normalizeForeignKeyKeys(value)
  }
  if (!Array.isArray(value)) {
    return []
  }

  const keyInputs = value.map((item): ForeignKeyKeyInput => {
    if (typeof item === 'string') {
      return item
    }
    if (typeof item === 'object' && item !== null && 'value' in item) {
      const chipValue = (item as { value?: unknown }).value
      return typeof chipValue === 'string' || chipValue === null ? { value: chipValue } : null
    }
    return null
  })

  return normalizeForeignKeyKeys(keyInputs)
}

function copyRawChipFieldValue(value: unknown): RawChipFieldValue | undefined {
  if (typeof value === 'string') {
    return value
  }
  if (Array.isArray(value) && value.every((item) => typeof item === 'string')) {
    return [...value]
  }
  return undefined
}

function captureRawChipField(
  value: unknown,
  present: boolean,
  normalize: (value: unknown) => string[] = normalizeChipField
): RawChipFieldRepresentation {
  const rawValue = copyRawChipFieldValue(value)
  return {
    value: rawValue,
    normalized: normalize(value),
    present,
    restorable: !present || rawValue !== undefined,
  }
}

function captureRawDropField(data: Record<string, unknown>, fieldName: string): RawDropFieldRepresentation {
  const present = Object.prototype.hasOwnProperty.call(data, fieldName)
  const value = data[fieldName]
  const rawChipValue = copyRawChipFieldValue(value)
  const rawValue = typeof value === 'boolean' ? value : rawChipValue

  return {
    value: rawValue,
    enabled: value !== undefined && value !== null,
    columns: normalizeChipField(value),
    present,
    restorable: !present || rawValue !== undefined,
  }
}

function captureRawFieldRepresentations(data: Record<string, unknown>): RawFieldRepresentations {
  const foreignKeys = Array.isArray(data.foreign_keys) ? data.foreign_keys : []
  const unnest =
    typeof data.unnest === 'object' && data.unnest !== null && !Array.isArray(data.unnest)
      ? (data.unnest as Record<string, unknown>)
      : null

  return {
    keys: captureRawChipField(data.keys, Object.prototype.hasOwnProperty.call(data, 'keys')),
    columns: captureRawChipField(data.columns, Object.prototype.hasOwnProperty.call(data, 'columns')),
    foreignKeys: foreignKeys.map((foreignKey) => {
      const foreignKeyData =
        typeof foreignKey === 'object' && foreignKey !== null && !Array.isArray(foreignKey)
          ? (foreignKey as Record<string, unknown>)
          : {}

      return {
        localKeys: captureRawChipField(
          foreignKeyData.local_keys,
          Object.prototype.hasOwnProperty.call(foreignKeyData, 'local_keys'),
          normalizeForeignKeyChipField
        ),
        remoteKeys: captureRawChipField(
          foreignKeyData.remote_keys,
          Object.prototype.hasOwnProperty.call(foreignKeyData, 'remote_keys'),
          normalizeForeignKeyChipField
        ),
      }
    }),
    unnest: unnest
      ? {
          idVars: captureRawChipField(unnest.id_vars, Object.prototype.hasOwnProperty.call(unnest, 'id_vars')),
          valueVars: captureRawChipField(unnest.value_vars, Object.prototype.hasOwnProperty.call(unnest, 'value_vars')),
        }
      : null,
    dropDuplicates: captureRawDropField(data, 'drop_duplicates'),
    dropEmptyRows: captureRawDropField(data, 'drop_empty_rows'),
    append: data.append,
    branches: data.branches,
    otherSettings: pickOtherFields(data, FORM_SETTINGS),
    otherOptions: pickOtherFields(data.options, FILE_TYPES.includes(String(data.type)) ? FORM_FILE_OPTIONS : new Set()),
  }
}

function haveSameStrings(left: string[], right: string[]): boolean {
  return left.length === right.length && left.every((value, index) => value === right[index])
}

function getUnchangedRawChipField(
  value: unknown,
  representation: RawChipFieldRepresentation | undefined,
  normalize: (value: unknown) => string[] = normalizeChipField
): { unchanged: boolean; present: boolean; value?: RawChipFieldValue } {
  if (!representation || !representation.restorable || !haveSameStrings(normalize(value), representation.normalized)) {
    return { unchanged: false, present: false }
  }

  return {
    unchanged: true,
    present: representation.present,
    value: Array.isArray(representation.value) ? [...representation.value] : representation.value,
  }
}

function getUnchangedRawDropField(
  field: FormData['drop_duplicates'],
  representation: RawDropFieldRepresentation | undefined
): { unchanged: boolean; present: boolean; value?: RawDropFieldRepresentation['value'] } {
  if (
    !representation ||
    !representation.restorable ||
    field.enabled !== representation.enabled ||
    !haveSameStrings(normalizeChipField(field.columns), representation.columns)
  ) {
    return { unchanged: false, present: false }
  }

  return {
    unchanged: true,
    present: representation.present,
    value: Array.isArray(representation.value) ? [...representation.value] : representation.value,
  }
}

/**
 * Returns append items or branches as a list. One item can also be written without a list. A directive gives an empty
 * list, because the form cannot show the items that it stands for.
 */
function normalizeItemsForForm(value: unknown): any[] {
  if (Array.isArray(value)) return value
  return typeof value === 'object' && value !== null ? [value] : []
}

/**
 * Returns the append items or branches to save, or undefined when there are none. A directive, or one item without a
 * list, is returned as it was written if the items have not changed in the form.
 */
function restoreItems(items: any[] | undefined, original: unknown): unknown {
  const current = items ?? []
  const isUnchanged =
    !Array.isArray(original) && JSON.stringify(current) === JSON.stringify(normalizeItemsForForm(original))
  if (isUnchanged) return original || undefined
  return current.length > 0 ? current : undefined
}

function normalizeForeignKeysForForm(value: unknown): any[] {
  if (!Array.isArray(value)) {
    return []
  }

  return value.map((foreignKey) => {
    if (typeof foreignKey !== 'object' || foreignKey === null || Array.isArray(foreignKey)) {
      return foreignKey
    }

    const foreignKeyData = foreignKey as Record<string, unknown>
    return {
      ...foreignKeyData,
      local_keys: normalizeForeignKeyChipField(foreignKeyData.local_keys),
      remote_keys: normalizeForeignKeyChipField(foreignKeyData.remote_keys),
    }
  })
}

function normalizeForeignKeyValueSourcesForForm(value: unknown): Record<string, unknown> {
  // Copy the map as-is. Key order and every entry survive; nothing is filtered, renamed, sorted, or coerced.
  if (typeof value !== 'object' || value === null || Array.isArray(value)) {
    return {}
  }

  return { ...(value as Record<string, unknown>) }
}

function normalizeUnnestForForm(value: unknown): unknown | null {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) {
    return value || null
  }

  const unnest = value as Record<string, unknown>
  return {
    ...unnest,
    id_vars: normalizeChipField(unnest.id_vars),
    value_vars: normalizeChipField(unnest.value_vars),
  }
}

const formData = ref<FormData>({
  name: '',
  type: 'entity',
  system_id: 'system_id', // Always "system_id"
  public_id: '', // Required field
  surrogate_id: '', // Deprecated - kept for backward compat
  keys: [],
  columns: [],
  column_types: {},
  values: [],
  source: null,
  data_source: '',
  query: '',
  options: {
    filename: '',
    sep: ',',
    encoding: 'utf-8',
    sheet_name: '',
    range: '',
    location: 'global',
  },
  foreign_keys: [],
  foreign_key_value_sources: {},
  depends_on: [],
  drop_duplicates: {
    enabled: false,
    columns: [],
  },
  drop_empty_rows: {
    enabled: false,
    columns: [],
  },
  check_functional_dependency: false,
  advanced: {
    filters: [],
    unnest: null,
    append: [],
    branches: [],
    extra_columns: undefined,
    replacements: undefined,
  },
})
const rawFieldRepresentations = ref<RawFieldRepresentations | null>(null)

const activeTab = ref('basic')

const isCompactScreen = ref(false)
const dialogSize = ref({ width: DEFAULT_DIALOG_WIDTH, height: DEFAULT_DIALOG_HEIGHT })

const dialogContainerWidth = computed(() => {
  if (isCompactScreen.value) return '98vw'
  return `${dialogSize.value.width}px`
})

const dialogContainerHeight = computed(() => {
  if (isCompactScreen.value) return `calc(100vh - ${DIALOG_TOP_OFFSET + DIALOG_BOTTOM_GAP}px)`
  return `${dialogSize.value.height}px`
})

// Watch for initial tab from entity store overlay
const entityStore = useEntityStore()
const completedCacheEntities = computed<EntityResponse[] | null>(() => {
  if (projectStore.currentProjectName !== props.projectName) {
    return null
  }

  return entityStore.getCompletedEntitiesFor(props.projectName)
})
const referenceSuggestions = computed(() => getValueReferenceSuggestions(completedCacheEntities.value))

function getReferenceAwareItems(ordinaryItems: string[]): string[] {
  return [...new Set([...ordinaryItems, ...referenceSuggestions.value])]
}

watch(
  () => entityStore.overlayInitialTab,
  (tab) => {
    if (tab === 'yaml') {
      activeTab.value = 'yaml'
    } else {
      activeTab.value = 'basic'
    }
  },
  { immediate: true }
)

// Also watch props.initialTab for direct usage
watch(
  () => props.initialTab,
  (tab) => {
    if (tab === 'yaml') {
      activeTab.value = 'yaml'
    } else if (tab === 'form') {
      activeTab.value = 'basic'
    }
  },
  { immediate: true }
)

// A focus request arrives with an explicit edit request. Apply it once per opening
// so a later open without a new request does not show stale guidance.
const activeFocus = ref<ValidationEntityFocus | null>(null)
// The visible produced-columns control. The Columns and Detected Columns rows are
// mutually exclusive, so one ref covers both.
const columnsField = ref<{ focus: () => void } | null>(null)
let appliedFocus: ValidationEntityFocus | null = null

watch(
  () => props.modelValue,
  async (open) => {
    if (!open) {
      activeFocus.value = null
      return
    }

    const focus = props.initialFocus ?? null
    if (focus === null || focus === appliedFocus) {
      activeFocus.value = null
      return
    }

    appliedFocus = focus
    activeFocus.value = focus

    if (focus.field === 'columns') {
      activeTab.value = 'basic'
      await nextTick()
      columnsField.value?.focus()
    }
  },
  { immediate: true }
)

// File handling state
interface FileInfo {
  name: string
  path: string
  location: 'global' | 'local'
  size_bytes: number
  modified_at: string | number
}

const availableProjectFiles = ref<FileInfo[]>([])
const filesLoading = ref(false)
const sheetOptions = ref<string[]>([])
const sheetOptionsLoading = ref(false)
const columnsOptions = ref<string[]>([])
const columnsLoading = ref(false)

function findSelectedFileInfo(filename: string, location?: 'global' | 'local'): FileInfo | undefined {
  return (
    availableProjectFiles.value.find((file) => file.name === filename && file.location === location) ||
    availableProjectFiles.value.find((file) => file.name === filename)
  )
}

// Delimiter options for CSV
const delimiterOptions = [
  { title: 'Comma (,)', value: ',' },
  { title: 'Semicolon (;)', value: ';' },
  { title: 'Tab', value: '\t' },
  { title: 'Pipe (|)', value: '|' },
  { title: 'Space', value: ' ' },
]

// Important: `values` is a positional 2D array, so the grid column order must match the three-tier identity model.
// The fixed grid order is the managed identity columns followed by the produced data columns.
// Business keys never add grid positions.
const fixedValuesColumns = computed(() => {
  return buildFixedFullColumns(formData.value.columns || [], formData.value.public_id)
})

// Can preview only in edit mode
const canPreview = computed(() => {
  return props.mode === 'edit' && formData.value.name
})

const isMergedEntityType = computed(() => formData.value.type === 'merged')

// The source of an entity that is already saved as a derived (entity) type is
// locked so its configured columns are not silently dropped. When the type has
// just been changed to 'entity' from another type (for example merged), the
// field must stay editable so a source can be selected.
const isSourceEntityFieldDisabled = computed(() => {
  if (props.mode !== 'edit') return false
  return currentEntity.value?.entity_data?.type === 'entity'
})

const ALL_BRANCH_PREVIEW_VALUE = '__all__'
const selectedPreviewBranch = ref<string>(ALL_BRANCH_PREVIEW_VALUE)
const previewTargetMode = ref<PreviewTargetMode>('merged')
const selectedPreviewSourceBranch = ref<string | null>(null)

const mergedBranchConfigs = computed(() => {
  if (formData.value.type !== 'merged') {
    return [] as Array<{ name?: string; source?: string; keys?: string[] }>
  }

  return (formData.value.advanced.branches || []).filter(
    (branch): branch is { name?: string; source?: string; keys?: string[] } =>
      typeof branch === 'object' && branch !== null
  )
})

const previewTargetOptions = computed(() => {
  const options = [{ title: 'Merged result', value: 'merged' as PreviewTargetMode }]
  if (mergedBranchConfigs.value.length > 0) {
    options.push({ title: 'Branch source rows', value: 'source' as PreviewTargetMode })
  }
  return options
})

const previewSourceBranchOptions = computed(() => {
  return mergedBranchConfigs.value
    .filter(
      (branch) =>
        typeof branch.name === 'string' &&
        branch.name.length > 0 &&
        typeof branch.source === 'string' &&
        branch.source.length > 0
    )
    .map((branch) => ({
      title: `${branch.name} (${branch.source})`,
      value: branch.name as string,
      source: branch.source as string,
    }))
})

const selectedPreviewSourceBranchOption = computed(() => {
  return previewSourceBranchOptions.value.find((branch) => branch.value === selectedPreviewSourceBranch.value) || null
})

const isPreviewingBranchSource = computed(() => {
  return (
    formData.value.type === 'merged' &&
    previewTargetMode.value === 'source' &&
    !!selectedPreviewSourceBranchOption.value
  )
})

const mergedPreviewBranchColumn = computed(() => {
  if (
    isPreviewingBranchSource.value ||
    formData.value.type !== 'merged' ||
    !formData.value.name ||
    !livePreviewData.value?.columns
  ) {
    return null
  }

  const candidate = `${formData.value.name}_branch`
  return livePreviewData.value.columns.some((column) => column.name === candidate) ? candidate : null
})

const mergedPreviewFkColumns = computed(() => {
  if (formData.value.type !== 'merged') return []

  const visibleColumns = new Set(livePreviewData.value?.columns.map((column) => column.name) || [])

  return (formData.value.advanced.branches || [])
    .map((branch: any) => {
      const source = branch?.source
      if (!source) return null
      return sourceEntityPublicIdMap.value[source] || `${source}_id`
    })
    .filter((columnName): columnName is string => {
      if (typeof columnName !== 'string' || columnName.length === 0) {
        return false
      }
      return visibleColumns.has(columnName)
    })
})

const mergedPreviewColumnCoverage = computed<Record<string, { presentIn: string[]; absentIn: string[] }>>(() => {
  if (
    isPreviewingBranchSource.value ||
    formData.value.type !== 'merged' ||
    !mergedPreviewBranchColumn.value ||
    !livePreviewData.value?.columns
  ) {
    return {}
  }

  const rows = livePreviewData.value.rows || []
  const branchColumn = mergedPreviewBranchColumn.value
  const branchNames = Array.from(
    new Set(
      rows
        .map((row) => row[branchColumn])
        .filter((value): value is string => typeof value === 'string' && value.length > 0)
    )
  )

  if (branchNames.length === 0) {
    return {}
  }

  const hasValue = (value: unknown): boolean =>
    value !== null && value !== undefined && !(typeof value === 'string' && value.length === 0)

  return Object.fromEntries(
    livePreviewData.value.columns.map((column) => {
      const presentIn = branchNames.filter((branch) =>
        rows.some((row) => row[branchColumn] === branch && hasValue(row[column.name]))
      )
      const absentIn = branchNames.filter((branch) => !presentIn.includes(branch))
      return [column.name, { presentIn, absentIn }]
    })
  )
})

function describeMergedPreviewColumn(columnName: string): string | undefined {
  const coverage = mergedPreviewColumnCoverage.value[columnName]
  if (!coverage || coverage.presentIn.length === 0) {
    return undefined
  }

  if (coverage.absentIn.length === 0) {
    return coverage.presentIn.length > 1
      ? `Present in all visible branches: ${coverage.presentIn.join(', ')}`
      : `Present in visible branch: ${coverage.presentIn[0]}`
  }

  return `Present in: ${coverage.presentIn.join(', ')}. Null-filled for: ${coverage.absentIn.join(', ')}`
}

function isMergedPreviewNullFillCell(
  columnName: string | undefined,
  row: Record<string, unknown> | undefined
): boolean {
  if (!columnName || !row || !mergedPreviewBranchColumn.value) {
    return false
  }

  const branch = row[mergedPreviewBranchColumn.value]
  if (typeof branch !== 'string' || branch.length === 0) {
    return false
  }

  const coverage = mergedPreviewColumnCoverage.value[columnName]
  if (!coverage || !coverage.absentIn.includes(branch)) {
    return false
  }

  const value = row[columnName]
  return value === null || value === undefined || (typeof value === 'string' && value.length === 0)
}

const mergedPreviewHasBranchFilter = computed(() => {
  return (
    previewTargetMode.value === 'merged' &&
    Boolean(mergedPreviewBranchColumn.value && livePreviewData.value?.rows?.length)
  )
})

const previewBranchOptions = computed(() => {
  if (!mergedPreviewHasBranchFilter.value || !mergedPreviewBranchColumn.value) {
    return []
  }

  const branchValues = Array.from(
    new Set(
      (livePreviewData.value?.rows || [])
        .map((row) => row[mergedPreviewBranchColumn.value!])
        .filter((value): value is string => typeof value === 'string' && value.length > 0)
    )
  ).sort()

  return [
    { title: 'All branches', value: ALL_BRANCH_PREVIEW_VALUE },
    ...branchValues.map((branch) => ({ title: branch, value: branch })),
  ]
})

// Ag-grid project for preview
const previewColumnDefs = computed<ColDef[]>(() => {
  if (!livePreviewData.value?.columns) return []

  return livePreviewData.value.columns.map((col) => ({
    field: col.name,
    headerName: col.name,
    sortable: true,
    filter: true,
    resizable: true,
    minWidth: 40,
    flex: 1,
    headerClass: [
      col.name === mergedPreviewBranchColumn.value ? 'merged-preview-branch-header' : '',
      mergedPreviewFkColumns.value.includes(col.name) ? 'merged-preview-fk-header' : '',
      mergedPreviewColumnCoverage.value[col.name]?.absentIn.length ? 'merged-preview-partial-header' : '',
    ].filter(Boolean),
    headerTooltip:
      [
        col.name === mergedPreviewBranchColumn.value ? 'Auto-generated branch discriminator for merged entities' : '',
        mergedPreviewFkColumns.value.includes(col.name)
          ? 'Sparse lineage foreign key back to the source branch row'
          : '',
        describeMergedPreviewColumn(col.name) || '',
      ]
        .filter(Boolean)
        .join(' | ') || undefined,
    cellClass: [
      col.is_key ? 'key-column' : '',
      col.name === mergedPreviewBranchColumn.value ? 'merged-preview-branch-cell' : '',
      mergedPreviewFkColumns.value.includes(col.name) ? 'merged-preview-fk-cell' : '',
    ]
      .filter(Boolean)
      .join(' '),
    cellClassRules: {
      'merged-preview-null-fill-cell': (params: any) => isMergedPreviewNullFillCell(col.name, params.data),
    },
    headerComponent: undefined,
    headerComponentParams: {
      columnInfo: col,
    },
  }))
})

const previewRowData = computed(() => {
  const rows = livePreviewData.value?.rows || []

  if (!mergedPreviewHasBranchFilter.value || selectedPreviewBranch.value === ALL_BRANCH_PREVIEW_VALUE) {
    return rows
  }

  if (!mergedPreviewBranchColumn.value) {
    return rows
  }

  return rows.filter((row) => row[mergedPreviewBranchColumn.value!] === selectedPreviewBranch.value)
})

const previewDefaultColDef: ColDef = {
  sortable: true,
  filter: true,
  resizable: true,
  minWidth: 40,
}

// Split-pane functions
function toggleSplitView() {
  // Cycle through: form -> both -> preview -> form
  if (viewMode.value === 'form') {
    viewMode.value = 'both'
  } else if (viewMode.value === 'both') {
    viewMode.value = 'preview'
  } else {
    viewMode.value = 'form'
  }

  if (viewMode.value !== 'form' && canPreview.value) {
    refreshPreview()
  }
}

function getDialogSizeBounds() {
  const maxWidth = Math.max(MIN_DIALOG_WIDTH, Math.floor(window.innerWidth * 0.98))
  const maxHeight = Math.max(1, Math.floor(window.innerHeight - DIALOG_TOP_OFFSET - DIALOG_BOTTOM_GAP))
  return { maxWidth, maxHeight }
}

function clampDialogSize(width: number, height: number) {
  const { maxWidth, maxHeight } = getDialogSizeBounds()
  const minHeight = Math.min(MIN_DIALOG_HEIGHT, maxHeight)

  return {
    width: Math.min(Math.max(Math.round(width), MIN_DIALOG_WIDTH), maxWidth),
    height: Math.min(Math.max(Math.round(height), minHeight), maxHeight),
  }
}

function persistDialogSize() {
  if (isCompactScreen.value) return

  try {
    localStorage.setItem(DIALOG_SIZE_STORAGE_KEY, JSON.stringify(dialogSize.value))
  } catch {
    // Ignore storage failures (private mode, quota, etc.).
  }
}

function loadDialogSize() {
  try {
    const stored = localStorage.getItem(DIALOG_SIZE_STORAGE_KEY)
    if (!stored) {
      dialogSize.value = clampDialogSize(DEFAULT_DIALOG_WIDTH, DEFAULT_DIALOG_HEIGHT)
      return
    }

    const parsed = JSON.parse(stored) as { width?: number; height?: number }
    const width = typeof parsed.width === 'number' ? parsed.width : DEFAULT_DIALOG_WIDTH
    const height = typeof parsed.height === 'number' ? parsed.height : DEFAULT_DIALOG_HEIGHT
    dialogSize.value = clampDialogSize(width, height)
  } catch {
    dialogSize.value = clampDialogSize(DEFAULT_DIALOG_WIDTH, DEFAULT_DIALOG_HEIGHT)
  }
}

function updateResponsiveDialogMode() {
  isCompactScreen.value = window.innerWidth < 1024

  if (!isCompactScreen.value) {
    dialogSize.value = clampDialogSize(dialogSize.value.width, dialogSize.value.height)
  }
}

function startDialogResize(event: MouseEvent) {
  if (isCompactScreen.value) return

  event.preventDefault()

  const startX = event.clientX
  const startY = event.clientY
  const startWidth = dialogSize.value.width
  const startHeight = dialogSize.value.height

  const onMouseMove = (moveEvent: MouseEvent) => {
    const nextWidth = startWidth + (moveEvent.clientX - startX)
    const nextHeight = startHeight + (moveEvent.clientY - startY)
    dialogSize.value = clampDialogSize(nextWidth, nextHeight)
  }

  const onMouseUp = () => {
    document.body.classList.remove('entity-dialog-resizing')
    window.removeEventListener('mousemove', onMouseMove)
    window.removeEventListener('mouseup', onMouseUp)
    persistDialogSize()
  }

  document.body.classList.add('entity-dialog-resizing')
  window.addEventListener('mousemove', onMouseMove)
  window.addEventListener('mouseup', onMouseUp)
}

interface BuildEntityConfigOptions {
  includeDerivedSqlColumns?: boolean
}

function getSqlColumnsForPersistence(includeDerivedSqlColumns = false): string[] {
  const configuredColumns = normalizeChipField(formData.value.columns)

  if (configuredColumns.length > 0 || !includeDerivedSqlColumns) {
    return configuredColumns
  }

  return [...columnsOptions.value]
}

function syncDetectedSqlColumnsToFormData() {
  if (formData.value.type !== 'sql' || formData.value.columns.length > 0 || columnsOptions.value.length === 0) {
    return
  }

  formData.value.columns = [...columnsOptions.value]
}

function buildEntityConfigFromFormData(options: BuildEntityConfigOptions = {}): Record<string, unknown> {
  /**
   * Convert form data to entity config format.
   * Shared by both handleSubmit and refreshPreview to ensure consistency.
   */
  const { includeDerivedSqlColumns = false } = options

  /**
   * Serialize a keys/columns array back to YAML form.
   * A single @value: directive element is written as a scalar string for cleaner YAML.
   * Mixed arrays (directives + regular columns) are preserved as lists.
   */
  function serializeKeysField(keys: string[]): string | string[] {
    const first = keys[0]
    if (keys.length === 1 && first !== undefined && first.trim().startsWith('@value:')) {
      return first.trim()
    }
    return keys
  }

  const effectiveColumns =
    formData.value.type === 'sql' ? getSqlColumnsForPersistence(includeDerivedSqlColumns) : formData.value.columns
  const rawRepresentations = rawFieldRepresentations.value
  const unchangedKeys = getUnchangedRawChipField(formData.value.keys, rawRepresentations?.keys)
  const unchangedColumns = getUnchangedRawChipField(effectiveColumns, rawRepresentations?.columns)

  const entityData: Record<string, unknown> = {
    type: formData.value.type,
    keys:
      unchangedKeys.unchanged && unchangedKeys.present && unchangedKeys.value !== undefined
        ? unchangedKeys.value
        : serializeKeysField(formData.value.keys),
    // For fixed entities, persist the produced data columns (managed identity
    // fields stay implicit). The positional grid/values order adds identity back.
    columns:
      formData.value.type === 'fixed'
        ? normalizeEditableFixedColumns(fixedValuesColumns.value, formData.value.public_id)
        : unchangedColumns.unchanged && unchangedColumns.present && unchangedColumns.value !== undefined
          ? unchangedColumns.value
          : serializeKeysField(effectiveColumns),
  }

  if (typeof formData.value.trim_strings === 'boolean') {
    entityData.trim_strings = formData.value.trim_strings
  }

  // Always include public_id (even if null) to prevent field from being omitted
  entityData.public_id = formData.value.public_id || null

  if (formData.value.surrogate_id) {
    entityData.surrogate_id = formData.value.surrogate_id
  }

  // Always include values field for fixed type (required by backend validation)
  if (formData.value.type === 'fixed') {
    const normalizedColumnTypes = normalizeFixedColumnTypes(formData.value.column_types, fixedValuesColumns.value)
    if (Object.keys(normalizedColumnTypes).length > 0) {
      entityData.column_types = normalizedColumnTypes
    }

    applyMaterializationRoundTripToFixedEntity(
      entityData,
      formData.value.values || [],
      externalValuesDirective.value,
      materializedConfig.value
    )
  }

  if (formData.value.source) {
    entityData.source = formData.value.source
  }

  if (formData.value.type === 'sql') {
    entityData.data_source = formData.value.data_source
    entityData.query = formData.value.query
  }

  const otherOptions = rawRepresentations?.otherOptions ?? {}
  if (Object.keys(otherOptions).length > 0) {
    entityData.options = { ...otherOptions }
  }

  // Include file options for CSV and Excel types
  if (isFileType.value && formData.value.options.filename) {
    const options: Record<string, unknown> = {
      filename: formData.value.options.filename,
    }

    // Preserve file location from the form, but refresh it from the file list when available.
    const selectedFile = findSelectedFileInfo(formData.value.options.filename, formData.value.options.location)
    if (selectedFile) {
      options.location = selectedFile.location
    } else {
      options.location = formData.value.options.location || 'global'
    }

    if (formData.value.type === 'csv') {
      if (formData.value.options.sep) {
        options.sep = formData.value.options.sep
      }
      if (formData.value.options.encoding) {
        options.encoding = formData.value.options.encoding
      }
    } else if (isExcelType.value) {
      if (formData.value.options.sheet_name) {
        options.sheet_name = formData.value.options.sheet_name
      }
      if (formData.value.options.range) {
        options.range = formData.value.options.range
      }
    }

    entityData.options = { ...options, ...otherOptions }
  }

  // Include foreign keys if any
  if (formData.value.foreign_keys.length > 0) {
    // Transform foreign keys: extract column values and preserve all FK settings.
    entityData.foreign_keys = formData.value.foreign_keys.map((fk: any, index: number) => {
      // Normalize FK keys arrays, then apply the same scalar-directive rule as serializeKeysField
      const normalizeFkKeys = (keys: any): string | string[] => {
        if (typeof keys === 'string' && keys.trim().startsWith('@value:')) {
          // Scalar directive string — serialize as-is
          return keys.trim()
        }
        const arr: string[] = Array.isArray(keys)
          ? keys.map((col: any) => (typeof col === 'string' ? col : col.value))
          : []
        // Single @value: element — collapse to scalar for cleaner YAML
        const firstArr = arr[0]
        if (arr.length === 1 && firstArr !== undefined && firstArr.trim().startsWith('@value:')) {
          return firstArr.trim()
        }
        return arr
      }

      const originalFields = rawRepresentations?.foreignKeys[index]
      const unchangedLocalKeys = getUnchangedRawChipField(
        fk.local_keys,
        originalFields?.localKeys,
        normalizeForeignKeyChipField
      )
      const unchangedRemoteKeys = getUnchangedRawChipField(
        fk.remote_keys,
        originalFields?.remoteKeys,
        normalizeForeignKeyChipField
      )
      const transformedFk: Record<string, unknown> = {
        entity: fk.entity,
        local_keys:
          unchangedLocalKeys.unchanged && unchangedLocalKeys.present && unchangedLocalKeys.value !== undefined
            ? unchangedLocalKeys.value
            : normalizeFkKeys(fk.local_keys),
        remote_keys:
          unchangedRemoteKeys.unchanged && unchangedRemoteKeys.present && unchangedRemoteKeys.value !== undefined
            ? unchangedRemoteKeys.value
            : normalizeFkKeys(fk.remote_keys),
      }

      if (fk.how) {
        transformedFk.how = fk.how
      }

      if (fk.constraints && typeof fk.constraints === 'object') {
        transformedFk.constraints = { ...fk.constraints }
      }

      if (fk.extra_columns !== undefined) {
        transformedFk.extra_columns = fk.extra_columns
      }

      if (typeof fk.drop_remote_id === 'boolean') {
        transformedFk.drop_remote_id = fk.drop_remote_id
      }

      return { ...transformedFk, ...pickOtherFields(fk, FORM_LINK_FIELDS) }
    })
  }

  // Direct target-ID declarations are emitted verbatim and never become project FK links.
  if (Object.keys(formData.value.foreign_key_value_sources).length > 0) {
    entityData.foreign_key_value_sources = { ...formData.value.foreign_key_value_sources }
  }

  // Include depends_on if specified
  if (formData.value.depends_on.length > 0) {
    entityData.depends_on = formData.value.depends_on
  }

  const unchangedDropDuplicates = getUnchangedRawDropField(
    formData.value.drop_duplicates,
    rawRepresentations?.dropDuplicates
  )
  if (unchangedDropDuplicates.unchanged) {
    if (unchangedDropDuplicates.present) {
      entityData.drop_duplicates = unchangedDropDuplicates.value
    }
  } else if (formData.value.drop_duplicates.enabled) {
    if (formData.value.drop_duplicates.columns.length > 0) {
      entityData.drop_duplicates = formData.value.drop_duplicates.columns
    } else {
      entityData.drop_duplicates = true
    }
  }
  if (formData.value.drop_duplicates.enabled) {
    // Backend defaults missing check_functional_dependency to true.
    // Persist explicit value so unchecked state is respected.
    entityData.check_functional_dependency = formData.value.check_functional_dependency
  }

  const unchangedDropEmptyRows = getUnchangedRawDropField(
    formData.value.drop_empty_rows,
    rawRepresentations?.dropEmptyRows
  )
  if (unchangedDropEmptyRows.unchanged) {
    if (unchangedDropEmptyRows.present) {
      entityData.drop_empty_rows = unchangedDropEmptyRows.value
    }
  } else if (formData.value.drop_empty_rows.enabled) {
    if (formData.value.drop_empty_rows.columns.length > 0) {
      entityData.drop_empty_rows = formData.value.drop_empty_rows.columns
    } else {
      entityData.drop_empty_rows = true
    }
  }

  // Include advanced configuration
  if (formData.value.advanced.filters?.length) {
    entityData.filters = formData.value.advanced.filters
  }
  if (formData.value.advanced.unnest) {
    const unnest = { ...formData.value.advanced.unnest }
    const originalUnnest = rawRepresentations?.unnest
    const unchangedIdVars = getUnchangedRawChipField(unnest.id_vars, originalUnnest?.idVars)
    const unchangedValueVars = getUnchangedRawChipField(unnest.value_vars, originalUnnest?.valueVars)

    if (unchangedIdVars.unchanged) {
      if (!unchangedIdVars.present) {
        delete unnest.id_vars
      } else if (unchangedIdVars.value !== undefined) {
        unnest.id_vars = unchangedIdVars.value
      }
    } else {
      unnest.id_vars = normalizeChipField(unnest.id_vars)
    }

    if (unchangedValueVars.unchanged) {
      if (!unchangedValueVars.present) {
        delete unnest.value_vars
      } else if (unchangedValueVars.value !== undefined) {
        unnest.value_vars = unchangedValueVars.value
      }
    } else {
      unnest.value_vars = normalizeChipField(unnest.value_vars)
    }

    entityData.unnest = unnest
  }
  const append = restoreItems(formData.value.advanced.append, rawRepresentations?.append)
  if (formData.value.type !== 'merged' && append) {
    entityData.append = append
  }
  const branches = restoreItems(formData.value.advanced.branches, rawRepresentations?.branches)
  if (formData.value.type === 'merged' && branches) {
    entityData.branches = branches
  }
  if (formData.value.advanced.extra_columns) {
    entityData.extra_columns = formData.value.advanced.extra_columns
  }

  if (formData.value.advanced.replacements) {
    entityData.replacements = formData.value.advanced.replacements
  }

  return { ...entityData, ...rawRepresentations?.otherSettings }
}

async function refreshPreview() {
  if (!canPreview.value) return

  previewError.value = null

  if (isPreviewingBranchSource.value && selectedPreviewSourceBranchOption.value) {
    await previewEntity(props.projectName, selectedPreviewSourceBranchOption.value.source, previewLimit.value)

    if (livePreviewError.value) {
      previewError.value = livePreviewError.value
    }
    return
  }

  // Convert form data to entity config format (same as handleSubmit)
  const entityConfig = buildEntityConfigFromFormData({ includeDerivedSqlColumns: true })

  // Pass converted entity config to preview unsaved changes
  await previewEntity(props.projectName, formData.value.name, previewLimit.value, entityConfig)

  if (livePreviewError.value) {
    previewError.value = livePreviewError.value
  }
}

function formatRefreshTime(date: Date): string {
  const seconds = Math.floor((new Date().getTime() - date.getTime()) / 1000)
  if (seconds < 60) return `${seconds}s ago`
  const minutes = Math.floor(seconds / 60)
  if (minutes < 60) return `${minutes}m ago`
  return date.toLocaleTimeString()
}

// Fetch project files based on entity type
async function fetchProjectFiles() {
  if (!isFileType.value) {
    availableProjectFiles.value = []
    return
  }

  filesLoading.value = true
  try {
    const extensions = getFileExtensions()
    // Build query params - backend expects 'ext' parameter for each extension
    const queryParams = extensions.map((ext) => `ext=${ext}`).join('&')

    // Include project-specific files if we have a current project
    let url = `/api/v1/data-sources/files?${queryParams}`
    if (projectStore.currentProjectName) {
      url += `&project_name=${encodeURIComponent(projectStore.currentProjectName)}`
    }

    const response = await fetch(url)
    if (response.ok) {
      const files: FileInfo[] = await response.json()
      availableProjectFiles.value = files
    }
  } catch (err: any) {
    console.error('Failed to fetch project files:', err)
    const message = err.message || 'Unknown error'
    showError(`Failed to load available files: ${message}`)
  } finally {
    filesLoading.value = false
  }
}

async function fetchSheetOptions() {
  sheetOptionsLoading.value = true
  sheetOptions.value = []
  columnsOptions.value = []

  const filename = formData.value.options.filename
  if (!isExcelType.value || !filename) {
    sheetOptionsLoading.value = false
    return
  }

  try {
    const fileInfo = findSelectedFileInfo(filename, formData.value.options.location)
    const location = fileInfo?.location || formData.value.options.location || 'global'

    const meta = await api.excelMetadata.fetch(
      filename,
      location,
      undefined,
      undefined,
      location === 'local' ? props.projectName : undefined
    )
    sheetOptions.value = meta.sheets || []

    if (!formData.value.options.sheet_name && sheetOptions.value.length > 0) {
      formData.value.options.sheet_name = sheetOptions.value[0] || ''
    }

    if (formData.value.options.sheet_name) {
      await fetchColumns()
    }
  } catch (err: any) {
    console.error('Failed to fetch sheet names', err)
    const message = err.response?.data?.detail || err.message || 'Unknown error'
    showError(`Failed to load Excel metadata: ${message}`)
  } finally {
    sheetOptionsLoading.value = false
  }
}

// Loads the sheet's column names as suggestions. Fills the Columns field only when it is
// empty, so opening a saved entity keeps its stored column selection. Picking another
// sheet or file clears the field first (handleSheetSelection, handleExcelFileSelection).
async function fetchColumns() {
  columnsLoading.value = true
  columnsOptions.value = []

  const filename = formData.value.options.filename
  const sheet = formData.value.options.sheet_name
  const range = formData.value.options.range
  if (!isExcelType.value || !filename || !sheet) {
    columnsLoading.value = false
    return
  }

  try {
    const fileInfo = findSelectedFileInfo(filename, formData.value.options.location)
    const location = fileInfo?.location || formData.value.options.location || 'global'

    const meta = await api.excelMetadata.fetch(
      filename,
      location,
      sheet,
      range,
      location === 'local' ? props.projectName : undefined
    )
    columnsOptions.value = meta.columns || []
    if (columnsOptions.value.length > 0 && (formData.value.columns || []).length === 0) {
      formData.value.columns = [...columnsOptions.value]
    }
  } catch (err: any) {
    console.error('Failed to fetch columns', err)
    const message = err.response?.data?.detail || err.message || 'Unknown error'
    showError(`Failed to load Excel columns: ${message}`)
  } finally {
    columnsLoading.value = false
  }
}

function handleExcelFileSelection() {
  if (isExcelType.value) {
    formData.value.columns = []
  }
}

async function handleSheetSelection() {
  columnsOptions.value = []
  formData.value.columns = []
  await fetchColumns()
}

function getColumnsFromEntity(entityName: string | null): string[] {
  if (!entityName) return []
  const sourceEntity = entities.value.find((e) => e.name === entityName)
  if (!sourceEntity) return []

  const sourceColumns = Array.isArray((sourceEntity as any)?.entity_data?.columns)
    ? (sourceEntity as any).entity_data.columns
    : []
  const sourceKeys = Array.isArray((sourceEntity as any)?.entity_data?.keys)
    ? (sourceEntity as any).entity_data.keys
    : []
  const sourcePublicId =
    typeof (sourceEntity as any)?.entity_data?.public_id === 'string'
      ? (sourceEntity as any).entity_data.public_id.trim()
      : ''

  const combined = Array.from(
    new Set([
      ...sourceKeys,
      ...sourceColumns,
      ...(sourcePublicId && sourcePublicId !== formData.value.public_id ? [sourcePublicId] : []),
    ])
  )
  return combined.filter((c) => c !== 'system_id')
}

function hydrateColumnsFromSource() {
  if (formData.value.type !== 'entity') return
  const colsFromSource = getColumnsFromEntity(formData.value.source)
  const existing = formData.value.columns || []
  // Ensure saved selections stay visible even if source metadata is not yet available
  columnsOptions.value = Array.from(new Set([...existing, ...colsFromSource]))
  debugEntityForm('[EntityFormDialog] Hydrated columns from source:', {
    source: formData.value.source,
    colsFromSource,
    existing,
    columnsOptions: columnsOptions.value,
  })
}

async function fetchSqlColumns() {
  columnsLoading.value = true
  columnsOptions.value = []

  const dataSource = formData.value.data_source
  const query = formData.value.query

  if (formData.value.type !== 'sql' || !dataSource || !query) {
    columnsLoading.value = false
    return
  }

  try {
    const columns = await queryApi.introspectQueryColumns(dataSource, query, props.projectName)
    columnsOptions.value = columns
  } catch (err: any) {
    console.error('Failed to introspect SQL query columns', err)
    const message = err.response?.data?.detail || err.message || 'Unknown error'
    showError(`Failed to introspect SQL columns: ${message}`)
    columnsOptions.value = []
  } finally {
    columnsLoading.value = false
  }
}

function getFileExtensions(): string[] {
  if (formData.value.type === 'csv') return ['csv']
  if (formData.value.type === 'xlsx') return ['xlsx', 'xls']
  if (formData.value.type === 'openpyxl') return ['xlsx']
  return []
}

// Watch for changes and auto-refresh if enabled
watch(
  formData,
  () => {
    if (autoRefreshEnabled.value && viewMode.value !== 'form' && canPreview.value) {
      if (isPreviewingBranchSource.value && selectedPreviewSourceBranchOption.value) {
        debouncedPreviewEntity(props.projectName, selectedPreviewSourceBranchOption.value.source, 100)
      } else {
        // Convert form data to entity config before previewing
        const entityConfig = buildEntityConfigFromFormData({ includeDerivedSqlColumns: true })
        debouncedPreviewEntity(props.projectName, formData.value.name, 100, entityConfig)
      }
    }
  },
  { deep: true }
)

watch([mergedPreviewBranchColumn, () => formData.value.name], () => {
  selectedPreviewBranch.value = ALL_BRANCH_PREVIEW_VALUE
})

watch(
  previewSourceBranchOptions,
  (options) => {
    if (options.length === 0) {
      previewTargetMode.value = 'merged'
      selectedPreviewSourceBranch.value = null
      return
    }

    if (
      !selectedPreviewSourceBranch.value ||
      !options.some((option) => option.value === selectedPreviewSourceBranch.value)
    ) {
      selectedPreviewSourceBranch.value = options[0]?.value || null
    }
  },
  { immediate: true }
)

// Watch for source entity changes (entity type) to hydrate columns
watch(
  () => formData.value.source,
  (newSource, oldSource) => {
    if (formData.value.type !== 'entity') return

    if (newSource && newSource !== oldSource) {
      // Only clear selections when the user actually changes the source
      if (oldSource !== undefined && oldSource !== null) {
        formData.value.columns = []
      }
      hydrateColumnsFromSource()
    }

    // Avoid clearing during initial hydration (oldSource undefined)
    if (!newSource && oldSource !== undefined) {
      columnsOptions.value = []
      formData.value.columns = []
    }
  },
  { immediate: true }
)

// Watch for Excel filename changes to refresh sheet list
watch(
  () => formData.value.options.filename,
  async (newFilename, oldFilename) => {
    if (!isExcelType.value) return

    if (newFilename && newFilename !== oldFilename) {
      // Only clear sheet_name if it's not already set (initial hydration case)
      // If sheet_name is already set, preserve it and just refresh metadata
      if (!formData.value.options.sheet_name) {
        columnsOptions.value = []
      }
      await fetchSheetOptions()
    }

    if (!newFilename) {
      sheetOptions.value = []
      columnsOptions.value = []
    }
  }
)

// Watch for sheet selection to load columns
watch(
  () => formData.value.options.sheet_name,
  async (newSheet, oldSheet) => {
    if (!isExcelType.value) return

    // Fetch columns on sheet change, but preserve columns list during initial hydration
    // (oldSheet === undefined means watcher fired for the first time during load)
    if (newSheet && newSheet !== oldSheet && oldSheet !== undefined) {
      columnsOptions.value = []
      await fetchColumns()
    } else if (newSheet && oldSheet === undefined) {
      // Initial hydration: fetch columns without clearing
      await fetchColumns()
    }

    if (!newSheet) {
      columnsOptions.value = []
    }
  }
)

// Watch for formData changes to trigger validation (handles FK editor changes)
watch(
  formData,
  () => {
    // Trigger form validation when any formData changes
    // This ensures the save button is enabled when FKs or other non-form fields change
    nextTick(async () => {
      const result = await formRef.value?.validate()
      // Explicitly update formValid to enable save button for changes outside v-form
      if (result?.valid) {
        formValid.value = true
      }
    })
  },
  { deep: true }
)

// Watch for entity type changes to fetch appropriate files
watch(
  () => formData.value.type,
  async (newType, oldType) => {
    // Clear data source and query when switching away from SQL
    if (newType !== 'sql') {
      formData.value.data_source = ''
      formData.value.query = ''
    }

    // Clear source when switching away from entity
    if (newType !== 'entity') {
      formData.value.source = null
    }

    // Clear or initialize options based on type
    if (!isFileType.value) {
      formData.value.options = {
        filename: '',
        sep: ',',
        encoding: 'utf-8',
        sheet_name: '',
        range: '',
        location: 'global',
      }
    }

    // Fetch files when switching to a file type
    const wasFileType = oldType && FILE_TYPES.includes(oldType)
    if (isFileType.value && !wasFileType) {
      await fetchProjectFiles()
    }

    // Hydrate columns from source entity when switching to entity type
    if (newType === 'entity') {
      hydrateColumnsFromSource()
    }

    if (newType === 'merged') {
      activeTab.value = 'branches'
    } else if (oldType === 'merged' && activeTab.value === 'branches') {
      activeTab.value = 'basic'
    }

    if (isExcelType.value && formData.value.options.filename) {
      await fetchSheetOptions()
    } else {
      sheetOptions.value = []
      columnsOptions.value = []
    }
  }
)

// Watch for SQL entity data_source or query changes to fetch columns
watch(
  () => [formData.value.data_source, formData.value.query] as const,
  async ([newDataSource, newQuery], [oldDataSource, oldQuery]) => {
    if (formData.value.type !== 'sql') return

    // Only fetch if both data_source and query are set, and at least one changed
    if (newDataSource && newQuery && (newDataSource !== oldDataSource || newQuery !== oldQuery)) {
      // Debounce query changes to avoid excessive API calls while typing
      if (newQuery !== oldQuery) {
        // Wait a bit after query stops changing
        await new Promise((resolve) => setTimeout(resolve, 500))
        // Check if query is still the same (not changed during timeout)
        if (formData.value.query === newQuery) {
          await fetchSqlColumns()
        }
      } else {
        // Data source changed, fetch immediately
        await fetchSqlColumns()
      }
    }

    // Clear columns when data_source or query is cleared
    if (!newDataSource || !newQuery) {
      columnsOptions.value = []
    }
  },
  { deep: true }
)

// Watch columns to automatically remove forbidden identity columns for fixed entities.
// Business keys are advisory and must not be added or removed by column edits.
watch(
  () => formData.value.columns,
  (newColumns) => {
    if (formData.value.type === 'fixed' && Array.isArray(newColumns)) {
      const publicId = formData.value.public_id
      const forbidden = new Set(['system_id'])
      if (publicId) forbidden.add(publicId)

      const filtered = newColumns.filter((col) => !forbidden.has(col))
      if (filtered.length !== newColumns.length) {
        // Auto-remove forbidden identity columns
        formData.value.columns = filtered
      }
    }
  },
  { deep: true }
)

watch(
  () => fixedValuesColumns.value,
  (newColumns, oldColumns) => {
    if (suppressFixedSchemaRemap.value || formData.value.type !== 'fixed') {
      return
    }

    const normalizedColumnTypes = normalizeFixedColumnTypes(formData.value.column_types, newColumns)
    if (JSON.stringify(normalizedColumnTypes) !== JSON.stringify(formData.value.column_types)) {
      formData.value.column_types = normalizedColumnTypes
    }

    if (!Array.isArray(formData.value.values) || oldColumns.length === 0) {
      return
    }

    const remappedRows = remapFixedValuesRowsToColumns(formData.value.values, oldColumns, newColumns)
    if (JSON.stringify(remappedRows) !== JSON.stringify(formData.value.values)) {
      formData.value.values = remappedRows
    }
  },
  { deep: true }
)

// Watch public_id changes to remove it from columns if it was added
watch(
  () => formData.value.public_id,
  (newPublicId, oldPublicId) => {
    if (formData.value.type === 'fixed' && Array.isArray(formData.value.columns)) {
      // Remove old public_id if it was in columns (shouldn't be, but defensive)
      if (oldPublicId) {
        formData.value.columns = formData.value.columns.filter((col) => col !== oldPublicId)
      }
      // Remove new public_id if somehow added to columns
      if (newPublicId) {
        formData.value.columns = formData.value.columns.filter((col) => col !== newPublicId)
      }
    }
  }
)

// Keyboard shortcut for split view toggle (Ctrl+Shift+P)
function handleKeyPress(e: KeyboardEvent) {
  if (e.ctrlKey && e.shiftKey && e.key === 'P' && dialogModel.value && props.mode === 'edit') {
    e.preventDefault()
    toggleSplitView()
  }
}

onMounted(() => {
  updateResponsiveDialogMode()
  loadDialogSize()

  window.addEventListener('keydown', handleKeyPress)
  window.addEventListener('resize', updateResponsiveDialogMode)

  api.dataSources.getEntityTypes().then((types) => {
    entityTypeOptions.value = types
  })

  // Fetch project files if editing a file type entity
  if (props.mode === 'edit' && isFileType.value) {
    fetchProjectFiles()
  }

  if (isExcelType.value && formData.value.options.filename) {
    fetchSheetOptions()
  }
})

onUnmounted(() => {
  targetModelEntityOptionsRequestId += 1
  resetDirectForeignKeyState()
  window.removeEventListener('keydown', handleKeyPress)
  window.removeEventListener('resize', updateResponsiveDialogMode)
  document.body.classList.remove('entity-dialog-resizing')
})

watch(
  () => viewMode.value,
  (mode) => {
    if (isCompactScreen.value) return

    // Ensure split mode has enough width to remain usable.
    if (mode === 'both' && dialogSize.value.width < 1100) {
      dialogSize.value = clampDialogSize(1100, dialogSize.value.height)
      persistDialogSize()
    }
  }
)

// Computed
const dialogModel = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value),
})

const entityTypeOptions = ref<EntityTypeInfo[]>([])
const selectedTargetEntity = computed(
  () => targetModelEntityOptions.value.find((option) => option.name === selectedTargetEntityName.value) ?? null
)

// Direct target IDs: selection state derived from the read-only metadata contract
// and the form's foreign_key_value_sources map. Project foreign_keys and depends_on
// are never read for writing or modified here.
type DirectTargetIdsUiState = 'idle' | 'loading' | 'not_configured' | 'unresolvable' | 'error' | 'empty' | 'ready'

interface PreservedValueSourceEntry {
  target: string
  value: unknown
  reason: string
}

const directTargetIdsUiState = computed<DirectTargetIdsUiState>(() => {
  if (currentDirectTargetEntityName().length === 0) return 'idle'
  if (directForeignKeysError.value) return 'error'
  if (directForeignKeysLoading.value || directForeignKeys.value === null) return 'loading'
  if (directForeignKeys.value.state === 'not_configured') return 'not_configured'
  if (directForeignKeys.value.state === 'unresolvable') return 'unresolvable'
  return directForeignKeys.value.relationships.length > 0 ? 'ready' : 'empty'
})

const eligibleDirectTargets = computed(
  () =>
    new Map(
      (directForeignKeys.value?.relationships ?? []).map((relationship) => [relationship.target_entity, relationship])
    )
)

const projectForeignKeyTargets = computed(
  () =>
    new Set(
      formData.value.foreign_keys
        .map((foreignKey: any) => foreignKey?.entity)
        .filter((entity): entity is string => typeof entity === 'string')
    )
)

const selectedDirectTargetIds = computed<string[]>({
  get: () =>
    Object.entries(formData.value.foreign_key_value_sources)
      .filter(([target, value]) => value === 'public_id' && eligibleDirectTargets.value.has(target))
      .map(([target]) => target),
  set: (requested) => {
    if (directTargetIdsUiState.value !== 'ready') return

    const requestedTargets = new Set<string>(Array.isArray(requested) ? requested : [])
    const next: Record<string, unknown> = { ...formData.value.foreign_key_value_sources }

    for (const target of requestedTargets) {
      if (!eligibleDirectTargets.value.has(target)) continue
      if (projectForeignKeyTargets.value.has(target)) continue
      next[target] = 'public_id'
    }

    for (const [target, value] of Object.entries(formData.value.foreign_key_value_sources)) {
      if (value !== 'public_id') continue
      if (!eligibleDirectTargets.value.has(target)) continue
      if (requestedTargets.has(target)) continue
      delete next[target]
    }

    formData.value.foreign_key_value_sources = next
  },
})

const directForeignKeyItems = computed(() =>
  (directForeignKeys.value?.relationships ?? []).map((relationship) => {
    const conflict = projectForeignKeyTargets.value.has(relationship.target_entity)
    return {
      title: `${relationship.target_entity} (${relationship.public_id})`,
      value: relationship.target_entity,
      props: conflict
        ? { disabled: true, subtitle: 'A project Foreign Key to this target already exists. Remove it first.' }
        : {},
    }
  })
)

function describePreservedValueSource(target: string, value: unknown): string {
  if (directForeignKeys.value?.state !== 'resolved') {
    return 'Preserved as written; target-model relationships are not available.'
  }
  if (value === 'system_id') return 'Uses system_id. Preserved as written.'
  if (!eligibleDirectTargets.value.has(target)) return 'Not declared by the target model. Preserved as written.'
  return `Unrecognized value source "${String(value)}". Preserved as written.`
}

const preservedValueSourceEntries = computed<PreservedValueSourceEntry[]>(() => {
  const entries: PreservedValueSourceEntry[] = []

  for (const [target, value] of Object.entries(formData.value.foreign_key_value_sources)) {
    if (value === 'public_id' && eligibleDirectTargets.value.has(target)) continue
    entries.push({ target, value, reason: describePreservedValueSource(target, value) })
  }

  return entries
})

// Hidden until there is a direct foreign key to choose. Load errors and stored
// value sources are still shown, so that neither goes unnoticed.
const directTargetIdsVisible = computed(() => {
  switch (directTargetIdsUiState.value) {
    case 'idle':
    case 'loading':
      return false
    case 'not_configured':
    case 'empty':
      return preservedValueSourceEntries.value.length > 0
    default:
      return true
  }
})

const entityTypeOptionsForSelection = computed(() => {
  if (selectedTargetEntity.value?.role !== 'classifier') return entityTypeOptions.value
  return entityTypeOptions.value.filter((option) => option.value === 'fixed' || option.value === 'sql')
})
const entityTypeValue = computed(() =>
  selectedTargetEntity.value && !sourceTypeExplicitlySelected.value ? null : formData.value.type
)

const availableSourceEntities = computed(() => {
  return entities.value.filter((e) => e.name !== formData.value.name).map((e) => e.name)
})

const sourceEntityColumnsMap = computed<Record<string, string[]>>(() => {
  return Object.fromEntries(
    entities.value
      .filter((entity) => entity.name !== formData.value.name)
      .map((entity) => [entity.name, normalizeChipField(entity.entity_data.columns)])
  )
})

const sourceEntityPublicIdMap = computed<Record<string, string | null>>(() => {
  return Object.fromEntries(
    entities.value
      .filter((entity) => entity.name !== formData.value.name)
      .map((entity) => {
        const publicId = typeof entity.entity_data.public_id === 'string' ? entity.entity_data.public_id.trim() : ''
        return [entity.name, publicId || null]
      })
  )
})

const INTERNAL_DATA_SOURCE = '@internal'

const availableDataSources = computed(() => {
  // Declared data sources plus the reserved "@internal" sentinel, which queries
  // already-processed entities through the built-in DuckDB workspace.
  const dataSources = projectStore.selectedProject?.options?.data_sources
  if (dataSources && typeof dataSources === 'object') {
    return [...Object.keys(dataSources), INTERNAL_DATA_SOURCE]
  }
  return [INTERNAL_DATA_SOURCE]
})

// File type computed properties
const isFileType = computed(() => {
  return FILE_TYPES.includes(formData.value.type)
})

const isExcelType = computed(() => {
  return EXCEL_TYPES.includes(formData.value.type)
})

const effectiveEntityColumns = computed(() => {
  if (formData.value.type === 'sql') {
    const configuredColumns = normalizeChipField(formData.value.columns)
    if (configuredColumns.length > 0) {
      return configuredColumns
    }

    return [...columnsOptions.value]
  }

  return normalizeChipField(formData.value.columns)
})

const storedSqlColumns = computed(() => {
  if (formData.value.type !== 'sql') {
    return []
  }

  return normalizeChipField(formData.value.columns)
})

const detectedSqlColumns = computed(() => {
  if (formData.value.type !== 'sql') {
    return []
  }

  return normalizeChipField(columnsOptions.value)
})

const sqlColumnSyncPending = computed(() => {
  return formData.value.type === 'sql' && detectedSqlColumns.value.length > 0 && storedSqlColumns.value.length === 0
})

const sqlColumnMismatch = computed(() => {
  if (formData.value.type !== 'sql' || detectedSqlColumns.value.length === 0 || storedSqlColumns.value.length === 0) {
    return false
  }

  return JSON.stringify(storedSqlColumns.value) !== JSON.stringify(detectedSqlColumns.value)
})

const sourceReferenceColumn = computed(() => {
  if (formData.value.type !== 'entity' || !formData.value.source) return null

  const sourceEntity = entities.value.find((entity) => entity.name === formData.value.source)
  const sourcePublicId =
    typeof (sourceEntity as any)?.entity_data?.public_id === 'string'
      ? (sourceEntity as any).entity_data.public_id.trim()
      : ''

  if (!sourcePublicId || sourcePublicId === formData.value.public_id) {
    return null
  }

  return sourcePublicId
})

/**
 * The public ID column, when an extra column may fill it. Undefined when the value would be skipped or lost.
 * This mirrors the backend ExtraColumnsConflictsSpecification rule.
 */
const extraColumnsPublicIdName = computed<string | undefined>(() => {
  const publicId = String(formData.value.public_id || '').trim()
  const { unnest, append } = formData.value.advanced
  const idVars: unknown[] = Array.isArray(unnest?.id_vars) ? unnest.id_vars : []

  if (!publicId || (formData.value.columns || []).includes(publicId)) return undefined
  if (formData.value.type === 'fixed' || formData.value.type === 'merged') return undefined
  if (append?.length) return undefined
  if (unnest && !idVars.includes(publicId)) return undefined

  return publicId
})

const extraColumnsReservedNames = computed(() => {
  // Business keys only mark existing columns; they do not add result columns.
  // A key may point at an extra column, so keys are not reserved names here.
  // This mirrors the backend ExtraColumnsConflictsSpecification rule.
  const names = [
    'system_id',
    extraColumnsPublicIdName.value ? undefined : formData.value.public_id,
    ...(formData.value.columns || []),
    formData.value.advanced.unnest?.var_name,
    formData.value.advanced.unnest?.value_name,
  ]

  return Array.from(new Set(names.map((name) => String(name || '').trim()).filter(Boolean)))
})

// const getFileExtensionHint = computed(() => {
//   if (formData.value.type === 'csv') return 'Select a .csv file from the projects directory'
//   if (formData.value.type === 'xlsx') return 'Select a .xlsx or .xls file from the projects directory'
//   if (formData.value.type === 'openpyxl') return 'Select a .xlsx file from the projects directory'
//   return ''
// })

// Validation context for YAML intelligence
const validationContext = computed<ValidationContext>(() => ({
  entityNames: entities.value
    .filter((e) => e.name !== formData.value.name) // Exclude self
    .map((e) => e.name),
  dataSourceNames: availableDataSources.value,
  currentEntityName: formData.value.name,
}))

// Validation rules
const requiredRule = [
  (v: unknown) => {
    if (Array.isArray(v)) return v.length > 0 || 'This field is required'
    return !!v || 'This field is required'
  },
]

const entityTypeRules = computed(() => {
  if (!selectedTargetEntity.value) return requiredRule

  return [
    (value: unknown) => {
      if (!value) return 'Choose a Shape Shifter type for this target entity'
      if (!sourceTypeExplicitlySelected.value) return 'Select a type before saving this target entity'
      if (selectedTargetEntity.value?.role === 'classifier' && value !== 'fixed' && value !== 'sql') {
        return 'Classifier entities must use fixed or sql'
      }
      return true
    },
  ]
})

const nameRules = [
  (v: string) => !!v || 'Entity name is required',
  (v: string) => v.length >= 2 || 'Name must be at least 2 characters',
  (v: string) => /^[a-z][a-z0-9_]*$/.test(v) || 'Name must be lowercase snake_case',
  (v: string) => {
    if (props.mode === 'edit') return true
    return !entities.value.some((e) => e.name === v) || 'Entity name already exists'
  },
]

const publicIdRules = [
  (v: string) => !!v || 'Public ID is required',
  (v: string) => v.endsWith('_id') || 'Public ID must end with _id',
  (v: string) => /^[a-z][a-z0-9_]*_id$/.test(v) || 'Public ID must be lowercase snake_case ending with _id',
]

// Validation for columns field (for fixed entities)
const columnsRules = computed(() => [
  (v: string[] | null) => {
    // Only validate for fixed entities
    if (formData.value.type !== 'fixed') return true
    if (!v || !Array.isArray(v)) return true

    // Check for "system_id" literal
    if (v.includes('system_id')) {
      return 'Cannot include "system_id" - it is automatically managed'
    }

    // Check for public_id value
    const publicId = formData.value.public_id
    if (publicId && v.includes(publicId)) {
      return `Cannot include "${publicId}" (Public ID) - it is automatically managed`
    }

    return true
  },
])

// YAML Editor Functions
function formDataToYaml(): string {
  // Reuse the shared conversion logic
  const entityData = buildEntityConfigFromFormData()

  // Add fields that are needed for YAML display but not API calls
  const yamlData: Record<string, any> = {
    name: formData.value.name,
    ...entityData,
  }

  // Always show system_id in YAML for user visibility (even though it's implicit in backend)
  yamlData.system_id = 'system_id'

  // Move name to the top for better YAML readability
  const orderedData: Record<string, any> = {
    name: yamlData.name,
    type: yamlData.type,
    system_id: yamlData.system_id,
  }

  // Copy remaining fields
  Object.keys(yamlData).forEach((key) => {
    if (key !== 'name' && key !== 'type' && key !== 'system_id') {
      orderedData[key] = yamlData[key]
    }
  })

  return yaml.dump(orderedData, { indent: 2, lineWidth: -1 })
}

function yamlToFormData(yamlString: string): boolean {
  try {
    const data = yaml.load(yamlString) as Record<string, any>
    const rawRepresentations = captureRawFieldRepresentations(data)
    const normalizedKeys = normalizeChipField(data.keys)
    const publicId = data.public_id || data.surrogate_id || ''
    const normalizedColumns = normalizeChipField(data.columns)
    const editableFixedColumns =
      (data.type || 'entity') === 'fixed'
        ? normalizeEditableFixedColumns(normalizedColumns, publicId)
        : normalizedColumns
    const fixedFullColumns =
      (data.type || 'entity') === 'fixed' ? buildFixedFullColumns(editableFixedColumns, publicId) : normalizedColumns
    const normalizedColumnTypes = normalizeFixedColumnTypes(data.column_types, fixedFullColumns)

    // Keep non-inline values/materialization metadata from YAML edits.
    const roundTrip = extractMaterializationRoundTripState(data)
    externalValuesDirective.value = roundTrip.externalValuesDirective
    materializedConfig.value = roundTrip.materializedConfig
    const normalizedFixedRows =
      (data.type || 'entity') === 'fixed'
        ? normalizeFixedValuesRowsForForm(roundTrip.inlineValues, normalizedColumns, publicId)
        : roundTrip.inlineValues

    const dropDuplicates = data.drop_duplicates
    const dropDuplicatesData = {
      enabled: dropDuplicates !== undefined && dropDuplicates !== null,
      columns: normalizeChipField(dropDuplicates),
    }

    const dropEmptyRows = data.drop_empty_rows
    const dropEmptyRowsData = {
      enabled: dropEmptyRows !== undefined && dropEmptyRows !== null,
      columns: normalizeChipField(dropEmptyRows),
    }

    const nestedCheckFunctionalDependency =
      dropDuplicates && typeof dropDuplicates === 'object' && !Array.isArray(dropDuplicates)
        ? (dropDuplicates as Record<string, any>).check_functional_dependency
        : undefined
    const effectiveCheckFunctionalDependency =
      typeof data.check_functional_dependency === 'boolean'
        ? data.check_functional_dependency
        : typeof nestedCheckFunctionalDependency === 'boolean'
          ? nestedCheckFunctionalDependency
          : dropDuplicates !== undefined && dropDuplicates !== null

    suppressFixedSchemaRemap.value = true
    try {
      formData.value = {
        name: data.name || formData.value.name,
        type: data.type || 'entity',
        system_id: 'system_id', // Always standardized
        public_id: publicId, // Migrate surrogate_id → public_id
        surrogate_id: data.surrogate_id || '', // Keep for backward compat
        keys: normalizedKeys,
        column_types: normalizedColumnTypes,
        columns: (data.type || 'entity') === 'fixed' ? editableFixedColumns : normalizedColumns,
        values: normalizedFixedRows,
        source: data.source || null,
        data_source: data.data_source || '',
        query: data.query || '',
        ...(typeof data.trim_strings === 'boolean' ? { trim_strings: data.trim_strings } : {}),
        options: {
          filename: data.options?.filename || '',
          sep: data.options?.sep || ',',
          encoding: data.options?.encoding || 'utf-8',
          sheet_name: data.options?.sheet_name || '',
          range: data.options?.range || '',
          location: data.options?.location || 'global',
        },
        foreign_keys: normalizeForeignKeysForForm(data.foreign_keys),
        foreign_key_value_sources: normalizeForeignKeyValueSourcesForForm(data.foreign_key_value_sources),
        depends_on: normalizeChipField(data.depends_on),
        drop_duplicates: dropDuplicatesData,
        drop_empty_rows: dropEmptyRowsData,
        check_functional_dependency: effectiveCheckFunctionalDependency,
        advanced: {
          filters: Array.isArray(data.filters) ? data.filters : [],
          unnest: normalizeUnnestForForm(data.unnest),
          append: normalizeItemsForForm(data.append),
          branches: normalizeItemsForForm(data.branches),
          extra_columns: data.extra_columns || undefined,
          replacements: data.replacements || undefined,
        },
      }
    } finally {
      suppressFixedSchemaRemap.value = false
    }

    rawFieldRepresentations.value = rawRepresentations
    yamlError.value = null
    return true
  } catch (err) {
    yamlError.value = err instanceof Error ? err.message : 'Invalid YAML'
    return false
  }
}

function handleYamlValidation(isValid: boolean, error?: string) {
  yamlValid.value = isValid
  if (!isValid && error) {
    yamlError.value = error
  }
}

async function handleYamlChange(value: string) {
  if (!yamlToFormData(value)) return

  await nextTick()
  const result = await formRef.value?.validate()
  if (result?.valid) {
    formValid.value = true
  }
}

async function handleForeignKeysUpdate(value: any[]) {
  formData.value.foreign_keys = value

  // Relationships tab lives outside v-form fields; force a validity refresh
  // so Save/Save & Close become enabled after FK-only edits.
  await nextTick()
  const result = await formRef.value?.validate()
  formValid.value = result?.valid ?? formValid.value
}

function applyDetectedSqlColumns() {
  if (formData.value.type !== 'sql' || detectedSqlColumns.value.length === 0) {
    return
  }

  formData.value.columns = [...detectedSqlColumns.value]
}

async function refreshFormValidity() {
  await nextTick()
  const result = await formRef.value?.validate()
  formValid.value = result?.valid ?? false
}

function buildDirtySnapshot(): string {
  const snapshot: Record<string, unknown> = {
    name: formData.value.name,
    entityData: buildEntityConfigFromFormData(),
  }

  if (externalValuesDirective.value) {
    snapshot.externalValues = {
      columns: getExternalValuesUpdateColumns(formData.value.type, formData.value.columns, fixedValuesColumns.value),
      values: formData.value.values,
    }
  }

  return JSON.stringify(snapshot)
}

function captureInitialSnapshot() {
  initialFormSnapshot.value = buildDirtySnapshot()
  hasPendingChanges.value = false
}

function refreshDirtyState() {
  if (props.mode !== 'edit' || !initialFormSnapshot.value) {
    hasPendingChanges.value = false
    return
  }

  hasPendingChanges.value = buildDirtySnapshot() !== initialFormSnapshot.value
}

function setSaveError(err: unknown) {
  const apiError = err as {
    response?: {
      data?: {
        detail?: {
          message?: string
          context?: { conflict_type?: string; dependent_entities?: unknown }
        }
      }
    }
  }
  const detail = apiError.response?.data?.detail
  const context = detail?.context
  renameConflictDependents.value =
    context?.conflict_type === 'entity_has_dependents' && Array.isArray(context.dependent_entities)
      ? context.dependent_entities.filter((name): name is string => typeof name === 'string')
      : []
  error.value = detail?.message ?? (err instanceof Error ? err.message : 'Failed to save entity')
}

function setPendingMappingSync(pending: MappingSyncPending | null) {
  mappingSyncPending.value = pending
  mappingSyncConflictKeys.value = []
  entityStore.setMappingSyncPending(pending)
}

async function handleRetryMappingSync() {
  const pending = mappingSyncPending.value
  if (!pending || mappingSyncRetrying.value) return

  mappingSyncRetrying.value = true
  mappingSyncConflictKeys.value = []
  error.value = null
  try {
    const result: MappingSyncRetryResult = await api.entities.retryFixedEntityMapping(
      props.projectName,
      pending.entity,
      pending
    )
    setPendingMappingSync(null)
    showSaveSuccess.value = true
    if (saveSuccessTimeout) clearTimeout(saveSuccessTimeout)
    saveSuccessTimeout = setTimeout(() => {
      showSaveSuccess.value = false
    }, 3000)
    debugEntityForm('[EntityFormDialog] Retried pending mapping changes', result)
  } catch (err: any) {
    if (err.response?.status === 409) {
      const changedKeys = err.response?.data?.detail?.context?.changed_keys
      mappingSyncConflictKeys.value = Array.isArray(changedKeys) ? changedKeys : []
      error.value =
        'Mapping changes conflict with the current rows or links. Review the affected keys and retry, or reload the entity.'
    } else {
      error.value = 'Failed to retry mapping changes: ' + (err instanceof Error ? err.message : 'Unknown error')
    }
  } finally {
    mappingSyncRetrying.value = false
  }
}

const isSaveDisabled = computed(() => {
  if (!formValid.value) return true
  if (
    props.mode === 'create' &&
    selectedTargetEntity.value &&
    (!sourceTypeExplicitlySelected.value ||
      (selectedTargetEntity.value.role === 'classifier' &&
        formData.value.type !== 'fixed' &&
        formData.value.type !== 'sql'))
  ) {
    return true
  }
  if (props.mode === 'edit') {
    // Never submit a positional save while external values cannot be mapped.
    if (fixedValuesLayoutError.value) return true
    return !hasUnsavedValues.value && !sqlColumnSyncPending.value
  }
  return false
})

// Methods
async function handleSubmit() {
  if (isSaveDisabled.value || loading.value) return // Prevent invalid/unchanged/double-submission

  const { valid } = await formRef.value.validate()
  if (!valid) return
  if (
    props.mode === 'create' &&
    selectedTargetEntity.value &&
    (!sourceTypeExplicitlySelected.value ||
      (selectedTargetEntity.value.role === 'classifier' &&
        formData.value.type !== 'fixed' &&
        formData.value.type !== 'sql'))
  ) {
    return
  }

  loading.value = true
  error.value = null
  renameConflictDependents.value = []

  try {
    // Use shared function to build entity config
    const entityData = buildEntityConfigFromFormData({ includeDerivedSqlColumns: true })
    const valuesField = entityData.values
    const shouldSaveExternalValues = typeof valuesField === 'string' && valuesField.startsWith('@load:')

    if (props.mode === 'create') {
      await create({
        name: formData.value.name,
        entity_data: entityData,
      })
      syncDetectedSqlColumnsToFormData()
      emit('saved', formData.value.name)
      // Keep dialog open after creating (user can choose "Save & Close" if they want to close)
      // Show success indicator
      showSaveSuccess.value = true
      if (saveSuccessTimeout) clearTimeout(saveSuccessTimeout)
      saveSuccessTimeout = setTimeout(() => {
        showSaveSuccess.value = false
      }, 3000)
    } else {
      const originalEntityName = props.entity?.name ?? formData.value.name
      const updatedEntity = await update(originalEntityName, {
        entity_data: entityData,
        ...(formData.value.name !== originalEntityName ? { new_name: formData.value.name } : {}),
      })
      for (const warning of updatedEntity.warnings ?? []) {
        showWarning(warning)
      }

      let pending: MappingSyncPending | null = updatedEntity.mapping_sync ?? null

      // Save external values if entity has @load: directive
      if (shouldSaveExternalValues) {
        try {
          const response = await api.entities.updateValues(
            props.projectName,
            formData.value.name,
            {
              columns: getExternalValuesUpdateColumns(
                formData.value.type,
                formData.value.columns,
                fixedValuesColumns.value
              ),
              values: formData.value.values,
            },
            externalValuesEtag.value || undefined // Optimistic locking
          )
          // Update etag after successful save
          externalValuesEtag.value = response.etag
          pending = response.mapping_sync ?? pending
          debugEntityForm('[EntityFormDialog] Saved external values')
        } catch (err: any) {
          console.error('Failed to save external values:', err)
          // Check for conflict (409)
          if (err.response?.status === 409) {
            error.value = 'External values were modified by another user. Please reload the entity and try again.'
          } else {
            error.value =
              'Entity config saved, but failed to save external values: ' +
              (err instanceof Error ? err.message : 'Unknown error')
          }
          loading.value = false
          return
        }
      }

      // Keep dialog open after saving in edit mode
      syncDetectedSqlColumnsToFormData()
      fixedValuesConverted.value = false
      captureInitialSnapshot()

      // Rows are saved but mapping changes remain pending: report a partial save
      // and keep the dialog open so the user can retry without resubmitting rows.
      if (pending) {
        showSaveSuccess.value = false
        setPendingMappingSync(pending)
        emit('saved', updatedEntity.name, true)
        return
      }
      setPendingMappingSync(null)
      emit('saved', updatedEntity.name)

      // Show success indicator
      showSaveSuccess.value = true
      if (saveSuccessTimeout) clearTimeout(saveSuccessTimeout)
      saveSuccessTimeout = setTimeout(() => {
        showSaveSuccess.value = false
      }, 3000)
    }
  } catch (err) {
    setSaveError(err)
  } finally {
    loading.value = false
  }
}

async function handleSubmitAndClose() {
  if (loading.value || isSaveDisabled.value) return // Prevent invalid/unchanged/double-submission

  loading.value = true
  error.value = null
  renameConflictDependents.value = []

  try {
    const entityData = buildEntityConfigFromFormData({ includeDerivedSqlColumns: true })
    const valuesField = entityData.values
    const shouldSaveExternalValues = typeof valuesField === 'string' && valuesField.startsWith('@load:')
    let savedEntityName = formData.value.name
    let pending: MappingSyncPending | null = null

    if (props.mode === 'create') {
      await create({
        name: formData.value.name,
        entity_data: entityData,
      })
    } else {
      const originalEntityName = props.entity?.name ?? formData.value.name
      const updatedEntity = await update(originalEntityName, {
        entity_data: entityData,
        ...(formData.value.name !== originalEntityName ? { new_name: formData.value.name } : {}),
      })
      savedEntityName = updatedEntity.name
      for (const warning of updatedEntity.warnings ?? []) {
        showWarning(warning)
      }
      pending = updatedEntity.mapping_sync ?? null

      // Save external values if entity has @load: directive
      if (shouldSaveExternalValues) {
        try {
          const response = await api.entities.updateValues(
            props.projectName,
            formData.value.name,
            {
              columns: getExternalValuesUpdateColumns(
                formData.value.type,
                formData.value.columns,
                fixedValuesColumns.value
              ),
              values: formData.value.values,
            },
            externalValuesEtag.value || undefined // Optimistic locking
          )
          // Update etag after successful save
          externalValuesEtag.value = response.etag
          pending = response.mapping_sync ?? pending
          debugEntityForm('[EntityFormDialog] Saved external values (close)')
        } catch (err: any) {
          console.error('Failed to save external values:', err)
          // Check for conflict (409)
          if (err.response?.status === 409) {
            error.value = 'External values were modified by another user. Please reload the entity and try again.'
          } else {
            error.value =
              'Entity config saved, but failed to save external values: ' +
              (err instanceof Error ? err.message : 'Unknown error')
          }
          loading.value = false
          return
        }
      }
    }

    syncDetectedSqlColumnsToFormData()

    if (props.mode === 'edit') {
      fixedValuesConverted.value = false
      captureInitialSnapshot()
    }

    // Rows are saved but mapping changes remain pending: keep the dialog open
    // instead of closing so the user can retry the pending mapping changes.
    if (pending) {
      showSaveSuccess.value = false
      setPendingMappingSync(pending)
      emit('saved', savedEntityName, true)
      return
    }
    setPendingMappingSync(null)
    emit('saved', savedEntityName)

    handleClose()
  } catch (err) {
    setSaveError(err)
  } finally {
    loading.value = false
  }
}

function handleCancel() {
  handleClose()
}

function handleClose() {
  if (props.mode === 'edit' && (hasUnsavedValues.value || sqlColumnSyncPending.value)) {
    const shouldDiscard = window.confirm('You have unsaved changes. Close without saving?')
    if (!shouldDiscard) return
  }

  error.value = null
  renameConflictDependents.value = []
  showSaveSuccess.value = false
  mappingSyncPending.value = null
  mappingSyncConflictKeys.value = []
  if (saveSuccessTimeout) {
    clearTimeout(saveSuccessTimeout)
    saveSuccessTimeout = null
  }
  formRef.value?.reset()
  dialogModel.value = false
}

function handleMaterialized() {
  // Entity was materialized - reload to get updated state
  showMaterializeDialog.value = false

  // Reload entity to update currentEntity with materialized flag
  if (props.entity?.name) {
    loading.value = true
    api.entities
      .get(props.projectName, props.entity.name)
      .then(async (freshEntity) => {
        entityStore.syncCachedEntity(freshEntity, props.projectName)
        currentEntity.value = freshEntity
        loadFormData(freshEntity)
        await loadExternalValuesIfNeeded(freshEntity)
        yamlContent.value = formDataToYaml()
        await refreshFormValidity()
        captureInitialSnapshot()
      })
      .catch((err) => {
        console.error('Failed to reload after materialization:', err)
        const message = err.response?.data?.detail || err.message || 'Unknown error'
        showError(`Failed to reload entity after materialization: ${message}`)
      })
      .finally(() => (loading.value = false))
  }

  // Notify parent to refresh entity list
  if (props.entity?.name) {
    emit('saved', props.entity.name)
  }
}

function handleUnmaterialized(unmaterializedEntities: string[]) {
  // Entities were unmaterialized - reload to get updated state
  showUnmaterializeDialog.value = false

  // Reload entity to update currentEntity (remove materialized flag)
  if (props.entity?.name) {
    loading.value = true
    api.entities
      .get(props.projectName, props.entity.name)
      .then(async (freshEntity) => {
        entityStore.syncCachedEntity(freshEntity, props.projectName)
        currentEntity.value = freshEntity
        loadFormData(freshEntity)
        await loadExternalValuesIfNeeded(freshEntity)
        yamlContent.value = formDataToYaml()
        await refreshFormValidity()
        captureInitialSnapshot()
      })
      .catch((err) => {
        console.error('Failed to reload after unmaterialization:', err)
        const message = err.response?.data?.detail || err.message || 'Unknown error'
        showError(`Failed to reload entity after unmaterialization: ${message}`)
      })
      .finally(() => (loading.value = false))
  }

  // Notify parent to refresh entity list
  if (props.entity?.name) {
    emit('saved', props.entity.name)
  }

  // Log unmaterialized entities
  if (unmaterializedEntities.length > 1) {
    debugEntityForm(`Unmaterialized ${unmaterializedEntities.length} entities:`, unmaterializedEntities)
  }
}

/** Fills the form from a stored entity. The grid reports again if it has to convert the new values. */
function loadFormData(entity: EntityResponse) {
  fixedValuesConverted.value = false
  formData.value = buildFormDataFromEntity(entity)
}

/**
 * Fills the form from a stored entity, and then from the draft if the dialog was opened with one.
 * The stored entity is recorded first, so that the draft counts as an unsaved change. Nothing may wait in between:
 * the watchers would take the draft for an edit by the user, and clear the columns when it has another source.
 */
function loadEntityAndDraft(entity: EntityResponse) {
  suppressFixedSchemaRemap.value = true
  loadFormData(entity)
  if (props.draft) {
    captureInitialSnapshot()
    loadFormData({ ...entity, entity_data: props.draft.configuration })
  }
  yamlContent.value = formDataToYaml()
}

/** Records the loaded entity as unchanged, or shows that the draft differs from it. */
function recordLoadedState() {
  if (props.draft) refreshDirtyState()
  else captureInitialSnapshot()
}

function buildFormDataFromEntity(entity: EntityResponse): FormData {
  fixedValuesLayoutError.value = null
  const rawRepresentations = captureRawFieldRepresentations(entity.entity_data)
  const dropDuplicates = entity.entity_data.drop_duplicates
  const dropEmptyRows = entity.entity_data.drop_empty_rows
  const nestedCheckFunctionalDependency =
    dropDuplicates && typeof dropDuplicates === 'object' && !Array.isArray(dropDuplicates)
      ? (dropDuplicates as Record<string, any>).check_functional_dependency
      : undefined
  const effectiveCheckFunctionalDependency =
    typeof entity.entity_data.check_functional_dependency === 'boolean'
      ? entity.entity_data.check_functional_dependency
      : typeof nestedCheckFunctionalDependency === 'boolean'
        ? nestedCheckFunctionalDependency
        : dropDuplicates !== undefined && dropDuplicates !== null

  // For fixed entities, strip identity columns from the produced column list.
  // Backend `fixed_schema` metadata is authoritative for order and identity roles.
  const keys = normalizeChipField(entity.entity_data.keys)
  const normalizedColumns = normalizeChipField(entity.entity_data.columns)
  const publicId = (entity.entity_data.public_id as string) || (entity.entity_data.surrogate_id as string) || ''
  const fixedSchema = entity.entity_data.type === 'fixed' ? (entity.fixed_schema ?? null) : null
  loadedFixedSchema.value = fixedSchema
  let columns = normalizedColumns
  let fixedFullColumns = normalizedColumns
  if (entity.entity_data.type === 'fixed') {
    // Metadata order wins when supplied. Without metadata, derive identity plus
    // explicitly stored columns; business keys never add positional fields.
    fixedFullColumns =
      fixedSchema?.full_columns && fixedSchema.full_columns.length > 0
        ? fixedSchema.full_columns
        : buildFixedFullColumns(normalizedColumns, publicId)
    const identityColumns =
      fixedSchema?.identity_columns && fixedSchema.identity_columns.length > 0
        ? fixedSchema.identity_columns
        : ['system_id', ...(publicId ? [publicId] : [])]
    columns = fixedFullColumns.filter((column) => !identityColumns.includes(column))
  }
  const normalizedColumnTypes = normalizeFixedColumnTypes(
    entity.entity_data.column_types,
    entity.entity_data.type === 'fixed' ? fixedFullColumns : normalizedColumns
  )

  // Handle values: can be either array (inline) or string (@load: directive for materialized entities)
  const roundTrip = extractMaterializationRoundTripState(entity.entity_data)
  const normalizedFixedRows =
    entity.entity_data.type === 'fixed'
      ? normalizeFixedValuesRowsForForm(roundTrip.inlineValues, normalizedColumns, publicId)
      : roundTrip.inlineValues
  hasExternalValues.value = Boolean(roundTrip.externalValuesDirective)
  externalValuesDirective.value = roundTrip.externalValuesDirective
  materializedConfig.value = roundTrip.materializedConfig
  if (!roundTrip.externalValuesDirective) {
    externalValuesError.value = null
    externalValuesEtag.value = null
  }

  const formDataFromEntity: FormData = {
    name: entity.name,
    type: (entity.entity_data.type as string) || 'entity',
    system_id: 'system_id', // Always standardized
    public_id: publicId, // Migrate
    surrogate_id: (entity.entity_data.surrogate_id as string) || '', // Backward compat
    keys,
    column_types: normalizedColumnTypes,
    columns: columns,
    values: normalizedFixedRows,
    source: (entity.entity_data.source as string) || null,
    data_source: (entity.entity_data.data_source as string) || '',
    query: (entity.entity_data.query as string) || '',
    ...(typeof entity.entity_data.trim_strings === 'boolean' ? { trim_strings: entity.entity_data.trim_strings } : {}),
    options: {
      filename: (entity.entity_data.options as any)?.filename || '',
      sep: (entity.entity_data.options as any)?.sep || ',',
      encoding: (entity.entity_data.options as any)?.encoding || 'utf-8',
      sheet_name: (entity.entity_data.options as any)?.sheet_name || '',
      range: (entity.entity_data.options as any)?.range || '',
      location: (entity.entity_data.options as any)?.location || 'global',
    },
    foreign_keys: normalizeForeignKeysForForm(entity.entity_data.foreign_keys),
    foreign_key_value_sources: normalizeForeignKeyValueSourcesForForm(entity.entity_data.foreign_key_value_sources),
    depends_on: normalizeChipField(entity.entity_data.depends_on),
    drop_duplicates: {
      enabled: dropDuplicates !== undefined && dropDuplicates !== null,
      columns: normalizeChipField(dropDuplicates),
    },
    drop_empty_rows: {
      enabled: dropEmptyRows !== undefined && dropEmptyRows !== null,
      columns: normalizeChipField(dropEmptyRows),
    },
    check_functional_dependency: effectiveCheckFunctionalDependency,
    advanced: {
      filters: (entity.entity_data.filters as any[]) || [],
      unnest: normalizeUnnestForForm(entity.entity_data.unnest),
      append: normalizeItemsForForm(entity.entity_data.append),
      branches: normalizeItemsForForm(entity.entity_data.branches),
      extra_columns: (entity.entity_data.extra_columns as Record<string, ExtraColumnValue>) || undefined,
      replacements: (entity.entity_data.replacements as Record<string, any>) || undefined,
    },
  }

  rawFieldRepresentations.value = rawRepresentations
  return formDataFromEntity
}

/**
 * Load external values for entity with @load: directive
 */
async function loadExternalValuesIfNeeded(entity: EntityResponse) {
  const rawValues = entity.entity_data.values

  // Check if entity has @load: directive
  if (typeof rawValues === 'string' && rawValues.startsWith('@load:')) {
    hasExternalValues.value = true
    externalValuesDirective.value = rawValues
    loadingExternalValues.value = true
    externalValuesError.value = null
    fixedValuesLayoutError.value = null

    try {
      debugEntityForm(`[EntityFormDialog] Loading external values for ${entity.name}: ${rawValues}`)
      const response = await api.entities.getValues(props.projectName, entity.name)

      // Populate form data with fetched values
      suppressFixedSchemaRemap.value = true
      try {
        if (formData.value.type === 'fixed') {
          // The backend GET normalizes stored values to the authoritative full
          // order. A mismatch means the response cannot be mapped safely, so
          // reject it visibly instead of guessing another layout.
          const activeFullColumns = fixedValuesColumns.value
          if (JSON.stringify(response.columns) !== JSON.stringify(activeFullColumns)) {
            fixedValuesLayoutError.value =
              `External values columns ${JSON.stringify(response.columns)} do not match the entity schema ` +
              `${JSON.stringify(activeFullColumns)}. Fix the values file before saving.`
            externalValuesError.value = fixedValuesLayoutError.value
            formData.value.values = []
            externalValuesEtag.value = null
            return
          }

          formData.value.values = response.values
        } else {
          formData.value.values = response.values
          formData.value.columns = response.columns
        }
      } finally {
        suppressFixedSchemaRemap.value = false
      }

      // Store etag for optimistic locking
      externalValuesEtag.value = response.etag

      debugEntityForm(
        `[EntityFormDialog] Loaded ${response.row_count} rows from external storage (${response.format}, etag: ${response.etag.substring(0, 8)}...)`
      )
    } catch (err) {
      externalValuesError.value = err instanceof Error ? err.message : 'Failed to load external values'
      console.error('Failed to load external values:', err)

      // Reset to empty on error
      formData.value.values = []
      externalValuesEtag.value = null
    } finally {
      loadingExternalValues.value = false
    }
  } else {
    // Inline values or empty
    hasExternalValues.value = false
    externalValuesDirective.value = null
    externalValuesError.value = null
    externalValuesEtag.value = null
    fixedValuesLayoutError.value = null
  }
}

function buildDefaultFormData(): FormData {
  externalValuesDirective.value = null
  materializedConfig.value = null

  return {
    name: '',
    type: 'entity',
    system_id: 'system_id', // Always standardized
    public_id: '',
    surrogate_id: '', // Backward compat
    keys: [],
    columns: [],
    column_types: {},
    values: [],
    source: null,
    data_source: '',
    query: '',
    options: {
      filename: '',
      sep: ',',
      encoding: 'utf-8',
      sheet_name: '',
      range: '',
      location: 'global',
    },
    foreign_keys: [],
    foreign_key_value_sources: {},
    depends_on: [],
    drop_duplicates: {
      enabled: false,
      columns: [],
    },
    drop_empty_rows: {
      enabled: false,
      columns: [],
    },
    check_functional_dependency: false,
    advanced: {
      filters: [],
      unnest: null,
      append: [],
      branches: [],
      extra_columns: undefined,
    },
  }
}

function resetTargetModelEntityState(): void {
  targetModelEntityOptionsRequestId += 1
  targetModelEntityOptions.value = []
  targetModelEntitiesLoading.value = false
  targetModelEntityOptionsError.value = null
  selectedTargetEntityName.value = null
  sourceTypeExplicitlySelected.value = false
  targetEntityIdentityBaseline.value = null
}

async function loadTargetModelEntityOptions(): Promise<void> {
  const requestId = ++targetModelEntityOptionsRequestId
  targetModelEntitiesLoading.value = true
  targetModelEntityOptionsError.value = null

  try {
    const response = await api.projects.getTargetModelEntityOptions(props.projectName)
    if (requestId !== targetModelEntityOptionsRequestId || !props.modelValue || props.mode !== 'create') return

    targetModelEntityOptions.value = response.configured ? response.entities : []
  } catch (err) {
    if (requestId !== targetModelEntityOptionsRequestId || !props.modelValue || props.mode !== 'create') return

    console.error('Failed to load target-model entity options:', err)
    targetModelEntityOptionsError.value =
      'Target-model entities could not be loaded. You can still create an entity manually.'
  } finally {
    if (requestId === targetModelEntityOptionsRequestId) {
      targetModelEntitiesLoading.value = false
    }
  }
}

function handleTargetEntitySelection(value: unknown): void {
  if (value === null || value === '') {
    selectedTargetEntityName.value = null
    sourceTypeExplicitlySelected.value = false
    targetEntityIdentityBaseline.value = null
    return
  }
  if (typeof value !== 'string') return

  const option = targetModelEntityOptions.value.find((entityOption) => entityOption.name === value)
  if (!option || option.name === selectedTargetEntityName.value) return

  const baseline = targetEntityIdentityBaseline.value
  const currentName = formData.value.name
  const currentPublicId = formData.value.public_id
  const nameWasEdited = baseline ? currentName !== baseline.name : currentName.trim().length > 0
  const publicIdWillBeReplaced = option.public_id !== null
  const publicIdWasEdited =
    publicIdWillBeReplaced &&
    (baseline ? currentPublicId !== (baseline.publicId ?? '') : currentPublicId.length > 0) &&
    currentPublicId !== option.public_id

  if (
    ((nameWasEdited && currentName !== option.name) || publicIdWasEdited) &&
    !window.confirm('Replace the edited entity name or public ID with the selected target-model values?')
  ) {
    return
  }

  formData.value.name = option.name
  if (option.public_id !== null) {
    formData.value.public_id = option.public_id
  } else if (baseline?.publicId !== null && baseline?.publicId !== undefined && currentPublicId === baseline.publicId) {
    formData.value.public_id = ''
  }

  selectedTargetEntityName.value = option.name
  sourceTypeExplicitlySelected.value = false
  targetEntityIdentityBaseline.value = { name: option.name, publicId: option.public_id }
}

function resetDirectForeignKeyState(): void {
  directForeignKeysRequestId += 1
  directForeignKeys.value = null
  directForeignKeysLoading.value = false
  directForeignKeysError.value = null
}

// The form name is a plain string in the form model, but YAML edits can clear it.
function currentDirectTargetEntityName(): string {
  const name = formData.value.name
  return typeof name === 'string' ? name.trim() : ''
}

async function loadDirectForeignKeys(): Promise<void> {
  const entityName = currentDirectTargetEntityName()
  if (!props.modelValue || entityName.length === 0) {
    resetDirectForeignKeyState()
    return
  }

  const requestId = ++directForeignKeysRequestId
  directForeignKeysLoading.value = true
  directForeignKeysError.value = null

  try {
    const response = await api.projects.getTargetModelDirectForeignKeys(props.projectName, entityName)
    if (requestId !== directForeignKeysRequestId || !props.modelValue) return

    directForeignKeys.value = response
  } catch (err) {
    if (requestId !== directForeignKeysRequestId || !props.modelValue) return

    console.error('Failed to load direct target-model foreign keys:', err)
    directForeignKeys.value = null
    directForeignKeysError.value = 'Direct target IDs could not be loaded.'
  } finally {
    if (requestId === directForeignKeysRequestId) {
      directForeignKeysLoading.value = false
    }
  }
}

const debouncedLoadDirectForeignKeys = useDebounceFn(loadDirectForeignKeys, 300)

// Reload metadata for the current entity name. Read-only: never writes formData.
watch(
  [() => props.modelValue, () => formData.value.name],
  ([isOpen]) => {
    if (!isOpen || currentDirectTargetEntityName().length === 0) {
      resetDirectForeignKeyState()
      return
    }

    void debouncedLoadDirectForeignKeys()
  },
  { immediate: true }
)

function handleEntityTypeSelection(value: unknown): void {
  if (typeof value !== 'string') return
  if (selectedTargetEntity.value?.role === 'classifier' && value !== 'fixed' && value !== 'sql') {
    return
  }

  // Options that the form does not show belong to the type that they were written for.
  if (value !== formData.value.type && rawFieldRepresentations.value) {
    rawFieldRepresentations.value.otherOptions = {}
  }
  formData.value.type = value
  if (selectedTargetEntity.value) {
    sourceTypeExplicitlySelected.value = true
  }
}

// Note: Entity loading now handled in modelValue watcher below
// This ensures we always fetch fresh data from the API when opening the dialog

// Reset form and fetch fresh entity data when dialog opens or entity changes
watch(
  [() => props.modelValue, () => props.entity?.name, () => props.mode],
  async ([isOpen, entityName, mode]) => {
    if (!isOpen || mode !== 'create') {
      resetTargetModelEntityState()
    }

    // Trigger reset when dialog opens in either mode:
    // - Create mode: always reset (no entity name required)
    // - Edit mode: reset when entity name is available
    if (isOpen && (mode === 'create' || entityName)) {
      debugEntityForm('[EntityFormDialog] Dialog opening/entity changed, props:', {
        mode: mode,
        entityName: entityName,
        hasEntity: !!props.entity,
        projectName: props.projectName,
      })

      // Reset UI state
      error.value = null
      renameConflictDependents.value = []
      formRef.value?.resetValidation()
      suggestions.value = null
      showSuggestions.value = false
      yamlError.value = null
      clearPreview()
      previewError.value = null
      viewMode.value = 'form' // Always reset to form view
      activeTab.value = 'basic' // Always open entity editor on basic tab

      // Restore any pending mapping changes recorded for this project/entity.
      mappingSyncConflictKeys.value = []
      const storedPending = entityStore.mappingSyncPending
      mappingSyncPending.value =
        storedPending && storedPending.project === props.projectName && storedPending.entity === entityName
          ? storedPending
          : null

      // Load entity data for edit mode
      if (mode === 'edit' && entityName) {
        // Use entity from props (already fresh from reactive store)
        // Only fetch from API if props.entity is missing (defensive coding)
        if (props.entity) {
          debugEntityForm('[EntityFormDialog] Using entity from props (reactive store):', entityName)
          currentEntity.value = props.entity
          loadEntityAndDraft(props.entity)

          // Load external values if entity has @load: directive
          await loadExternalValuesIfNeeded(props.entity)

          // Hydrate columns for entity type after form data is loaded
          if (formData.value.type === 'entity') {
            hydrateColumnsFromSource()
          }

          await refreshFormValidity()
          recordLoadedState()
          suppressFixedSchemaRemap.value = false
        } else {
          // Fallback: fetch from API if entity not provided (shouldn't happen in normal flow)
          loading.value = true
          warnEntityForm('[EntityFormDialog] Entity not in props, fetching from API:', entityName)
          try {
            const freshEntity = await api.entities.get(props.projectName, entityName)
            debugEntityForm('[EntityFormDialog] API response received for:', freshEntity.name)
            currentEntity.value = freshEntity
            loadEntityAndDraft(freshEntity)

            // Load external values if entity has @load: directive
            await loadExternalValuesIfNeeded(freshEntity)

            // Hydrate columns for entity type after form data is loaded
            if (formData.value.type === 'entity') {
              hydrateColumnsFromSource()
            }

            await refreshFormValidity()
            recordLoadedState()
          } catch (err) {
            error.value = err instanceof Error ? err.message : 'Failed to load entity data'
            console.error('Failed to fetch entity data:', err)
          } finally {
            suppressFixedSchemaRemap.value = false
            loading.value = false
          }
        }
      } else if (mode === 'create') {
        // Create mode: use default form data
        resetTargetModelEntityState()
        currentEntity.value = null
        rawFieldRepresentations.value = null
        formData.value = buildDefaultFormData()
        yamlContent.value = ''
        await refreshFormValidity()
        initialFormSnapshot.value = null
        hasPendingChanges.value = false

        // Place the cursor in the Entity Name field so the user can start typing immediately.
        await nextTick()
        entityNameField.value?.focus()
        void loadTargetModelEntityOptions()
      }
    }
  },
  { immediate: true }
)

watch(
  [
    () => formData.value,
    () => hasExternalValues.value,
    () => externalValuesDirective.value,
    () => materializedConfig.value,
  ],
  () => {
    if (props.modelValue && props.mode === 'edit') {
      refreshDirtyState()
    }
  },
  { deep: true }
)

// Sync form to YAML when switching to YAML tab
watch(activeTab, (newTab, oldTab) => {
  if (newTab === 'yaml' && oldTab !== 'yaml') {
    // Switching TO yaml tab - convert form data to YAML
    yamlContent.value = formDataToYaml()
    yamlError.value = null
  } else if (oldTab === 'yaml' && newTab !== 'yaml') {
    // Switching FROM yaml tab - validate and sync to form
    if (yamlValid.value) {
      yamlToFormData(yamlContent.value)
    }
  }
})

// Fetch suggestions when columns change (debounced)
let suggestionTimeout: ReturnType<typeof setTimeout> | null = null
watchEffect(() => {
  if (!fkSuggestionsEnabled.value) {
    if (suggestions.value || showSuggestions.value) {
      suggestions.value = null
      showSuggestions.value = false
    }
    return
  }

  if (props.mode === 'create' && formData.value.name && effectiveEntityColumns.value.length > 0) {
    // Clear existing timeout
    if (suggestionTimeout) {
      clearTimeout(suggestionTimeout)
    }

    // Debounce suggestions fetch
    suggestionTimeout = setTimeout(async () => {
      try {
        const allEntities = entities.value.map((e) => ({
          name: e.name,
          columns: (e.entity_data.columns as string[]) || [],
        }))

        // Add current entity being created
        allEntities.push({
          name: formData.value.name,
          columns: effectiveEntityColumns.value,
        })

        const result = await getSuggestionsForEntity(
          {
            name: formData.value.name,
            columns: effectiveEntityColumns.value,
          },
          allEntities
        )

        suggestions.value = result
        showSuggestions.value = true
      } catch (err) {
        console.error('Failed to fetch suggestions:', err)
      }
    }, 1000) // 1 second debounce
  }
})

// Handle suggestion acceptance
function handleAcceptForeignKey(fk: ForeignKeySuggestion) {
  // Add foreign key to form data
  const newFk = {
    entity: fk.remote_entity,
    local_keys: fk.local_keys,
    remote_keys: fk.remote_keys,
    how: 'left', // Default join type
  }

  // Check if FK already exists
  const exists = formData.value.foreign_keys.some(
    (existing) =>
      existing.entity === newFk.entity && JSON.stringify(existing.local_keys) === JSON.stringify(newFk.local_keys)
  )

  if (!exists) {
    formData.value.foreign_keys.push(newFk)
  }
}

function handleRejectForeignKey(fk: ForeignKeySuggestion) {
  // Just log for now - user rejected this suggestion
  debugEntityForm('Rejected FK suggestion:', fk)
}

function handleAcceptDependency(dep: DependencySuggestion) {
  // Dependencies would be handled by the backend during processing
  // For now, just log
  debugEntityForm('Accepted dependency suggestion:', dep)
}

function handleRejectDependency(dep: DependencySuggestion) {
  debugEntityForm('Rejected dependency suggestion:', dep)
}

watch(
  () => ({
    isOpen: props.modelValue,
    projectName: props.projectName,
    entityName: formData.value.name,
    entityDraft: buildEntityConfigFromFormData({ includeDerivedSqlColumns: true }),
    sourceColumns: [...columnsOptions.value],
  }),
  (requestState) => {
    if (!requestState.isOpen) {
      refreshColumnAvailability('', '', { entity_draft: {} })
      return
    }

    refreshColumnAvailability(requestState.projectName, requestState.entityName, {
      entity_draft: requestState.entityDraft,
      source_columns: requestState.sourceColumns,
    })
  },
  { deep: true, immediate: true }
)
</script>

<style scoped>
.project-save-error {
  white-space: pre-line;
}

/* System ID field - read-only with dimmed text and subtle background */
.system-id-field :deep(input) {
  color: rgba(var(--v-theme-on-surface), 0.5) !important;
  cursor: not-allowed;
}

.system-id-field :deep(.v-field) {
  pointer-events: none;
  background-color: rgba(var(--v-theme-on-surface), 0.03) !important;
}

.system-id-field :deep(.v-field__outline) {
  opacity: 0.5;
}

.entity-dialog-card {
  position: relative;
  display: flex;
  flex-direction: column;
  min-height: 0;
}

.dialog-resize-handle {
  position: absolute;
  right: 4px;
  bottom: 4px;
  width: 16px;
  height: 16px;
  border: none;
  background: transparent;
  cursor: nwse-resize;
  z-index: 5;
}

.dialog-resize-handle::before {
  content: '';
  position: absolute;
  right: 0;
  bottom: 0;
  width: 0;
  height: 0;
  border-style: solid;
  border-width: 0 0 12px 12px;
  border-color: transparent transparent rgba(var(--v-theme-primary), 0.55) transparent;
}

.dialog-resize-handle:hover::before {
  border-color: transparent transparent rgba(var(--v-theme-primary), 0.8) transparent;
}

:global(body.entity-dialog-resizing) {
  cursor: nwse-resize;
  user-select: none;
}

/* Dialog content height management */
.dialog-content {
  flex: 1 1 auto;
  min-height: 0;
  max-height: none;
  overflow: hidden;
}

.form-content {
  height: 100%;
  min-height: 0;
  overflow-y: auto;
}

/* Split-pane layout */
.split-container {
  height: 100%;
  min-height: 0;
  overflow: hidden;
}

.split-layout {
  display: flex;
  height: 100%;
  min-height: 0;
  overflow: hidden;
}

/* When in preview-only mode, hide form panel and make preview 100% */
.split-layout[data-view-mode='preview'] .form-panel {
  display: none;
}

.split-layout[data-view-mode='preview'] .preview-panel {
  flex: 1 1 100%;
}

.form-panel {
  flex: 0 0 50%;
  overflow-y: auto;
  padding: 14px;
  border-right: 1px solid rgba(var(--v-theme-on-surface), 0.12);
}

.preview-panel {
  flex: 1 1 auto;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  background: rgba(var(--v-theme-surface-variant), 0.3);
}

.preview-header {
  flex: 0 0 auto;
  background: rgb(var(--v-theme-surface));
  border-bottom: 1px solid rgba(var(--v-theme-on-surface), 0.12);
}

.preview-toolbar-controls {
  gap: 12px;
  flex-wrap: wrap;
}

.preview-content {
  flex: 1 1 auto;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}

.preview-table-container {
  flex: 1 1 auto;
  overflow: hidden;
  position: relative;
}

/* Ag-grid preview styles */
.preview-table-container {
  display: flex;
  flex-direction: column;
  height: 100%;
  width: 100%;
  overflow: hidden;
}

.preview-grid-wrapper {
  flex: 1;
  overflow: auto;
  height: 100%;
  width: 100%;
}

.preview-ag-grid {
  font-size: 11px;
  --ag-background-color: rgb(var(--v-theme-background)) !important;
  --ag-foreground-color: rgb(var(--v-theme-on-background)) !important;
  --ag-header-foreground-color: rgb(var(--v-theme-on-surface)) !important;
  --ag-header-background-color: rgb(var(--v-theme-surface)) !important;
  --ag-odd-row-background-color: rgba(var(--v-theme-on-surface), 0.03) !important;
  --ag-row-hover-color: rgba(var(--v-theme-primary), 0.08) !important;
  --ag-border-color: rgba(var(--v-theme-on-surface), 0.12) !important;
  --ag-cell-horizontal-border: solid rgba(var(--v-theme-on-surface), 0.08) !important;
}

.preview-ag-grid :deep(.ag-root-wrapper) {
  border: none;
  background: rgb(var(--v-theme-background)) !important;
  color: rgb(var(--v-theme-on-background)) !important;
}

.preview-ag-grid :deep(.ag-header) {
  background: rgb(var(--v-theme-surface)) !important;
  border-bottom: 1px solid rgba(var(--v-theme-on-surface), 0.12) !important;
}

.preview-ag-grid :deep(.ag-header-cell) {
  padding: 4px 8px;
  font-size: 11px;
  font-weight: 600;
  color: rgb(var(--v-theme-on-surface)) !important;
  background: rgb(var(--v-theme-surface)) !important;
}

.preview-ag-grid :deep(.ag-header-cell-label) {
  color: rgb(var(--v-theme-on-surface)) !important;
}

.preview-ag-grid :deep(.ag-cell) {
  padding: 4px 8px;
  font-size: 11px;
  line-height: 20px;
  color: rgb(var(--v-theme-on-background)) !important;
  border-color: rgba(var(--v-theme-on-surface), 0.08) !important;
  background: transparent;
}

.preview-ag-grid :deep(.ag-row) {
  color: rgb(var(--v-theme-on-background)) !important;
  background: transparent;
}

.preview-ag-grid :deep(.ag-row-odd) {
  background: rgba(var(--v-theme-on-surface), 0.03) !important;
}

.preview-ag-grid :deep(.ag-row-even) {
  background: transparent !important;
}

.preview-ag-grid :deep(.ag-row-hover) {
  background: rgba(var(--v-theme-primary), 0.08) !important;
}

.preview-ag-grid :deep(.key-column) {
  font-weight: 500;
  background: rgba(var(--v-theme-warning), 0.05) !important;
  color: rgb(var(--v-theme-on-background)) !important;
}

.preview-ag-grid :deep(.merged-preview-branch-header) {
  background: rgba(var(--v-theme-secondary), 0.12) !important;
}

.preview-ag-grid :deep(.merged-preview-fk-header) {
  background: rgba(var(--v-theme-primary), 0.08) !important;
}

.preview-ag-grid :deep(.merged-preview-partial-header) {
  box-shadow: inset 0 -2px 0 rgba(var(--v-theme-warning), 0.65);
}

.preview-ag-grid :deep(.merged-preview-branch-cell) {
  background: rgba(var(--v-theme-secondary), 0.08) !important;
  font-weight: 600;
}

.preview-ag-grid :deep(.merged-preview-fk-cell) {
  background: rgba(var(--v-theme-primary), 0.05) !important;
}

.preview-ag-grid :deep(.merged-preview-null-fill-cell) {
  color: rgba(var(--v-theme-on-surface), 0.55) !important;
  background: linear-gradient(90deg, rgba(var(--v-theme-warning), 0.08), transparent) !important;
  font-style: italic;
}

/* Dark mode support for ag-grid */

.striped-row {
  background: rgba(var(--v-theme-on-surface), 0.05);
}

/* Compact form styling with smaller font size */
.compact-form {
  margin-top: 8px;
}

/* Consistent spacing for all form rows */
.form-row {
  margin-bottom: 4px;
}

/* Source Entity is disabled when editing, and its help tooltip must still open. */
.field-help-icon {
  pointer-events: auto;
}

:deep(.v-field__input) {
  font-size: 12px;
  padding-top: 2px;
  padding-bottom: 2px;
}

:deep(.v-select__selection-text) {
  font-size: 12px;
}

:deep(.v-autocomplete .v-field__input) {
  font-size: 12px;
  padding-top: 2px;
  padding-bottom: 2px;
}

:deep(.v-chip) {
  min-height: 10px;
  height: 18px;
  font-size: 11px;
}

/* Reduce field padding */
:deep(.v-field) {
  --v-field-padding-top: 4px;
  --v-field-padding-bottom: 4px;
}

:deep(.v-field__field) {
  padding-top: 4px;
  padding-bottom: 4px;
}

:deep(.v-field--variant-outlined .v-field__outline) {
  --v-field-border-opacity: 0.3;
}

/* Remove all default Vuetify row/col margins and ensure left alignment */
.form-row :deep(.v-row) {
  margin: 0 !important;
}

.form-row :deep(.v-col) {
  padding-top: 0 !important;
  padding-bottom: 0 !important;
}

/* Reduce checkbox font size */
:deep(.v-checkbox .v-label) {
  font-size: 12px;
}
</style>
