<template>
  <v-card>
    <v-card-title class="text-right">
      {{ selectedIngester?.name || 'Dispatch Workflow' }}
    </v-card-title>

    <v-card-text>
      <v-alert v-if="!selectedIngesterAllowed" type="info" variant="tonal" class="mb-4">
        Select a target workflow from the list below to configure dispatch settings.
      </v-alert>

      <FieldTooltip v-if="availableIngesters.length > 0" text="Choose the target ingestion workflow" class="mb-4">
        <v-select
          v-model="selectedIngesterKey"
          :items="availableIngesters"
          item-title="name"
          item-value="key"
          label="Select Workflow *"
          prepend-icon="mdi-send"
        />
      </FieldTooltip>

      <v-form v-if="selectedIngesterAllowed" ref="formRef" v-model="formValid">
        <FieldTooltip v-if="!isSeadChangeRequest" text="Path to the Excel file to ingest">
          <v-text-field
            v-model="form.source"
            label="Source File Path *"
            :rules="[rules.required]"
            prepend-icon="mdi-file-excel"
          />
        </FieldTooltip>

        <template v-if="isSeadChangeRequest">
          <FieldTooltip :text="submissionNameHelp" class="mt-4">
            <v-text-field
              v-model="form.submission_name"
              label="Submission Name *"
              :rules="[rules.required]"
              prepend-icon="mdi-tag"
            />
          </FieldTooltip>

          <v-row class="my-0">
            <v-col cols="12" sm="4" class="py-0">
              <FieldTooltip
                text="Local date and time, YYYY-MM-DD HH:MM:SS. Keep it the same when you rerun the same submission."
              >
                <v-text-field
                  v-model="seadChangeRequest.timestamp"
                  label="Dispatch Timestamp *"
                  :rules="[rules.required, rules.submissionTimestamp]"
                  prepend-icon="mdi-calendar-clock"
                />
              </FieldTooltip>
            </v-col>
            <v-col cols="12" sm="8" class="py-0">
              <FieldTooltip text="The datatype must match the approved SEAD change-control values">
                <v-select
                  v-model="seadChangeRequest.datatype"
                  :items="approvedDatatypes"
                  label="Approved Datatype *"
                  :rules="[rules.required]"
                  prepend-icon="mdi-shape"
                />
              </FieldTooltip>
            </v-col>
          </v-row>

          <FieldTooltip :text="identifierHelp">
            <v-text-field
              v-model="seadChangeRequest.identifier"
              label="Submission Identifier *"
              :rules="[rules.required, rules.submissionIdentifier]"
              prepend-icon="mdi-identifier"
            />
          </FieldTooltip>

          <FieldTooltip :text="descriptionHelp">
            <v-textarea
              v-model="seadChangeRequest.description"
              label="Description"
              :rules="[rules.singleLineDescription]"
              prepend-icon="mdi-text"
              rows="2"
              auto-grow
            />
          </FieldTooltip>

          <v-row class="my-0">
            <v-col cols="12" sm="4" class="py-0">
              <FieldTooltip text="Optional change-control issue ID or URL used in SQL headers and metadata">
                <v-text-field v-model="seadChangeRequest.issue_identifier" label="Issue ID" prepend-icon="mdi-pound" />
              </FieldTooltip>
            </v-col>
            <v-col cols="12" sm="8" class="py-0">
              <FieldTooltip text="Optional author name written into generated package headers">
                <v-text-field v-model="seadChangeRequest.author" label="Author" prepend-icon="mdi-account" />
              </FieldTooltip>
            </v-col>
          </v-row>

          <FieldTooltip
            text="The files to create after a successful run. Context Help in the left sidebar describes each choice."
          >
            <v-select
              v-model="deployStrategy"
              :items="DEPLOY_STRATEGIES"
              item-title="title"
              item-value="value"
              label="Deploy Output *"
              prepend-icon="mdi-package-variant-closed"
            />
          </FieldTooltip>
        </template>

        <template v-else>
          <FieldTooltip text="Unique name for this submission" class="mt-4">
            <v-text-field
              v-model="form.submission_name"
              label="Submission Name *"
              :rules="[rules.required]"
              prepend-icon="mdi-tag"
            />
          </FieldTooltip>

          <FieldTooltip text="Type of data (for example 'dendro', 'ceramics', 'adna')">
            <v-text-field
              v-model="form.data_types"
              label="Data Types *"
              :rules="[rules.required]"
              prepend-icon="mdi-shape"
            />
          </FieldTooltip>
        </template>

        <template v-if="!isSeadChangeRequest">
          <v-alert v-if="targetDataSourceName" type="info" variant="tonal" density="compact" class="mt-4">
            <div class="text-caption">
              <strong>Target Database:</strong> {{ targetDataSourceName }}
              <span v-if="targetDataSourceInfo">
                <span v-if="targetDataSourceInfo.host">
                  • {{ targetDataSourceInfo.host
                  }}{{ targetDataSourceInfo.port ? ':' + targetDataSourceInfo.port : '' }}
                </span>
                <span v-if="targetDataSourceInfo.database || targetDataSourceInfo.dbname">
                  • {{ targetDataSourceInfo.database || targetDataSourceInfo.dbname }}
                </span>
              </span>
            </div>
            <div v-if="!targetDataSourceInfo" class="text-caption error--text mt-1">
              ⚠️ Data source "{{ targetDataSourceName }}" not found in project configuration
            </div>
          </v-alert>

          <v-alert v-else type="warning" variant="tonal" density="compact" class="mt-4">
            No target database configured for this ingester in the project file. Please configure the "ingesters.{{
              selectedIngester?.key
            }}.data_source" option.
          </v-alert>

          <v-expansion-panels class="mt-4">
            <v-expansion-panel title="Advanced Options">
              <v-expansion-panel-text>
                <FieldTooltip text="One pattern per line (e.g., 'date_updated', '*_uuid')">
                  <v-textarea v-model="ignoreColumnsText" label="Ignore Columns" rows="3" />
                </FieldTooltip>

                <v-switch
                  v-if="!isSeadChangeRequest"
                  v-model="form.do_register"
                  label="Register in Database"
                  color="primary"
                  hide-details
                />

                <v-switch
                  v-if="!isSeadChangeRequest"
                  v-model="form.explode"
                  label="Explode to Public Tables"
                  color="primary"
                  hide-details
                />
              </v-expansion-panel-text>
            </v-expansion-panel>
          </v-expansion-panels>
        </template>

        <v-alert
          v-if="!isSeadChangeRequest && validationPendingConfirmationReport"
          type="warning"
          variant="tonal"
          class="mt-4"
          data-test="validation-pending-confirmation"
        >
          <div class="text-subtitle-2">Binding Set Confirmation Required</div>
          <div class="text-body-2 mt-2">{{ validationPendingConfirmationReport.outstanding_step }}</div>
          <div class="text-caption mt-2">
            <strong>Binding Set:</strong>
            {{ validationPendingConfirmationReport.binding_set_uuid || 'Not yet assigned' }}
          </div>
          <div class="text-caption">
            <strong>State:</strong> {{ validationPendingConfirmationReport.binding_set_state || 'unknown' }}
          </div>
          <div class="text-caption">
            <strong>Blocked entities:</strong> {{ formatList(validationPendingConfirmationReport.blocked_entities) }}
          </div>
          <div class="text-caption">
            <strong>Blocked rows:</strong> {{ validationPendingConfirmationReport.blocked_rows }}
          </div>
          <div class="text-caption mt-2">
            <strong>Operator action:</strong> {{ validationPendingConfirmationReport.operator_action }}
          </div>
          <div class="text-caption">
            <strong>Rerun:</strong> {{ validationPendingConfirmationReport.rerun_instruction }}
          </div>
        </v-alert>

        <v-card
          v-else-if="validationResult"
          variant="outlined"
          class="mt-4"
          data-test="project-ingester-validation-result"
        >
          <v-card-title>Validation Results</v-card-title>
          <v-card-text>
            <v-card variant="tonal" :color="validationResult.is_valid ? 'success' : 'error'" class="mb-4">
              <v-card-text class="d-flex align-center">
                <v-icon
                  :icon="validationResult.is_valid ? 'mdi-check-circle-outline' : 'mdi-alert-circle'"
                  size="large"
                  class="mr-4"
                />
                <div>
                  <div class="text-h6">{{ validationResult.is_valid ? 'Validation Passed' : 'Validation Failed' }}</div>
                  <div class="text-body-2">{{ formatValidationSummary(validationResult) }}</div>
                </div>
              </v-card-text>
            </v-card>

            <div v-if="validationResult.errors.length > 0" class="mb-4">
              <div class="text-subtitle-2 mb-2">Errors ({{ validationResult.errors.length }})</div>
              <IngesterMessages :messages="validationResult.errors" />
            </div>
            <div v-if="validationResult.warnings.length > 0" class="mb-4">
              <div class="text-subtitle-2 mb-2">Warnings ({{ validationResult.warnings.length }})</div>
              <IngesterMessages :messages="validationResult.warnings" />
            </div>
            <div v-if="validationResult.infos.length > 0">
              <div class="text-subtitle-2 mb-2">Info ({{ validationResult.infos.length }})</div>
              <IngesterMessages :messages="validationResult.infos" />
            </div>
          </v-card-text>
        </v-card>

        <v-alert
          v-if="ingestionPendingConfirmationReport"
          type="warning"
          variant="tonal"
          class="mt-4"
          data-test="ingestion-pending-confirmation"
        >
          <div class="text-subtitle-2">Binding Set Confirmation Incomplete</div>
          <div class="text-body-2 mt-2">{{ ingestionResult?.message }}</div>
          <div class="text-caption mt-2">
            <strong>Binding Set:</strong>
            {{ ingestionPendingConfirmationReport.binding_set_uuid || 'Not yet assigned' }}
          </div>
          <div class="text-caption">
            <strong>State:</strong> {{ ingestionPendingConfirmationReport.binding_set_state || 'unknown' }}
          </div>
          <div class="text-caption">
            <strong>Blocked entities:</strong> {{ formatList(ingestionPendingConfirmationReport.blocked_entities) }}
          </div>
          <div class="text-caption">
            <strong>Blocked rows:</strong> {{ ingestionPendingConfirmationReport.blocked_rows }}
          </div>
          <div class="text-caption mt-2">
            <strong>Operator action:</strong> {{ ingestionPendingConfirmationReport.operator_action }}
          </div>
          <div class="text-caption">
            <strong>Rerun:</strong> {{ ingestionPendingConfirmationReport.rerun_instruction }}
          </div>
        </v-alert>

        <v-alert
          v-else-if="ingestionResult"
          :type="ingestionResult.success ? 'success' : 'error'"
          variant="tonal"
          class="mt-4"
        >
          <div class="text-subtitle-2">{{ ingestionResult.message }}</div>
          <div v-if="ingestionResult.success" class="mt-2">
            <div>Records Processed: {{ ingestionResult.records_processed }}</div>
            <div v-if="ingestionResult.submission_id">Submission ID: {{ ingestionResult.submission_id }}</div>
            <div v-if="ingestionResult.output_path">Output: {{ ingestionResult.output_path }}</div>
            <template v-if="deployArtifactMetadata">
              <div class="text-caption mt-2">
                <strong>Deploy strategy:</strong> {{ deployArtifactMetadata.deploy_strategy || deployStrategy }}
              </div>
              <div v-if="effectiveScopeName" class="text-caption">
                <strong>SIMS scope:</strong> {{ effectiveScopeName }}
              </div>
              <div v-if="effectiveRunId" class="text-caption"><strong>Run ID:</strong> {{ effectiveRunId }}</div>
              <div v-if="deployArtifactMetadata.binding_set_uuid" class="text-caption">
                <strong>Binding Set:</strong> {{ deployArtifactMetadata.binding_set_uuid }}
              </div>
              <div v-if="deployArtifactMetadata.change_request_name" class="text-caption">
                <strong>Change request:</strong> {{ deployArtifactMetadata.change_request_name }}
              </div>
              <div class="text-caption">
                <strong>Revert support:</strong>
                {{ deployArtifactMetadata.non_revertible ? 'Not implemented in this delivery' : 'Available' }}
              </div>
            </template>
            <template v-if="deployArtifactManifest">
              <div v-if="deployArtifactManifest.cr_name" class="text-caption">
                <strong>Bundle name:</strong> {{ deployArtifactManifest.cr_name }}
              </div>
              <div v-if="deployArtifactManifest.issue_identifier" class="text-caption">
                <strong>Issue ID:</strong> {{ deployArtifactManifest.issue_identifier }}
              </div>
              <div v-if="deployArtifactBundleFiles.length > 0" class="text-caption">
                <strong>Bundle files:</strong> {{ deployArtifactBundleFiles.join(', ') }}
              </div>
            </template>
            <div v-if="isSeadChangeRequest" class="text-caption mt-2" data-test="deploy-artifact-guidance">
              <strong>Handoff:</strong> {{ activeDeployArtifactGuidance }}
            </div>
          </div>
          <IngesterMessages v-else-if="ingestionResult.error_details" :messages="ingestionResult.error_details" />
        </v-alert>

        <v-alert
          v-if="isSeadChangeRequest && dryRunResult"
          :type="dryRunResult.success ? 'success' : 'error'"
          variant="tonal"
          class="mt-4"
          data-test="dry-run-result"
        >
          <div class="text-subtitle-2">{{ dryRunResult.message }}</div>
          <IngesterMessages v-if="dryRunResult.error_details" :messages="dryRunResult.error_details" />
          <div class="text-body-2 mt-2">
            SIMS was not contacted. New identities have placeholder IDs, so this Change Request cannot be deployed.
          </div>
          <div class="text-caption mt-2">
            <strong>Simulated new identities:</strong> {{ formatCounts(dryRunResult.simulated_new_identities) }}
          </div>
          <div class="text-caption">
            <strong>Skipped SEAD checks:</strong> {{ formatCounts(dryRunResult.skipped_sead_checks) }}
          </div>
          <div v-if="dryRunResult.output_path" class="text-caption">
            <strong>Files:</strong> {{ dryRunResult.output_path }}
          </div>
          <div class="text-caption mt-2"><strong>Not checked:</strong></div>
          <ul class="text-caption">
            <li v-for="check in dryRunResult.sims_checks_not_made" :key="check">{{ check }}</li>
          </ul>
        </v-alert>

        <v-alert v-if="error" type="error" variant="tonal" class="mt-4" closable @click:close="clearError">
          {{ error }}
        </v-alert>
      </v-form>
    </v-card-text>

    <v-card-actions>
      <v-btn
        color="primary"
        variant="outlined"
        :loading="isValidating"
        :disabled="!formValid || !selectedIngesterAllowed || !canRunSelectedIngester"
        @click="handleValidate"
      >
        <v-icon start>mdi-check-circle</v-icon>
        Validate
      </v-btn>

      <v-btn
        v-if="isSeadChangeRequest"
        color="primary"
        variant="outlined"
        data-test="dry-run-button"
        :loading="isIngesting"
        :disabled="!formValid || !selectedIngesterAllowed || !canRunSelectedIngester"
        @click="handleDryRun"
      >
        <v-icon start>mdi-test-tube</v-icon>
        Dry run
      </v-btn>

      <v-btn
        color="success"
        :loading="isIngesting"
        :disabled="!formValid || !selectedIngesterAllowed || !canRunSelectedIngester"
        @click="handleIngest"
      >
        <v-icon start>mdi-send</v-icon>
        Dispatch
      </v-btn>

      <v-spacer />

      <v-btn variant="text" @click="resetForm"> Reset </v-btn>
    </v-card-actions>
  </v-card>
