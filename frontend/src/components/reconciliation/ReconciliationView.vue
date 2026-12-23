<template>
  <div class="reconciliation-view">
    <v-card>
      <div class="d-flex align-center gap-2 flex-wrap px-4 py-2" data-testid="reconciliation-tabs-row">
        <v-tabs v-model="activeTab" bg-color="transparent" color="primary" grow class="reconciliation-tabs">
          <v-tab value="configuration">
            <v-icon start>mdi-file-document-edit</v-icon>
            Configuration
          </v-tab>
          <v-tab value="yaml">
            <v-icon start>mdi-code-braces</v-icon>
            YAML
          </v-tab>
          <v-tab value="reconcile" :disabled="!selectedEntity">
            <v-icon start>mdi-auto-fix</v-icon>
            Reconcile & Review
          </v-tab>
        </v-tabs>
        <div class="d-flex align-center gap-2 reconciliation-status">
          <v-chip
            v-if="serviceStatus"
            :color="serviceStatus.status === 'online' ? 'success' : 'error'"
            size="small"
            variant="flat"
            :prepend-icon="serviceStatus.status === 'online' ? 'mdi-check-circle' : 'mdi-alert-circle'"
          >
            {{
              serviceStatus.status === 'online'
                ? `Online (${availableEntityTypes} ${availableEntityTypes === 1 ? 'type' : 'types'})`
                : 'Offline'
            }}
          </v-chip>
        </div>
      </div>

      <v-divider />

      <v-card-text class="py-2">
        <v-window v-model="activeTab">
          <!-- Configuration Tab -->
          <v-window-item value="configuration">
            <div class="py-4">
              <h3 class="text-h6 mb-4">
                <v-icon start>mdi-file-document-edit</v-icon>
                Reconciliation Specifications
                <v-tooltip
                  location="top"
                  max-width="400"
                  text="Configure reconciliation specifications for your entities. Click the reconcile button on any specification to start."
                >
                  <template #activator="{ props }">
                    <v-icon
                      v-bind="props"
                      icon="mdi-help-circle-outline"
                      size="small"
                      class="text-medium-emphasis ml-1"
                      tabindex="0"
                    />
                  </template>
                </v-tooltip>
              </h3>
              <specifications-list
                :project-name="projectName"
                :manifest-result="manifestResult"
                @reconcile="handleReconcileSpec"
              />
            </div>
          </v-window-item>

          <!-- YAML Editor Tab -->
          <v-window-item value="yaml">
            <div class="py-4">
              <div class="d-flex justify-space-between align-center mb-4">
                <h3 class="text-h6">
                  <v-icon start>mdi-code-braces</v-icon>
                  Edit Reconciliation YAML
                </h3>
                <div class="d-flex gap-2">
                  <v-btn
                    variant="text"
                    color="primary"
                    prepend-icon="mdi-undo"
                    :disabled="!yamlModified"
                    @click="reloadYaml"
                  >
                    Reload
                  </v-btn>
                  <v-btn
                    variant="tonal"
                    color="primary"
                    prepend-icon="mdi-content-save"
                    :disabled="!yamlModified"
                    :loading="savingYaml"
                    @click="saveYaml"
                  >
                    Save
                  </v-btn>
                </div>
              </div>

              <v-alert
                v-if="yamlError"
                type="error"
                variant="tonal"
                class="mb-4"
                closable
                @click:close="yamlError = null"
              >
                <v-alert-title>YAML Error</v-alert-title>
                {{ yamlError }}
              </v-alert>

              <yaml-editor
                v-model="yamlContent"
                mode="reconciliation"
                height="600px"
                @update:model-value="yamlModified = true"
              />
            </div>
          </v-window-item>

          <!-- Reconcile Tab -->
          <v-window-item value="reconcile">
            <div>
              <div class="reconcile-toolbar d-flex align-center flex-wrap mb-2" data-testid="reconcile-toolbar">
                <div class="d-flex align-center">
                  <h3 class="text-subtitle-1 font-weight-medium" data-testid="reconcile-entity-heading">
                    <v-icon start>mdi-auto-fix</v-icon>
                    {{ entityHeading }}
                  </h3>
                  <v-tooltip location="top">
                    <template #activator="{ props: tooltipProps }">
                      <v-btn
                        v-bind="tooltipProps"
                        icon="mdi-help-circle-outline"
                        variant="text"
                        size="small"
                        data-testid="reconciliation-help-button"
                        aria-label="Open Reconcile & Review help"
                        @click="reconciliationHelpDialog = true"
                      />
                    </template>
                    Reconcile &amp; Review help
                  </v-tooltip>
                </div>

                <!-- Auto-Reconcile Button -->
                <v-btn
                  v-if="selectedEntity && entitySpec"
                  data-testid="find-candidates-button"
                  size="small"
                  variant="tonal"
                  color="primary"
                  prepend-icon="mdi-auto-fix"
                  :loading="loading"
                  :disabled="!matchEligibility.canMatch"
                  @click="withoutStagedDrafts(handleAutoReconcile)"
                >
                  Find Candidates
                </v-btn>

                <v-menu v-if="selectedEntity && entitySpec" :close-on-content-click="false" location="bottom start">
                  <template #activator="{ props: settingsProps }">
                    <v-btn
                      v-bind="settingsProps"
                      data-testid="matching-settings-open"
                      icon="mdi-tune"
                      variant="text"
                      size="small"
                      aria-label="Matching settings"
                      title="Matching settings"
                    />
                  </template>
                  <v-card max-width="320" data-testid="matching-settings">
                    <v-card-title class="text-subtitle-2">Matching settings</v-card-title>
                    <v-card-text class="text-body-2">
                      <div>Review threshold: {{ thresholdPercent(entitySpec.review_threshold) }}%</div>
                      <div>High score: {{ thresholdPercent(entitySpec.auto_accept_threshold) }}%</div>
                      <div class="text-caption mt-2">Change them in the specification on the Configuration tab.</div>
                    </v-card-text>
                  </v-card>
                </v-menu>

                <v-btn
                  v-if="selectedEntity"
                  data-testid="manual-link-open"
                  size="small"
                  variant="tonal"
                  color="secondary"
                  prepend-icon="mdi-link-variant"
                  :disabled="!selectedEntityHasBusinessKeys"
                  @click="openManualLinkDialog()"
                >
                  Add Manual Link
                </v-btn>

                <!-- The review view puts its save controls here. -->
                <div ref="saveToolbar" class="reconcile-toolbar-save d-flex" data-testid="reconcile-toolbar-save" />

                <div
                  v-if="selectedEntity && selectedTarget && entitySpec"
                  class="reconcile-toolbar-export d-flex align-center"
                >
                  <v-btn
                    data-testid="export-to-mapping-button"
                    size="small"
                    variant="tonal"
                    color="primary"
                    prepend-icon="mdi-export"
                    :loading="loading"
                    :disabled="loading || reviewSaving || !selectedEntityHasBusinessKeys"
                    @click="withoutStagedDrafts(handleExportToMapping)"
                  >
                    Export to Mapping
                  </v-btn>
                  <v-tooltip location="bottom" max-width="360">
                    <template #activator="{ props: exportHelpProps }">
                      <v-btn
                        v-bind="exportHelpProps"
                        icon="mdi-lightbulb-on-outline"
                        variant="text"
                        size="small"
                        class="ml-1"
                        data-testid="export-help"
                        aria-label="Export guidance"
                      />
                    </template>
                    <div class="font-weight-bold mb-1">Export</div>
                    <div class="mb-1">
                      Accepted links are checked against SEAD before they are written; New decisions are recorded
                      separately.
                    </div>
                    <div class="mb-1">A failed check leaves accepted links unexported.</div>
                    <div class="mb-1">Saving a decision does not export a link.</div>
                    <div>Manual and unowned links are protected.</div>
                  </v-tooltip>
                </div>

                <!-- The review view puts the control that hides its decision pane here, next to that pane. -->
                <div ref="paneToggleToolbar" class="d-flex ms-auto" data-testid="reconcile-toolbar-pane-toggle" />
              </div>

              <v-alert
                v-if="selectedEntity && entitySpec && !matchEligibility.canMatch"
                data-testid="matching-blocked"
                type="warning"
                variant="tonal"
                class="mb-4"
              >
                Candidate search is blocked: {{ matchEligibility.message }}
              </v-alert>

              <v-alert v-if="previewError" data-testid="preview-error" type="error" variant="tonal" class="mb-4">
                Preview could not be loaded: {{ previewError }}
              </v-alert>

              <v-alert v-if="mappingError" data-testid="mapping-error" type="error" variant="tonal" class="mb-4">
                Mapping sidecar could not be loaded: {{ mappingError }}. Active IDs are unavailable until it loads.
              </v-alert>

              <v-alert v-if="autoReconcileError" data-testid="matching-error" type="error" variant="tonal" class="mb-4">
                Candidate search failed: {{ autoReconcileError }}
              </v-alert>

              <v-alert
                v-if="autoReconcileResult && showCandidateSearchSummary"
                data-testid="matching-result"
                type="success"
                variant="tonal"
                density="compact"
                class="mb-4"
                closable
                @click:close="showCandidateSearchSummary = false"
              >
                <div class="d-flex align-center flex-wrap ga-2">
                  <span data-testid="matching-result-summary">{{ candidateSearchSummary }}</span>
                  <v-btn
                    v-if="autoReconcileResult.errors.length"
                    data-testid="matching-result-details-toggle"
                    variant="text"
                    size="x-small"
                    :append-icon="showCandidateSearchDetails ? 'mdi-chevron-up' : 'mdi-chevron-down'"
                    @click="showCandidateSearchDetails = !showCandidateSearchDetails"
                  >
                    Details
                  </v-btn>
                </div>
                <ul
                  v-if="showCandidateSearchDetails && autoReconcileResult.errors.length"
                  class="mt-2"
                  data-testid="matching-result-details"
                >
                  <li v-for="(rowError, index) in autoReconcileResult.errors" :key="`${rowError.row_index}-${index}`">
                    Row {{ rowError.row_index + 1
                    }}{{ rowError.local_key_value ? ` (${rowError.local_key_value})` : '' }}:
                    {{ rowError.message }}
                  </li>
                </ul>
              </v-alert>

              <!-- Reconciliation grid and decision pane -->
              <reconciliation-review
                v-if="
                  selectedEntity &&
                  selectedTarget &&
                  entitySpec &&
                  selectedEntityHasBusinessKeys &&
                  entityPreviewData.length
                "
                ref="review"
                :toolbar-target="saveToolbar"
                :pane-toggle-target="paneToggleToolbar"
                :key="workspaceKey"
                :project-name="projectName"
                :entity-name="selectedEntity"
                :target-field="selectedTarget"
                :entity-spec="entitySpec"
                :preview-rows="entityPreviewData"
                :mapping-data="entityMappingData"
                :loading="loading || mappingIsLoading"
                :selection-descriptor="manifestResult?.status === 'valid' ? manifestResult.manifest.selection : null"
                :match-eligibility="matchEligibility"
                :curation-options="curationOptions"
                :curation-options-error="curationOptionsError"
                :check-name="checkCurationName"
                @manual-link="openManualLinkDialog"
                @remove-saved-entry="openRemoveSavedEntryDialog"
                @find-candidates="withoutStagedDrafts(handleAutoReconcile)"
              />

              <!-- Loading State - Preview Requested -->
              <v-card
                v-else-if="previewIsLoading"
                data-testid="preview-loading"
                variant="outlined"
                class="pa-8 text-center"
              >
                <v-progress-circular indeterminate color="primary" size="48" />
                <h3 class="text-h6 mt-4 mb-2">Loading Preview Rows</h3>
                <p class="text-grey">
                  Shape Shifter is normalizing the entity to build preview rows. This can take a few seconds.
                </p>
              </v-card>

              <!-- Empty State - No Data -->
              <v-card
                v-else-if="selectedEntityHasBusinessKeys && !previewError && !entityPreviewData.length"
                variant="outlined"
                class="pa-8 text-center"
              >
                <v-icon icon="mdi-database-off-outline" size="64" color="grey" />
                <h3 class="text-h6 mt-4 mb-2">No Preview Rows</h3>
                <p class="text-grey">
                  Find candidates to create proposals, or add a manual link by entering its encoded business key and
                  target ID.
                </p>
              </v-card>
            </div>
          </v-window-item>
        </v-window>
      </v-card-text>
    </v-card>

    <ReconciliationHelpDialog v-model="reconciliationHelpDialog" />

    <v-dialog v-model="manualLinkDialog" max-width="600">
      <v-card>
        <v-card-title>Add Manual Link</v-card-title>
        <v-card-subtitle>
          This saves a trusted manual mapping link. It does not check the target ID against SEAD.
        </v-card-subtitle>
        <v-card-text>
          <v-text-field
            v-model="manualLocalKeyValue"
            data-testid="manual-link-key"
            label="Encoded business key"
            placeholder="Enter the encoded local key"
            variant="outlined"
          />
          <v-text-field
            v-model="manualTargetId"
            data-testid="manual-link-target-id"
            label="Target ID"
            inputmode="numeric"
            variant="outlined"
          />
          <v-textarea v-model="manualNotes" label="Notes (optional)" rows="2" variant="outlined" />
          <v-alert v-if="manualLinkError" data-testid="manual-link-error" type="error" variant="tonal">
            {{ manualLinkError }}
          </v-alert>
        </v-card-text>
        <v-card-actions>
          <v-spacer />
          <v-btn variant="text" @click="manualLinkDialog = false">Cancel</v-btn>
          <v-btn
            data-testid="manual-link-submit"
            variant="tonal"
            color="primary"
            :loading="savingManualLink"
            :disabled="savingManualLink"
            @click="saveManualLink"
          >
            Save Manual Link
          </v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>

    <v-dialog v-model="removeSavedEntryDialog" max-width="680">
      <v-card>
        <v-card-title>Remove saved row data</v-card-title>
        <v-card-subtitle v-if="removeSavedEntryRow">
          {{ selectedEntity }}.{{ selectedTarget }} · Key: {{ removeSavedEntryRow.local_key_value }}
        </v-card-subtitle>
        <v-card-text v-if="removeSavedEntryRow">
          <div class="mb-3" data-testid="remove-decision-details">
            <strong>Reconciliation catalog (`shapeshifter.reconciliation.yml`)</strong>
            <div v-if="removeDecisionExists">
              {{ removeSavedEntryRow.status
              }}<span v-if="removeSavedEntryRow.target_id != null">
                · Target ID {{ removeSavedEntryRow.target_id }}</span
              >
              <span v-if="removeSavedEntryRow.candidate_id"> · {{ removeSavedEntryRow.candidate_id }}</span>
            </div>
            <div v-else>No decision is saved for this key.</div>
            <v-alert
              v-if="removeDecisionExists && removeGroupChildCount"
              type="info"
              variant="tonal"
              density="compact"
              class="mt-2"
              data-testid="remove-decision-grouped"
            >
              {{ removeGroupChildCount }} {{ removeGroupChildCount === 1 ? 'row is' : 'rows are' }} grouped under this
              row. Ungroup them and save before clearing this decision.
            </v-alert>
            <div v-if="removeSavedEntryRow.curated_values && Object.keys(removeSavedEntryRow.curated_values).length">
              <strong>New insert values that clearing this decision will remove</strong>
              <ul>
                <li v-for="(value, column) in removeSavedEntryRow.curated_values" :key="column">
                  {{ column }}: {{ value === null ? 'NULL' : value }}
                </li>
              </ul>
            </div>
          </div>
          <div class="mb-3" data-testid="remove-sidecar-details">
            <strong>Mapping sidecar (`shapeshifter.mapping.yml`)</strong>
            <div v-if="removeSidecarLink">
              Link: target ID {{ removeSidecarLink.target_id ?? 'none' }}, source {{ removeSidecarLink.source }}, owner
              {{
                removeSidecarLink.owner
                  ? `${removeSidecarLink.owner.entity_name}.${removeSidecarLink.owner.target_field}`
                  : 'none'
              }}
            </div>
            <div v-if="removeLocalOnlyApproval">
              New approval owned by {{ removeLocalOnlyApproval.owner.entity_name }}.{{
                removeLocalOnlyApproval.owner.target_field
              }}
              <span v-if="removeLocalOnlyApproval.committed_at">
                · committed {{ removeLocalOnlyApproval.committed_at }}</span
              >
            </div>
            <div v-if="removeAlias">
              Alias: grouped under New row {{ removeAlias.parent_key }}, owned by {{ removeAlias.owner.entity_name }}.{{
                removeAlias.owner.target_field
              }}
              <span v-if="removeAlias.committed_at"> · committed {{ removeAlias.committed_at }}</span>
            </div>
            <div v-if="!removeSidecarExists">No sidecar entry is saved for this key.</div>
          </div>
          <p class="text-body-2 mb-3">
            Clearing a decision leaves the sidecar unchanged. Deleting a sidecar entry leaves the decision unchanged; a
            later export may recreate it.
          </p>
          <v-alert v-if="removeSidecarProtected" type="warning" variant="tonal" class="mb-3">
            <template v-if="removeSidecarProtectionStatusKnown">
              This sidecar entry is protected under the server's deletion rules. Confirm its direct deletion.
            </template>
            <template v-else>
              Protection status has not loaded for this target. Confirm direct deletion; the server will still enforce
              its rules.
            </template>
          </v-alert>
          <v-checkbox
            v-if="removeSidecarProtected"
            v-model="confirmProtectedSidecarDeletion"
            data-testid="confirm-protected-sidecar"
            density="compact"
            hide-details
            label="Confirm deletion of the protected sidecar entry"
          />
        </v-card-text>
        <v-card-actions class="flex-wrap">
          <v-btn variant="text" :disabled="removingSavedEntry" @click="removeSavedEntryDialog = false">Cancel</v-btn>
          <v-spacer />
          <v-btn
            data-testid="clear-review-decision"
            variant="tonal"
            :disabled="removingSavedEntry || !removeDecisionClearable"
            :loading="removingSavedEntry"
            @click="removeSavedEntry('decision')"
          >
            Clear decision
          </v-btn>
          <v-btn
            data-testid="delete-sidecar-entry"
            variant="tonal"
            color="warning"
            :disabled="
              removingSavedEntry || !removeSidecarExists || (removeSidecarProtected && !confirmProtectedSidecarDeletion)
            "
            :loading="removingSavedEntry"
            @click="removeSavedEntry('sidecar')"
          >
            Delete sidecar mapping
          </v-btn>
          <v-btn
            data-testid="clear-both-entries"
            variant="tonal"
            color="error"
            :disabled="
              removingSavedEntry ||
              !removeDecisionClearable ||
              !removeSidecarExists ||
              (removeSidecarProtected && !confirmProtectedSidecarDeletion)
            "
            :loading="removingSavedEntry"
            @click="removeSavedEntry('both')"
          >
            Clear both
          </v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>

    <v-dialog :model-value="pendingAction !== null" max-width="520" persistent>
      <v-card data-testid="staged-drafts-dialog">
        <v-card-title>Unsaved decisions</v-card-title>
        <v-card-text>
          {{ stagedCount }} staged {{ stagedCount === 1 ? 'decision is' : 'decisions are' }} not saved. Save or discard
          {{ stagedCount === 1 ? 'it' : 'them' }} before continuing.
        </v-card-text>
        <v-card-actions class="flex-wrap">
          <v-btn
            data-testid="staged-drafts-cancel"
            variant="text"
            :disabled="savingDrafts"
            @click="pendingAction = null"
          >
            Cancel
          </v-btn>
          <v-spacer />
          <v-btn
            data-testid="staged-drafts-discard"
            variant="tonal"
            color="error"
            :disabled="savingDrafts || reviewSaving"
            @click="discardAndContinue"
          >
            Discard and continue
          </v-btn>
          <v-btn
            data-testid="staged-drafts-save"
            variant="tonal"
            color="primary"
            :loading="savingDrafts || reviewSaving"
            :disabled="savingDrafts || reviewSaving"
            @click="saveAndContinue"
          >
            Save and continue
          </v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>

    <!-- Result Snackbar -->
    <v-snackbar v-model="showResultSnackbar" :color="resultColor" timeout="5000">
      {{ resultMessage }}
      <template #actions>
        <v-btn variant="text" @click="showResultSnackbar = false">Close</v-btn>
      </template>
    </v-snackbar>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, watch, onMounted, nextTick } from 'vue'