</template>

<script setup lang="ts">
import { ref, computed, watch, onMounted } from 'vue'
import { storeToRefs } from 'pinia'
import FieldTooltip from '@/components/ingester/FieldTooltip.vue'
import IngesterMessages from '@/components/ingester/IngesterMessages.vue'
import { DEPLOY_STRATEGIES, deployStrategyGuidance } from '@/components/ingester/dispatchHelp'
import { useIngesterStore } from '@/stores/ingester'
import { useDataSourceStore } from '@/stores/data-source'
import { useProjectStore } from '@/stores/project'
import type { IngesterProjectConfig } from '@/types/config'
import type {
  DeployArtifact,
  IngestRequest,
  PendingConfirmationReport,
  ProjectIngesterRequest,
  SubmissionContextInput,
  ValidateRequest,
  ValidateResponse,
} from '@/types/ingester'

interface Props {
  excludedIngesterKeys?: string[]
  projectName?: string
  projectLoading?: boolean
}

const props = withDefaults(defineProps<Props>(), {
  excludedIngesterKeys: () => [],
  projectLoading: false,
})

const ingesterStore = useIngesterStore()
const dataSourceStore = useDataSourceStore()
const projectStore = useProjectStore()

const { selectedIngester, validationResult, ingestionResult, dryRunResult, error, isValidating, isIngesting } =
  storeToRefs(ingesterStore)
const {
  validate,
  ingest,
  validateProject,
  ingestProject,
  dryRunProject,
  clearError,
  clearValidation,
  clearIngestion,
  clearDryRun,
} = ingesterStore
const { selectedProject } = storeToRefs(projectStore)

const formRef = ref()
const formValid = ref(false)
const selectedIngesterKey = ref<string | null>(null)

const approvedDatatypes = [
  'adna',
  'archaeobotany',
  'bugs',
  'ceramics',
  'dendrochronology',
  'isotope',
  'mal',
  'radiocarbon',
]

interface SeadChangeRequestFormState {
  project_name: string
  timestamp: string
  datatype: string
  identifier: string
  description: string
  issue_identifier: string
  author: string
}

function createBaseForm(): IngestRequest {
  return {
    source: '',
    submission_name: '',
    data_types: '',
    do_register: false,
    explode: false,
    config: {
      data_source_name: '',
      ignore_columns: [],
    },
  }
}

/** Returns the current local time as YYYY-MM-DD HH:MM:SS. */
function createLocalTimestamp(): string {
  const now = new Date()
  return new Date(now.getTime() - now.getTimezoneOffset() * 60000).toISOString().slice(0, 19).replace('T', ' ')
}

/** Converts the displayed timestamp to the ISO-8601 form sent to the backend. */
function toIsoTimestamp(value: string): string {
  return value.trim().replace(' ', 'T')
}