import { useReconciliationStore } from '@/stores/reconciliation'
import { storeToRefs } from 'pinia'
import ReconciliationHelpDialog from './ReconciliationHelpDialog.vue'
import ReconciliationReview from './ReconciliationReview.vue'
import SpecificationsList from './SpecificationsList.vue'
import YamlEditor from '@/components/common/YamlEditor.vue'
import type {
  ExportToMappingResult,
  AutoReconcileResult,
  CurationOptionsResponse,
  MappingEntityResponse,
  MappingAlias,
  MappingLink,
  MappingLocalOnlyApproval,
  ReconciliationManifestResult,
  ReconciliationPreviewRow,
  SelectionRecord,
} from '@/types/reconciliation'
import { getReconciliationCompatibility, parseReconciliationManifest } from '@/utils/reconciliationManifest'
import { hasCatalogEntry } from '@/utils/reconciliationDecision'
import yaml from 'js-yaml'

interface Props {
  projectName: string
}

const props = defineProps<Props>()

// Store
const reconciliationStore = useReconciliationStore()
const {
  reconciliationConfig,
  loading,
  reconcilableEntities,
  previewData,
  previewErrors,
  mappingData,
  mappingErrors,
  mappingLoading,
  getEntityTargets,
  specifications,
} = storeToRefs(reconciliationStore)