function createSeadChangeRequestState(projectName = ''): SeadChangeRequestFormState {
  return {
    project_name: projectName,
    timestamp: createLocalTimestamp(),
    datatype: 'bugs',
    identifier: '',
    description: '',
    issue_identifier: '',
    author: '',
  }
}

const form = ref<IngestRequest>(createBaseForm())
const seadChangeRequest = ref<SeadChangeRequestFormState>(createSeadChangeRequestState())
const deployStrategy = ref('inline_insert')

const ignoreColumnsText = ref('date_updated\n*_uuid\n(*')

const availableIngesters = computed(() =>
  ingesterStore.ingesters.filter((ingester) => !props.excludedIngesterKeys.includes(ingester.key))
)
const isSeadChangeRequest = computed(() => selectedIngester.value?.key === 'sead_change_request')
const selectedIngesterAllowed = computed(
  () => !!selectedIngester.value && !props.excludedIngesterKeys.includes(selectedIngester.value.key)
)
const routeProjectName = computed(() => props.projectName?.trim() ?? '')
const effectiveProjectName = computed(() => routeProjectName.value)
const projectMatchesRoute = computed(
  () =>
    !!routeProjectName.value &&
    !props.projectLoading &&
    selectedProject.value?.metadata?.name?.trim() === routeProjectName.value
)
const canRunSelectedIngester = computed(() => !isSeadChangeRequest.value || projectMatchesRoute.value)
const ingesterConfig = computed<IngesterProjectConfig | null>(() => {
  if (!selectedProject.value || !selectedIngester.value) return null
  const ingesters = selectedProject.value.options?.ingesters || {}
  return ingesters[selectedIngester.value.key] || null
})
const defaultProjectName = computed(() => selectedProject.value?.metadata?.name?.trim() || '')
const dataProviderCode = computed(() => selectedProject.value?.metadata?.data_provider_code?.trim() || '')

const targetDataSourceName = computed(() => {
  return ingesterConfig.value?.data_source || null
})

const targetDataSourceInfo = computed(() => {
  if (!targetDataSourceName.value) return null
  return dataSourceStore.dataSourceByName(targetDataSourceName.value)
})

const validationPendingConfirmationReport = computed<PendingConfirmationReport | null>(() => {
  return validationResult.value?.pending_confirmation_report ?? null
})

const ingestionPendingConfirmationReport = computed<PendingConfirmationReport | null>(() => {
  return ingestionResult.value?.pending_confirmation_report ?? null
})

const deployArtifact = computed<DeployArtifact | null>(() => {
  return ingestionResult.value?.deploy_artifact ?? null
})

const deployArtifactMetadata = computed<Record<string, any> | null>(() => {
  return deployArtifact.value?.metadata ?? null
})

const effectiveScopeName = computed<string>(() => {
  const artifactScope = deployArtifactMetadata.value?.scope_name
  if (typeof artifactScope === 'string' && artifactScope.trim()) return artifactScope
  return ingestionResult.value?.scope_name?.trim() || ''
})

const effectiveRunId = computed<string>(() => {
  const artifactRunId = deployArtifactMetadata.value?.run_id
  if (typeof artifactRunId === 'string' && artifactRunId.trim()) return artifactRunId
  return ingestionResult.value?.run_id?.trim() || ''
})

const deployArtifactManifest = computed<Record<string, any> | null>(() => {
  return deployArtifact.value?.metadata_artifact ?? null
})

const deployArtifactBundleFiles = computed(() => {
  return Object.keys(deployArtifact.value?.bundle_files ?? {})
})

const activeDeployArtifactGuidance = computed(() => {
  const resolvedStrategy = String(deployArtifactMetadata.value?.deploy_strategy || deployStrategy.value)
  return deployStrategyGuidance(resolvedStrategy)
})

const lastAutoIdentifier = ref('')
const lastAutoSubmissionName = ref('')
const lastAutoDescription = ref('')
const appliedDefaultsKey = ref('')
const defaultProjectDescription = computed(() => selectedProject.value?.metadata?.description?.trim() || '')
const projectDerivedSubmissionName = computed(() =>
  createSubmissionNameDefault(defaultProjectName.value, seadChangeRequest.value.datatype)
)
const projectDerivedIdentifier = computed(() => createProjectIdentifierDefault(defaultProjectName.value))
const isSubmissionNameProjectDerived = computed(() => {
  return (
    !!projectDerivedSubmissionName.value &&
    normalizeSubmissionName(form.value.submission_name) === projectDerivedSubmissionName.value
  )
})
const isIdentifierProjectDerived = computed(() => {
  return (
    !!projectDerivedIdentifier.value &&
    normalizeSubmissionIdentifier(seadChangeRequest.value.identifier) === projectDerivedIdentifier.value
  )
})
const isDescriptionProjectDerived = computed(() => {
  return (
    !!defaultProjectDescription.value && seadChangeRequest.value.description.trim() === defaultProjectDescription.value
  )
})
const submissionNameHelp = computed(() =>
  withValueOrigin(
    'Used in deploy package metadata.',
    projectDerivedSubmissionName.value,
    isSubmissionNameProjectDerived.value,
    'the active project and selected datatype'
  )
)
const identifierHelp = computed(() =>
  withValueOrigin(
    'A short stable identifier used in bundle naming. Use only A-Z, 0-9, and _.',
    projectDerivedIdentifier.value,
    isIdentifierProjectDerived.value,
    'the active project name'
  )
)
const descriptionHelp = computed(() =>
  withValueOrigin(
    'Optional package description shown in deploy metadata.',
    defaultProjectDescription.value,
    isDescriptionProjectDerived.value,
    'project metadata'
  )
)