// Local state
const activeTab = ref<string>('configuration') // Tab state: configuration, reconcile
const selectedEntity = ref<string | null>(null)
const selectedTarget = ref<string | null>(null) // Selected target field
/** The selected entity name as a heading, for example `feature_type` becomes "FEATURE TYPE". */
const entityHeading = computed(() => (selectedEntity.value ?? '').replace(/_/g, ' ').toUpperCase())
const autoAcceptThreshold = ref<number>(95) // User-adjustable threshold (percentage)
const showResultSnackbar = ref(false)
const resultMessage = ref('')
const resultColor = ref('success')
const curationOptions = ref<CurationOptionsResponse | null>(null)
const curationOptionsError = ref<string | null>(null)
const serviceStatus = ref<{ status: string; service_name?: string; error?: string } | null>(null)
const manifestResult = ref<ReconciliationManifestResult | null>(null)
const availableEntityTypes = ref<number>(0)
const autoReconcileResult = ref<AutoReconcileResult | null>(null)
const autoReconcileError = ref<string | null>(null)
const showCandidateSearchSummary = ref(false)
const showCandidateSearchDetails = ref(false)
const reconciliationHelpDialog = ref(false)
const manualLinkDialog = ref(false)
const manualLocalKeyValue = ref('')
const manualTargetId = ref('')
const manualNotes = ref('')
const manualLinkError = ref<string | null>(null)
const savingManualLink = ref(false)
const previewLoadingKey = ref<string | null>(null)
const removeSavedEntryDialog = ref(false)
const removeSavedEntryRow = ref<ReconciliationPreviewRow | null>(null)
const confirmProtectedSidecarDeletion = ref(false)
const removingSavedEntry = ref(false)
// The review workspace replaces the single view for the current specification until the
// reviewer falls back to it.