watch(
  () => [
    normalizeSubmissionName(form.value.submission_name),
    routeProjectName.value,
    seadChangeRequest.value.timestamp.trim(),
    seadChangeRequest.value.datatype.trim().toLowerCase(),
    normalizeSubmissionIdentifier(seadChangeRequest.value.identifier),
  ],
  () => ingesterStore.resetProjectAttempt()
)

watch(ignoreColumnsText, (newValue) => {
  form.value.config!.ignore_columns = newValue
    .split('\n')
    .map((s) => s.trim())
    .filter((s) => s.length > 0)
})

watch(selectedIngesterKey, (key) => {
  if (key) {
    ingesterStore.selectIngester(key)
  }
})

watch(
  selectedIngester,
  (ingester) => {
    if (ingester?.key && selectedIngesterKey.value !== ingester.key) {
      selectedIngesterKey.value = ingester.key
    }
  },
  { immediate: true }
)

watch(
  defaultProjectName,
  (projectName) => {
    if (projectName && !seadChangeRequest.value.project_name) {
      seadChangeRequest.value.project_name = projectName
    }
  },
  { immediate: true }
)

watch(
  defaultProjectDescription,
  (description) => {
    if (!description) {
      return
    }

    const currentDescription = seadChangeRequest.value.description.trim()
    if (!currentDescription || currentDescription === lastAutoDescription.value) {
      seadChangeRequest.value.description = description
      lastAutoDescription.value = description
    }
  },
  { immediate: true }
)

watch(
  () => seadChangeRequest.value.project_name,
  (projectName, previousProjectName) => {
    const nextAutoIdentifier = createProjectIdentifierDefault(projectName)
    const previousAutoIdentifier = createProjectIdentifierDefault(previousProjectName || '')
    const currentIdentifier = normalizeSubmissionIdentifier(seadChangeRequest.value.identifier)

    if (
      nextAutoIdentifier &&
      (!currentIdentifier ||
        currentIdentifier === lastAutoIdentifier.value ||
        currentIdentifier === previousAutoIdentifier)
    ) {
      seadChangeRequest.value.identifier = nextAutoIdentifier
      lastAutoIdentifier.value = nextAutoIdentifier
    }
  },
  { immediate: true }
)

watch(
  [() => seadChangeRequest.value.project_name, () => seadChangeRequest.value.datatype],
  ([projectName, datatype], [previousProjectName, previousDatatype]) => {
    const nextAutoSubmissionName = createSubmissionNameDefault(projectName, datatype)
    const previousAutoSubmissionName = createSubmissionNameDefault(previousProjectName || '', previousDatatype || '')
    const currentSubmissionName = normalizeSubmissionName(form.value.submission_name)

    if (
      nextAutoSubmissionName &&
      (!currentSubmissionName ||
        currentSubmissionName === lastAutoSubmissionName.value ||
        currentSubmissionName === previousAutoSubmissionName)
    ) {
      form.value.submission_name = nextAutoSubmissionName
      lastAutoSubmissionName.value = nextAutoSubmissionName
    }
  },
  { immediate: true }
)

watch(
  () => seadChangeRequest.value.identifier,
  (identifier) => {
    const normalizedIdentifier = normalizeSubmissionIdentifier(identifier)

    if (identifier !== normalizedIdentifier) {
      seadChangeRequest.value.identifier = normalizedIdentifier
    }
  }
)

watch(
  () => form.value.submission_name,
  (submissionName) => {
    const normalizedSubmissionName = normalizeSubmissionName(submissionName)

    if (submissionName !== normalizedSubmissionName) {
      form.value.submission_name = normalizedSubmissionName
    }
  }
)

watch(
  ingesterConfig,
  () => {
    applyIngesterDefaults()
  },
  { immediate: true }
)

const rules = {
  required: (v: string) => !!v || 'Required field',
  submissionTimestamp: (value: string) => {
    if (!isSeadChangeRequest.value) {
      return true
    }

    return isValidSubmissionTimestamp(value) || 'Use the format YYYY-MM-DD HH:MM:SS'
  },
  submissionIdentifier: (value: string) => {
    if (!isSeadChangeRequest.value) {
      return true
    }

    return isValidSubmissionIdentifier(value) || 'Use only A-Z, 0-9, and _; max 39 characters'
  },
  singleLineDescription: (value: string) => {
    return isValidDescription(value) || 'Use a single line shorter than 80 characters'
  },
}