// YAML Editor state
const yamlContent = ref('')
const yamlModified = ref(false)
const yamlError = ref<string | null>(null)
const savingYaml = ref(false)

// Computed
const entityTargets = computed(() => {
  if (!selectedEntity.value) return []
  return getEntityTargets.value(selectedEntity.value)
})

function thresholdPercent(value: number | undefined): number {
  return Math.round((value ?? 0) * 100)
}

const entitySpec = computed(() => {
  if (!selectedEntity.value || !selectedTarget.value || !reconciliationConfig.value) return null
  const entityConfigs = reconciliationConfig.value.entities[selectedEntity.value]
  if (!entityConfigs) return null
  return entityConfigs[selectedTarget.value] || null
})

const selectedSpecification = computed(() =>
  specifications.value.find(
    (specification) =>
      specification.entity_name === selectedEntity.value && specification.target_field === selectedTarget.value
  )
)

const selectedEntityHasBusinessKeys = computed(() => selectedSpecification.value?.has_business_keys !== false)

const businessKeysWarning = computed(
  () =>
    `Entity '${selectedEntity.value}' has no business keys configured. Add one or more 'keys' to the entity in the project configuration before running reconciliation.`
)

const matchEligibility = computed(() => {
  const compatibility = getReconciliationCompatibility(
    manifestResult.value,
    entitySpec.value?.remote?.service_type,
    entitySpec.value?.property_mappings ?? {}
  )
  if (selectedEntityHasBusinessKeys.value) return compatibility
  return { ...compatibility, canMatch: false, message: businessKeysWarning.value }
})

watch(matchEligibility, (eligibility) => {
  if (!eligibility.canMatch) {
    autoReconcileError.value = null
    autoReconcileResult.value = null
  }
})

const entityPreviewData = computed(() => {
  if (!selectedEntity.value || !selectedTarget.value) return []
  return previewData.value[props.projectName]?.[selectedEntity.value]?.[selectedTarget.value] || []
})

/** One-line candidate-search result; row errors stay behind the Details toggle. */
const candidateSearchSummary = computed(() => {
  const result = autoReconcileResult.value
  if (!result) return ''
  const parts = [
    `${result.total} rows considered`,
    `${result.proposed} ${result.proposed === 1 ? 'proposal' : 'proposals'} updated`,
    `${result.unmatched} with no candidates`,
  ]
  if (result.errors.length) {
    parts.push(`${result.errors.length} ${result.errors.length === 1 ? 'row needs' : 'rows need'} attention`)
  }
  return `Candidate search: ${parts.join(', ')}.`
})