function normalizeSubmissionIdentifier(identifier: string): string {
  return identifier.trim().toUpperCase()
}

function normalizeSubmissionName(submissionName: string): string {
  return submissionName
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^_+|_+$/g, '')
}

function createProjectIdentifierDefault(projectName: string): string {
  return normalizeSubmissionIdentifier(projectName)
    .replace(/[^A-Z0-9]+/g, '_')
    .replace(/^_+|_+$/g, '')
    .slice(0, 39)
}

function createSubmissionNameDefault(projectName: string, datatype: string): string {
  const nameParts = [projectName, datatype].map((value) => normalizeSubmissionName(value)).filter(Boolean)

  return nameParts.join('_')
}

/** Checks the format and that the date and time exist, so 2026-02-30 is rejected. */
function isValidSubmissionTimestamp(value: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$/.test(value.trim())) {
    return false
  }

  const isoTimestamp = toIsoTimestamp(value)
  const parsed = new Date(`${isoTimestamp}Z`)
  return !Number.isNaN(parsed.getTime()) && parsed.toISOString().startsWith(isoTimestamp)
}

function isValidSubmissionIdentifier(value: string): boolean {
  const normalizedIdentifier = normalizeSubmissionIdentifier(value)
  return /^[A-Z0-9_]+$/.test(normalizedIdentifier) && normalizedIdentifier.length < 40
}

function isValidDescription(value: string): boolean {
  const normalizedDescription = value.trim()

  if (!normalizedDescription) {
    return true
  }

  return !/[\r\n]/.test(normalizedDescription) && normalizedDescription.length < 80
}

/** Adds to a field's help text whether its value still comes from the project. Adds nothing when the project has no value. */
function withValueOrigin(help: string, projectValue: string, isProjectDerived: boolean, origin: string): string {
  if (!projectValue) {
    return help
  }

  return `${help} ${isProjectDerived ? `Auto-derived from ${origin} until you change it.` : 'Changed for this run.'}`
}

function formatList(values: string[]): string {
  return values.length > 0 ? values.join(', ') : 'None'
}

function formatValidationSummary(result: ValidateResponse): string {
  const errorCount = result.errors.length
  const warningCount = result.warnings.length
  const parts = [
    `${errorCount} ${errorCount === 1 ? 'error' : 'errors'}`,
    `${warningCount} ${warningCount === 1 ? 'warning' : 'warnings'}`,
  ]

  if (result.infos.length > 0) {
    const infoCount = result.infos.length
    parts.push(`${infoCount} informational ${infoCount === 1 ? 'message' : 'messages'}`)
  }

  return parts.join(', ')
}

function formatCounts(counts: Record<string, number>): string {
  return formatList(Object.entries(counts).map(([name, count]) => `${name}: ${count}`))
}

function applyIngesterDefaults() {
  const config = ingesterConfig.value

  if (form.value.config) {
    form.value.config.data_source_name = config?.data_source || ''
  }

  ignoreColumnsText.value = config?.options?.ignore_columns?.join('\n') || 'date_updated\n*_uuid\n(*'

  form.value.do_register = config?.options?.do_register ?? false
  form.value.explode = config?.options?.explode ?? false

  const defaultsKey = `${defaultProjectName.value}:${selectedIngester.value?.key || ''}`
  if (isSeadChangeRequest.value && defaultsKey && appliedDefaultsKey.value !== defaultsKey) {
    const defaults = config?.defaults
    seadChangeRequest.value.datatype = defaults?.datatype || 'bugs'
    seadChangeRequest.value.author = defaults?.author || ''
    deployStrategy.value = defaults?.deploy_strategy || 'inline_insert'
    appliedDefaultsKey.value = defaultsKey
  }

  if (!seadChangeRequest.value.project_name && defaultProjectName.value) {
    seadChangeRequest.value.project_name = defaultProjectName.value
  }

  if (!seadChangeRequest.value.identifier && seadChangeRequest.value.project_name) {
    const autoIdentifier = createProjectIdentifierDefault(seadChangeRequest.value.project_name)
    seadChangeRequest.value.identifier = autoIdentifier
    lastAutoIdentifier.value = autoIdentifier
  }

  if (!form.value.submission_name && seadChangeRequest.value.project_name) {
    const autoSubmissionName = createSubmissionNameDefault(
      seadChangeRequest.value.project_name,
      seadChangeRequest.value.datatype
    )
    form.value.submission_name = autoSubmissionName
    lastAutoSubmissionName.value = autoSubmissionName
  }

  if (!seadChangeRequest.value.description && defaultProjectDescription.value) {
    seadChangeRequest.value.description = defaultProjectDescription.value
    lastAutoDescription.value = defaultProjectDescription.value
  }
}