const workspaceKey = computed(() => JSON.stringify([props.projectName, selectedEntity.value, selectedTarget.value]))

const previewError = computed(() => {
  if (!selectedEntity.value || !selectedTarget.value) return null
  return previewErrors.value[props.projectName]?.[selectedEntity.value]?.[selectedTarget.value] ?? null
})

// True only while the preview request for the current selection is running.
const previewIsLoading = computed(
  () => previewLoadingKey.value !== null && previewLoadingKey.value === currentPreviewKey()
)

const entityMappingData = computed<MappingEntityResponse | null>(() => {
  if (!selectedEntity.value) return null
  return mappingData.value[props.projectName]?.[selectedEntity.value] ?? null
})

const mappingError = computed(() => {
  if (!selectedEntity.value) return null
  return mappingErrors.value[props.projectName]?.[selectedEntity.value] ?? null
})

const mappingIsLoading = computed(() => {
  if (!selectedEntity.value) return false
  return mappingLoading.value[props.projectName]?.[selectedEntity.value] ?? false
})

const removeDecisionExists = computed(() =>
  hasCatalogEntry(removeSavedEntryRow.value?.status, removeSavedEntryRow.value?.notes)
)

const removeGroupChildCount = computed(() => removeSavedEntryRow.value?.group_child_keys?.length ?? 0)

/** The decision of a row with grouped rows cannot be cleared until they are ungrouped. */
const removeDecisionClearable = computed(() => removeDecisionExists.value && removeGroupChildCount.value === 0)

const removeSidecarLink = computed<MappingLink | undefined>(() => {
  const key = removeSavedEntryRow.value?.local_key_value
  return key ? entityMappingData.value?.links[key] : undefined
})

const removeLocalOnlyApproval = computed<MappingLocalOnlyApproval | undefined>(() => {
  const key = removeSavedEntryRow.value?.local_key_value
  return key ? entityMappingData.value?.local_only_approvals?.[key] : undefined
})

const removeAlias = computed<MappingAlias | undefined>(() => {
  const key = removeSavedEntryRow.value?.local_key_value
  return key ? entityMappingData.value?.aliases?.[key] : undefined
})

const removeSidecarExists = computed(() =>
  Boolean(removeSidecarLink.value || removeLocalOnlyApproval.value || removeAlias.value)
)

const removeSidecarProtectionStatusKnown = computed(() =>
  Boolean(selectedTarget.value && entityMappingData.value?.protection_target_field === selectedTarget.value)
)

const removeSidecarProtected = computed(() => {
  if (!removeSidecarExists.value) return false
  if (!removeSidecarProtectionStatusKnown.value) return true
  return Boolean(
    removeSidecarLink.value?.protected || removeLocalOnlyApproval.value?.protected || removeAlias.value?.protected
  )
})

// Methods
function handleReconcileSpec(entityName: string, targetField: string) {
  selectedEntity.value = entityName
  selectedTarget.value = targetField
  activeTab.value = 'reconcile'
}

function getApiErrorMessage(error: unknown, fallback: string): string {
  if (error instanceof Error && error.message) return error.message
  if (typeof error === 'object' && error !== null && 'response' in error) {
    const response = (error as { response?: { data?: { detail?: unknown } } }).response
    const detail = response?.data?.detail
    if (typeof detail === 'string') return detail
    if (typeof detail === 'object' && detail !== null && 'message' in detail && typeof detail.message === 'string') {
      return detail.message
    }
  }
  return fallback
}

async function handleAutoReconcile() {
  if (!selectedEntity.value || !selectedTarget.value) return

  autoReconcileError.value = null
  autoReconcileResult.value = null
  showCandidateSearchSummary.value = false
  showCandidateSearchDetails.value = false
  if (!matchEligibility.value.canMatch) {
    autoReconcileError.value = matchEligibility.value.message ?? 'Reconciliation compatibility could not be verified.'
    return
  }

  try {
    const thresholdDecimal = autoAcceptThreshold.value / 100
    autoReconcileResult.value = await reconciliationStore.autoReconcile(
      props.projectName,
      selectedEntity.value,
      selectedTarget.value,
      thresholdDecimal,
      entitySpec.value?.review_threshold
    )
    showCandidateSearchSummary.value = true

    const previewKey = currentPreviewKey()
    try {
      await reconciliationStore.loadPreviewData(props.projectName, selectedEntity.value, selectedTarget.value)
      if (previewKey === currentPreviewKey()) previewLoadedKey = previewKey
    } catch (previewLoadError) {
      console.error('[ReconciliationView] Candidate search succeeded but preview reload failed:', previewLoadError)
    }

    resultMessage.value = `Candidate search considered ${autoReconcileResult.value.total} rows; ${autoReconcileResult.value.proposed} proposals updated and ${autoReconcileResult.value.unmatched} rows had no candidates.`
    resultColor.value = 'success'
    showResultSnackbar.value = true

    if (entityPreviewData.value.length > 0) {
      activeTab.value = 'reconcile'
    }
  } catch (e: any) {
    autoReconcileError.value = getApiErrorMessage(e, 'The matching request could not be completed.')
    resultMessage.value = `Candidate search failed: ${autoReconcileError.value}`
    resultColor.value = 'error'
    showResultSnackbar.value = true
  }
}

/** What an export wrote for grouped rows, or nothing when it wrote nothing for them. */
function groupExportSummary(result: ExportToMappingResult): string {
  const { exported_child_links: links = 0, exported_aliases: aliases = 0, removed_aliases: removed = 0 } = result
  if (!links && !aliases && !removed) return ''
  return ` Grouped rows: ${links} link(s) exported; ${aliases} alias(es) recorded; ${removed} stale alias(es) removed.`
}

async function handleExportToMapping() {
  if (!selectedEntity.value || !selectedTarget.value || !selectedEntityHasBusinessKeys.value) return

  try {
    const entityName = selectedEntity.value
    const targetField = selectedTarget.value
    const result = await reconciliationStore.exportToMapping(props.projectName, entityName, targetField)
    const newApprovalCount = result.exported_local_only_approvals
    const removedNewApprovalCount = result.removed_local_only_approvals
    const summary =
      `${result.exported} link(s) exported; ${result.removed} stale link(s) removed; ` +
      `${newApprovalCount} New-row approval${newApprovalCount === 1 ? '' : 's'} recorded; ` +
      `${removedNewApprovalCount} stale New-row approval${removedNewApprovalCount === 1 ? '' : 's'} removed; ` +
      `${result.skipped_manual} protected link(s) skipped.` +
      groupExportSummary(result)

    try {
      await reconciliationStore.loadMappingData(props.projectName, entityName, targetField)
    } catch (refreshError) {
      resultMessage.value =
        `${summary} Export succeeded, but mapping status could not be refreshed: ` +
        getApiErrorMessage(refreshError, 'The mapping sidecar could not be reloaded.')
      resultColor.value = 'error'
      showResultSnackbar.value = true
      return
    }

    const rejected = result.outcomes
      .filter((outcome) => outcome.outcome === 'not_found' || outcome.outcome === 'invalid_candidate')
      .map((outcome) => `${outcome.local_key_value}: ${outcome.reason ?? outcome.outcome}`)
    const unverified = result.outcomes
      .filter((outcome) => outcome.outcome === 'unverified')
      .map((outcome) => `${outcome.local_key_value}: ${outcome.reason ?? 'Verification is still needed.'}`)
    const details = [
      rejected.length ? `Not exported: ${rejected.join('; ')}` : '',
      unverified.length ? `Unverified: ${unverified.join('; ')}` : '',
    ].filter(Boolean)

    resultMessage.value = details.length ? `${summary} ${details.join(' ')}` : summary
    resultColor.value = details.length ? 'warning' : 'success'
  } catch (error) {
    resultMessage.value = `Reconciliation export failed: ${getApiErrorMessage(error, 'The export could not be completed.')}`
    resultColor.value = 'error'
  }
  showResultSnackbar.value = true
}

const review = ref<InstanceType<typeof ReconciliationReview> | null>(null)
/** The toolbar element that shows the save controls of the review view. */
const saveToolbar = ref<HTMLElement | null>(null)
/** The toolbar element that shows the control hiding the decision pane. */
const paneToggleToolbar = ref<HTMLElement | null>(null)
/** An action waiting for the reviewer to save or discard the staged decisions. */
const pendingAction = ref<(() => Promise<void>) | null>(null)
const savingDrafts = ref(false)
const stagedCount = computed(() => review.value?.unsavedCount ?? 0)
/** True while the review saves, including a save started from its own Save button. */
const reviewSaving = computed(() => review.value?.saving ?? false)

/**
 * Run `action` now, or ask first when decisions are staged or being saved: it would work from the saved
 * decisions only.
 */
function withoutStagedDrafts(action: () => Promise<void>) {
  if (stagedCount.value > 0 || reviewSaving.value) pendingAction.value = action
  else void action()
}

async function saveAndContinue() {
  const action = pendingAction.value
  if (!action || savingDrafts.value || reviewSaving.value) return
  savingDrafts.value = true
  let saved = false
  try {
    // A save that finished while the dialog was open can have left nothing to save.
    saved = stagedCount.value === 0 || Boolean(await review.value?.save())
  } finally {
    savingDrafts.value = false
    // A failed save or a conflict is reported by the view behind this dialog.
    pendingAction.value = null
  }
  if (saved) await action()
}

async function discardAndContinue() {
  const action = pendingAction.value
  if (!action || reviewSaving.value) return
  pendingAction.value = null
  review.value?.discardAll()
  await action()
}

function openManualLinkDialog(row?: ReconciliationPreviewRow) {
  manualLocalKeyValue.value = row?.local_key_value ?? ''
  manualTargetId.value = ''
  manualNotes.value = ''
  manualLinkError.value = null
  manualLinkDialog.value = true
}

function openRemoveSavedEntryDialog(row: ReconciliationPreviewRow) {
  removeSavedEntryRow.value = row
  confirmProtectedSidecarDeletion.value = false
  removeSavedEntryDialog.value = true
}

type SavedEntryRemoval = 'decision' | 'sidecar' | 'both'

async function removeSavedEntry(action: SavedEntryRemoval) {
  const row = removeSavedEntryRow.value
  const entityName = selectedEntity.value
  const targetField = selectedTarget.value
  const key = row?.local_key_value
  if (!row || !entityName || !targetField || !key || removingSavedEntry.value) return

  const removeDecision = action === 'decision' || action === 'both'
  const removeSidecar = action === 'sidecar' || action === 'both'
  if (removeDecision && !removeDecisionClearable.value) return
  if (removeSidecar && !removeSidecarExists.value) return
  if (removeSidecar && removeSidecarProtected.value && !confirmProtectedSidecarDeletion.value) return

  removingSavedEntry.value = true
  const failures: string[] = []
  let decisionDeleted = false
  let sidecarDeleted = false
  try {
    if (removeDecision) {
      try {
        if (row.status === 'local-only') {
          await reconciliationStore.deleteReviewDecision(
            props.projectName,
            entityName,
            targetField,
            key,
            row.curated_values ?? {}
          )
        } else {
          await reconciliationStore.deleteReviewDecision(props.projectName, entityName, targetField, key)
        }
        decisionDeleted = true
      } catch (error) {
        failures.push(`Decision remains: ${getApiErrorMessage(error, 'the decision could not be cleared')}`)
      }
    }
    if (removeSidecar) {
      try {
        const result = await reconciliationStore.deleteMappingEntry(
          props.projectName,
          entityName,
          key,
          targetField,
          confirmProtectedSidecarDeletion.value
        )
        sidecarDeleted = result.deleted_link || result.deleted_local_only_approval || Boolean(result.deleted_alias)
        if (!sidecarDeleted) failures.push('Sidecar mapping remains: no entry was deleted.')
      } catch (error) {
        failures.push(`Sidecar mapping remains: ${getApiErrorMessage(error, 'the entry could not be deleted')}`)
      }
    }

    const refreshes: Promise<unknown>[] = []
    if (decisionDeleted) {
      refreshes.push(reconciliationStore.loadEntityResolutionCatalog(props.projectName))
      refreshes.push(reconciliationStore.loadPreviewData(props.projectName, entityName, targetField))
    }
    if (sidecarDeleted) refreshes.push(reconciliationStore.loadMappingData(props.projectName, entityName, targetField))
    if (refreshes.length) {
      const results = await Promise.allSettled(refreshes)
      if (results.some((result) => result.status === 'rejected')) {
        failures.push('Saved changes were made, but the row could not be fully refreshed.')
      }
    }

    if (decisionDeleted) {
      // The view compares staged decisions with the saved ones, which just changed.
      await nextTick()
      review.value?.decisionCleared(key)
    }

    const decisionResult = removeDecision ? (decisionDeleted ? 'cleared' : 'remains') : 'unchanged'
    const sidecarResult = removeSidecar ? (sidecarDeleted ? 'deleted' : 'remains') : 'unchanged'
    resultMessage.value = `Review decision ${decisionResult}; sidecar mapping ${sidecarResult}.${failures.length ? ` ${failures.join(' ')}` : ''}`
    resultColor.value = failures.length ? 'warning' : 'success'
    showResultSnackbar.value = true
    removeSavedEntryDialog.value = false
  } finally {
    removingSavedEntry.value = false
  }
}