function buildSubmissionContext(): SubmissionContextInput | undefined {
  if (!isSeadChangeRequest.value) {
    return undefined
  }

  return {
    submission_name: normalizeSubmissionName(form.value.submission_name),
    project_name: effectiveProjectName.value,
    data_provider_code: dataProviderCode.value,
    timestamp: toIsoTimestamp(seadChangeRequest.value.timestamp),
    datatype: seadChangeRequest.value.datatype,
    identifier: normalizeSubmissionIdentifier(seadChangeRequest.value.identifier),
    description: seadChangeRequest.value.description.trim() || undefined,
    issue_identifier: seadChangeRequest.value.issue_identifier.trim() || undefined,
    author: seadChangeRequest.value.author.trim() || undefined,
  }
}

function buildProjectRequest(): ProjectIngesterRequest {
  return {
    project_name: routeProjectName.value,
    submission_context: {
      submission_name: normalizeSubmissionName(form.value.submission_name),
      timestamp: toIsoTimestamp(seadChangeRequest.value.timestamp),
      datatype: seadChangeRequest.value.datatype,
      identifier: normalizeSubmissionIdentifier(seadChangeRequest.value.identifier),
      description: seadChangeRequest.value.description.trim() || undefined,
      issue_identifier: seadChangeRequest.value.issue_identifier.trim() || undefined,
      author: seadChangeRequest.value.author.trim() || undefined,
    },
    deploy_strategy: deployStrategy.value,
  }
}

function buildValidateRequest(): ValidateRequest {
  return {
    source: form.value.source,
    project_name: isSeadChangeRequest.value ? effectiveProjectName.value || undefined : undefined,
    config: form.value.config,
    submission_context: buildSubmissionContext(),
    deploy_strategy: isSeadChangeRequest.value ? deployStrategy.value : undefined,
  }
}

function buildIngestRequest(): IngestRequest {
  return {
    ...form.value,
    project_name: isSeadChangeRequest.value ? effectiveProjectName.value || undefined : undefined,
    submission_name: normalizeSubmissionName(form.value.submission_name),
    data_types: isSeadChangeRequest.value ? seadChangeRequest.value.datatype : form.value.data_types.trim(),
    config: form.value.config,
    submission_context: buildSubmissionContext(),
    deploy_strategy: isSeadChangeRequest.value ? deployStrategy.value : undefined,
  }
}

async function handleValidate() {
  if (!selectedIngesterAllowed.value || !canRunSelectedIngester.value) return

  const validationState = await formRef.value?.validate?.()
  if (validationState && validationState.valid === false) return
  if (!formValid.value) return

  clearValidation()
  clearError()

  if (isSeadChangeRequest.value) {
    await validateProject(buildProjectRequest())
  } else {
    await validate(buildValidateRequest())
  }
}

async function handleIngest() {
  if (!selectedIngesterAllowed.value || !canRunSelectedIngester.value) return

  const validationState = await formRef.value?.validate?.()
  if (validationState && validationState.valid === false) return
  if (!formValid.value) return

  clearValidation()
  clearIngestion()
  clearDryRun()
  clearError()

  if (isSeadChangeRequest.value) {
    await ingestProject(buildProjectRequest())
  } else {
    await ingest(buildIngestRequest())
  }
}

async function handleDryRun() {
  if (!isSeadChangeRequest.value || !selectedIngesterAllowed.value || !canRunSelectedIngester.value) return

  const validationState = await formRef.value?.validate?.()
  if (validationState && validationState.valid === false) return
  if (!formValid.value) return

  clearValidation()
  clearIngestion()
  clearDryRun()
  clearError()

  await dryRunProject(buildProjectRequest())
}

function resetForm() {
  formRef.value?.resetValidation?.()
  ingesterStore.resetProjectAttempt()
  form.value = createBaseForm()
  seadChangeRequest.value = createSeadChangeRequestState(defaultProjectName.value)
  lastAutoIdentifier.value = ''
  lastAutoSubmissionName.value = ''
  lastAutoDescription.value = ''
  appliedDefaultsKey.value = ''
  deployStrategy.value = 'inline_insert'
  applyIngesterDefaults()
  clearValidation()
  clearIngestion()
  clearDryRun()
  clearError()
}

onMounted(async () => {
  if (ingesterStore.ingesters.length === 0) {
    await ingesterStore.fetchIngesters()
  }

  if (availableIngesters.value.length === 1) {
    const firstIngester = availableIngesters.value[0]
    if (firstIngester) {
      selectedIngesterKey.value = firstIngester.key
    }
  }

  if (dataSourceStore.dataSources.length === 0) {
    try {
      await dataSourceStore.fetchDataSources()
    } catch (err) {
      console.error('Failed to load data sources:', err)
    }
  }
})
</script>