async function saveManualLink() {
  if (!selectedEntity.value) {
    manualLinkError.value = 'Select an entity before adding a manual link.'
    return
  }
  const key = manualLocalKeyValue.value.trim()
  if (!key) {
    manualLinkError.value = 'Enter the encoded business key.'
    return
  }
  const targetText = manualTargetId.value.trim()
  if (!/^(0|[1-9]\d*)$/.test(targetText)) {
    manualLinkError.value = 'Enter a whole-number target ID, 0 or higher.'
    return
  }
  const targetId = Number(targetText)
  if (!Number.isSafeInteger(targetId)) {
    manualLinkError.value = 'The target ID is outside the supported integer range.'
    return
  }

  savingManualLink.value = true
  manualLinkError.value = null
  try {
    await reconciliationStore.putManualMapping(
      props.projectName,
      selectedEntity.value,
      key,
      targetId,
      manualNotes.value.trim() || undefined,
      selectedTarget.value ?? undefined
    )
    manualLinkDialog.value = false
    resultMessage.value = `Manual link saved for key ${key}; target ID ${targetId} is effective after normalization.`
    resultColor.value = 'success'
    showResultSnackbar.value = true
  } catch (e: any) {
    manualLinkError.value = e.message || 'The manual link could not be saved.'
    resultMessage.value = `Manual link failed: ${manualLinkError.value}`
    resultColor.value = 'error'
    showResultSnackbar.value = true
  } finally {
    savingManualLink.value = false
  }
}

async function checkServiceHealth() {
  try {
    serviceStatus.value = await reconciliationStore.checkServiceHealth()
  } catch (error: unknown) {
    console.error('Failed to check reconciliation service health:', error)
    serviceStatus.value = { status: 'offline', error: getApiErrorMessage(error, 'Health check failed.') }
  }

  try {
    manifestResult.value = parseReconciliationManifest(await reconciliationStore.getServiceManifest())
    availableEntityTypes.value =
      manifestResult.value.status === 'valid' ? manifestResult.value.manifest.supportedTypes.length : 0
    if (manifestResult.value.status === 'error') {
      console.error('Failed to validate reconciliation service manifest:', manifestResult.value.error)
    }
  } catch (error: unknown) {
    console.error('Failed to load reconciliation service manifest:', error)
    manifestResult.value = {
      status: 'error',
      error: getApiErrorMessage(error, 'The service manifest could not be loaded.'),
    }
    availableEntityTypes.value = 0
  }
}

async function loadYamlContent() {
  try {
    if (!reconciliationStore.reconciliationConfig) {
      await reconciliationStore.loadEntityResolutionCatalog(props.projectName)
    }
    yamlContent.value = yaml.dump(reconciliationStore.reconciliationConfig, { indent: 2, lineWidth: 120 })
    yamlModified.value = false
    yamlError.value = null
  } catch (e: any) {
    console.error('Failed to load YAML:', e)
    yamlError.value = `Failed to load YAML: ${e.message}`
  }
}

async function reloadYaml() {
  await loadYamlContent()
}

async function saveYaml() {
  savingYaml.value = true
  yamlError.value = null

  try {
    // Parse YAML to validate
    // const parsedConfig = yaml.load(yamlContent.value)

    // Save the config
    await reconciliationStore.saveEntityResolutionCatalogRaw(props.projectName, yamlContent.value)

    // Reload specifications to reflect changes
    await reconciliationStore.loadSpecifications(props.projectName)

    yamlModified.value = false
    resultMessage.value = 'Reconciliation configuration saved successfully'
    resultColor.value = 'success'
    showResultSnackbar.value = true
  } catch (e: any) {
    console.error('Failed to save YAML:', e)
    yamlError.value = `Failed to save: ${e.message}`
    resultMessage.value = `Failed to save YAML: ${e.message}`
    resultColor.value = 'error'
    showResultSnackbar.value = true
  } finally {
    savingYaml.value = false
  }
}

// Load project on mount
onMounted(async () => {
  try {
    console.log('[ReconciliationView] Mounted with project:', props.projectName)

    // The health check and manifest come from the reconciliation service and can be slow.
    // Start them without holding back the specification list; checkServiceHealth handles its own errors.
    const serviceCheck = checkServiceHealth()

    // This is the only place the specification list is loaded when the tab opens.
    await Promise.all([
      reconciliationStore.loadEntityResolutionCatalog(props.projectName),
      reconciliationStore.loadSpecifications(props.projectName),
    ])

    // Load YAML content
    await loadYamlContent()

    // Auto-select first entity if available
    if (reconcilableEntities.value.length > 0) {
      selectedEntity.value = reconcilableEntities.value[0] ?? null
    } else {
      console.warn('[ReconciliationView] No reconcilable entities found')
    }

    await serviceCheck
  } catch (e: any) {
    console.error('[ReconciliationView] Failed to load reconciliation config:', e)
    resultMessage.value = `Failed to load reconciliation config: ${e.message || e.response?.data?.detail || 'Unknown error'}`
    resultColor.value = 'error'
    showResultSnackbar.value = true
  }
})

// Watch for project changes
watch(
  () => props.projectName,
  async (newProjectName) => {
    if (newProjectName) {
      selectedEntity.value = null
      await Promise.all([
        reconciliationStore.loadEntityResolutionCatalog(newProjectName),
        reconciliationStore.loadSpecifications(newProjectName),
      ])
      await loadYamlContent()
    }
  }
)

// Watch for tab changes to reload YAML when switching to YAML tab
watch(activeTab, async (newTab) => {
  if (newTab === 'yaml') {
    // Load YAML content if not already loaded or not modified
    if (!yamlContent.value || !yamlModified.value) {
      await loadYamlContent()
    }
  }
})

// Watch for entity changes and auto-select first target
watch(
  selectedEntity,
  (newEntity) => {
    if (!newEntity) {
      selectedTarget.value = null
      return
    }
    // Keep a target that belongs to this entity. The review entry point selects an
    // entity and a target together, so the first target must not overwrite it.
    if (selectedTarget.value && entityTargets.value.includes(selectedTarget.value)) return
    selectedTarget.value = entityTargets.value[0] || null
  },
  { immediate: true }
)

watch(
  [() => props.projectName, selectedEntity, selectedTarget, selectedEntityHasBusinessKeys],
  async ([projectName, entityName, targetField, hasBusinessKeys]) => {
    if (!projectName || !entityName || !hasBusinessKeys) return
    try {
      await reconciliationStore.loadMappingData(projectName, entityName, targetField ?? undefined)
    } catch (e) {
      console.error('[ReconciliationView] Failed to load mapping sidecar:', e)
    }
  },
  { immediate: true }
)

// Load preview data only while the review tab is open. Loading it on mount runs a
// full entity normalization for a result the operator may never look at.
let previewLoadedKey = ''
let previewInFlightKey: string | null = null

function currentPreviewKey(): string {
  return JSON.stringify([props.projectName, selectedEntity.value, selectedTarget.value])
}

function reportPreviewFailure(e: any) {
  console.error('[ReconciliationView] Failed to load preview data:', e)
  resultMessage.value = `Failed to load preview data: ${e.message}`
  resultColor.value = 'error'
  showResultSnackbar.value = true
}

async function checkCurationName(
  name: string
): Promise<{ coverage: 'complete' | 'limited' | 'unavailable'; duplicate: boolean; message: string }> {
  const entityName = selectedEntity.value
  const targetField = selectedTarget.value
  if (!entityName || !targetField) {
    return { coverage: 'unavailable', duplicate: false, message: 'Select a specification to check this name.' }
  }

  try {
    const capabilities = await reconciliationStore.loadSelectionCapabilities(props.projectName, entityName, targetField)
    if (capabilities.type.browse_supported) {
      try {
        const browse = await reconciliationStore.browseSelection(props.projectName, entityName, targetField)
        const duplicate = browse.items.some((record: SelectionRecord) => record.name === name)
        return {
          coverage: 'complete',
          duplicate,
          message: duplicate
            ? 'An exact name was found in the complete Authority Service list.'
            : 'No exact name was found in the complete Authority Service list.',
        }
      } catch {
        // A bounded ranked search can still provide an advisory match when full browse is too large.
      }
    }

    if (name.trim().toLowerCase().startsWith('id:')) {
      return {
        coverage: 'unavailable',
        duplicate: false,
        message: 'The name check was skipped because id: uses identifier-search syntax, not a literal-name query.',
      }
    }
    if (!capabilities.type.search_supported) {
      return {
        coverage: 'unavailable',
        duplicate: false,
        message: 'The Authority Service does not support a name search for this target type.',
      }
    }
    const limit = Math.min(capabilities.type.interactive_search_max_results ?? 20, 50)
    if (limit < 1) {
      return {
        coverage: 'unavailable',
        duplicate: false,
        message: 'The Authority Service advertises no search results.',
      }
    }
    const search = await reconciliationStore.searchSelection(props.projectName, entityName, targetField, {
      query: name,
      limit,
    })
    const duplicate = search.items.some((record: SelectionRecord) => record.name === name)
    return {
      coverage: 'limited',
      duplicate,
      message: duplicate
        ? `An exact name was found among the first ${limit} ranked results.`
        : `No exact name was found among the first ${limit} ranked results; coverage is limited.`,
    }
  } catch (error) {
    return {
      coverage: 'unavailable',
      duplicate: false,
      message: `The Authority Service name check is unavailable: ${getApiErrorMessage(error, 'request failed')}`,
    }
  }
}

/** Request the preview once per selection, and only for the review tab. */
async function ensurePreviewLoaded() {
  if (activeTab.value !== 'reconcile') return
  if (!selectedEntity.value || !selectedTarget.value || !entitySpec.value) return
  if (!selectedEntityHasBusinessKeys.value) return

  const key = currentPreviewKey()
  if (key === previewLoadedKey || key === previewInFlightKey) return

  previewInFlightKey = key
  previewLoadingKey.value = key
  curationOptions.value = reconciliationStore.getCurationOptions(
    props.projectName,
    selectedEntity.value,
    selectedTarget.value
  )
  curationOptionsError.value = null
  try {
    await Promise.all([
      reconciliationStore.loadPreviewData(props.projectName, selectedEntity.value, selectedTarget.value),
      reconciliationStore
        .loadCurationOptions(props.projectName, selectedEntity.value, selectedTarget.value)
        .then((options) => {
          if (key === currentPreviewKey()) curationOptions.value = options
        })
        .catch((error: unknown) => {
          if (key !== currentPreviewKey()) return
          curationOptionsError.value = getApiErrorMessage(error, 'the curation options could not be loaded')
          resultMessage.value = `New-value curation controls could not be loaded: ${curationOptionsError.value}`
          resultColor.value = 'error'
          showResultSnackbar.value = true
        }),
    ])
    // A newer selection may have started while this request ran; only record the
    // loaded key if the operator is still looking at the same selection.
    if (key === currentPreviewKey()) previewLoadedKey = key
  } catch (e: any) {
    if (key === currentPreviewKey()) reportPreviewFailure(e)
  } finally {
    if (previewInFlightKey === key) previewInFlightKey = null
    if (previewLoadingKey.value === key) previewLoadingKey.value = null
  }
}

watch(
  [selectedEntity, selectedTarget],
  ([newEntity, newTarget]) => {
    autoReconcileResult.value = null
    autoReconcileError.value = null

    // Sync slider with entity spec threshold when target changes (convert decimal to percentage)
    if (newEntity && newTarget && entitySpec.value?.auto_accept_threshold) {
      autoAcceptThreshold.value = Math.round(entitySpec.value.auto_accept_threshold * 100)
    }

    void ensurePreviewLoaded()
  },
  { immediate: true }
)

// Load the preview the first time the review tab is opened.
watch(activeTab, () => {
  void ensurePreviewLoaded()
})

// A project change invalidates the loaded preview.
watch(
  () => props.projectName,
  () => {
    previewLoadedKey = ''
    previewInFlightKey = null
    previewLoadingKey.value = null
    curationOptions.value = null
    curationOptionsError.value = null
  }
)
</script>

<style scoped>
.gap-2 {
  gap: 0.5rem;
}

.reconciliation-tabs {
  flex: 1 1 32rem;
  min-width: 0;
}

.reconciliation-status {
  flex: 0 0 auto;
}

.reconcile-toolbar {
  gap: 8px;
}

/* Lines around the save controls: before them once the review view has filled them in, and before the export. */
.reconcile-toolbar-save:not(:empty),
.reconcile-toolbar-export {
  border-left: 1px solid rgba(var(--v-border-color), var(--v-border-opacity));
  padding-left: 8px;
}
</style>
