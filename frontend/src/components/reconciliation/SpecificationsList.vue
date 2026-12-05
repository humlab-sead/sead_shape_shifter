<template>
  <div class="specifications-list">
    <v-card variant="outlined">
      <v-card-title class="d-flex align-center justify-end">
        <v-btn color="primary" prepend-icon="mdi-plus" @click="openAddDialog"> Add Specification </v-btn>
      </v-card-title>

      <v-card-text>
        <!-- Loading State -->
        <div v-if="loadingSpecs" class="text-center py-8">
          <v-progress-circular indeterminate color="primary" />
          <p class="text-grey mt-4">Loading specifications...</p>
        </div>

        <!-- Error State -->
        <v-alert v-else-if="specsError" type="error" variant="tonal" class="mb-4">
          {{ specsError }}
        </v-alert>

        <!-- Empty State -->
        <v-alert v-else-if="specifications.length === 0" type="info" variant="tonal" class="mb-4">
          <div class="d-flex align-center">
            <v-icon start>mdi-information</v-icon>
            <div>
              <div class="font-weight-bold">No specifications configured</div>
              <div class="text-caption">Add your first reconciliation specification to get started</div>
            </div>
          </div>
        </v-alert>

        <!-- Data Table -->
        <v-data-table v-else :headers="headers" :items="specifications" :items-per-page="10" class="elevation-0" hover>
          <!-- Status Column -->
          <template #item.status="{ item }">
            <v-tooltip location="right">
              <template #activator="{ props: tooltipProps }">
                <v-icon v-if="getValidationStatus(item).hasErrors" v-bind="tooltipProps" color="error" size="small">
                  mdi-alert-circle
                </v-icon>
                <v-icon
                  v-else-if="getValidationStatus(item).hasWarnings"
                  v-bind="tooltipProps"
                  color="warning"
                  size="small"
                >
                  mdi-alert
                </v-icon>
                <v-icon v-else v-bind="tooltipProps" color="success" size="small"> mdi-check-circle </v-icon>
              </template>
              <div v-if="getValidationStatus(item).hasErrors" class="pa-2">
                <div class="font-weight-bold mb-2">Configuration Errors:</div>
                <ul class="ml-4">
                  <li v-for="(error, idx) in getValidationStatus(item).errors" :key="idx" class="text-caption">
                    {{ error }}
                  </li>
                </ul>
              </div>
              <div v-else-if="getValidationStatus(item).hasWarnings" class="pa-2">
                <div class="font-weight-bold mb-2">Configuration Warnings:</div>
                <ul class="ml-4">
                  <li v-for="(warning, idx) in getValidationStatus(item).warnings" :key="idx" class="text-caption">
                    {{ warning }}
                  </li>
                </ul>
              </div>
              <div v-else class="pa-2">
                <div class="font-weight-bold">Valid Configuration</div>
                <div class="text-caption">No issues detected</div>
              </div>
            </v-tooltip>
          </template>

          <!-- Entity Name Column -->
          <template #item.entity_name="{ item }">
            <div class="d-flex align-center">
              <v-icon start size="small">mdi-table</v-icon>
              <span class="font-weight-medium">{{ item.entity_name }}</span>
            </div>
          </template>

          <!-- Search Field Column -->
          <template #item.target_field="{ item }">
            <v-chip size="small" variant="tonal" color="primary">
              <v-icon start size="x-small">mdi-magnify</v-icon>
              {{ item.target_field }}
            </v-chip>
          </template>

          <!-- Remote Type Column -->
          <template #item.remote="{ item }">
            <v-chip
              v-if="item.remote.service_type"
              size="small"
              :color="isRemoteTypeValid(item) ? 'success' : 'warning'"
              variant="tonal"
            >
              {{ item.remote.service_type }} ({{ getCompatibility(item).status }})
            </v-chip>
            <v-chip v-else size="small" color="grey" variant="tonal">
              <v-icon start size="x-small">mdi-minus-circle</v-icon>
              Disabled
            </v-chip>
          </template>

          <!-- Mappings Column -->
          <template #item.mapping_count="{ item }">
            <v-chip size="small" :color="item.mapping_count > 0 ? 'info' : 'default'" variant="tonal">
              <v-icon start size="x-small">mdi-link-variant</v-icon>
              {{ item.mapping_count }}
            </v-chip>
          </template>

          <!-- Thresholds Column -->
          <template #item.thresholds="{ item }">
            <div class="text-caption">
              <span>Auto: {{ (item.auto_accept_threshold * 100).toFixed(0) }}%</span>
              <span class="ml-1">Review: {{ (item.review_threshold * 100).toFixed(0) }}%</span>
            </div>
          </template>

          <!-- Actions Column -->
          <template #item.actions="{ item }">
            <div class="d-flex gap-1">
              <v-tooltip :text="reconcileTooltip(item)" location="top">
                <template #activator="{ props }">
                  <span v-bind="props">
                    <v-btn
                      data-testid="reconcile-specification-button"
                      icon="mdi-auto-fix"
                      size="small"
                      variant="text"
                      color="primary"
                      :disabled="!canReview(item)"
                      @click.stop="reconcileSpec(item)"
                    />
                  </span>
                </template>
              </v-tooltip>

              <v-tooltip :text="reviewTooltip(item)" location="top">
                <template #activator="{ props }">
                  <span v-bind="props">
                    <v-btn
                      data-testid="review-specification-button"
                      icon="mdi-clipboard-search-outline"
                      size="small"
                      variant="text"
                      color="secondary"
                      :disabled="!canReview(item)"
                      @click.stop="reviewSpec(item)"
                    />
                  </span>
                </template>
              </v-tooltip>

              <v-tooltip text="Edit specification" location="top">
                <template #activator="{ props }">
                  <v-btn
                    icon="mdi-pencil"
                    size="small"
                    variant="text"
                    v-bind="props"
                    @click.stop="editSpecification(item)"
                  />
                </template>
              </v-tooltip>

              <v-tooltip text="Delete specification" location="top">
                <template #activator="{ props }">
                  <v-btn
                    data-testid="delete-specification-button"
                    icon="mdi-delete"
                    size="small"
                    variant="text"
                    color="error"
                    v-bind="props"
                    @click.stop="confirmDelete(item)"
                  />
                </template>
              </v-tooltip>
            </div>
          </template>
        </v-data-table>
      </v-card-text>
    </v-card>

    <!-- Specification Editor Dialog -->
    <SpecificationEditor
      v-model="editorDialog"
      :project-name="projectName"
      :specification="selectedSpec"
      :is-new="isNewSpec"
      @saved="handleSpecSaved"
    />

    <!-- Delete Confirmation Dialog -->
    <v-dialog v-model="deleteDialog" max-width="500">
      <v-card>
        <v-card-title class="text-h6">
          <v-icon start color="warning">mdi-alert</v-icon>
          Delete Specification?
        </v-card-title>

        <v-card-text>
          <p>
            Are you sure you want to delete the specification for
            <strong>{{ specToDelete?.entity_name }}.{{ specToDelete?.target_field }}</strong
            >?
          </p>

          <v-alert v-if="specToDelete && specToDelete.mapping_count > 0" type="warning" variant="tonal" class="mt-4">
            <div class="font-weight-bold">
              Warning: This specification has {{ specToDelete.mapping_count }} existing mappings
            </div>
            <div class="text-caption mt-1">
              Reconciliation decisions and links owned by this specification will be removed. Manual and unowned links
              are kept.
            </div>
          </v-alert>

          <p v-else class="text-caption text-grey mt-4">This action cannot be undone.</p>
        </v-card-text>

        <v-card-actions>
          <v-spacer />
          <v-btn @click="deleteDialog = false">Cancel</v-btn>
          <v-btn
            data-testid="confirm-delete-specification"
            color="error"
            variant="elevated"
            :loading="deletingSpec"
            @click="performDelete"
          >
            Delete
          </v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'
import { storeToRefs } from 'pinia'
import { useReconciliationStore } from '@/stores/reconciliation'
import { useNotification } from '@/composables/useNotification'
import type { EntityResolutionListItem } from '@/types/reconciliation'
import type { ReconciliationManifestResult } from '@/types/reconciliation'
import { getReconciliationCompatibility } from '@/utils/reconciliationManifest'
import SpecificationEditor from './SpecificationEditor.vue'

interface Props {
  projectName: string
  manifestResult?: ReconciliationManifestResult | null
}

const props = defineProps<Props>()

const emit = defineEmits<{
  reconcile: [entityName: string, targetField: string]
  review: [entityName: string, targetField: string]
}>()

const reconciliationStore = useReconciliationStore()
const { specifications, loadingSpecs, specsError } = storeToRefs(reconciliationStore)

const { success, error: showError } = useNotification()

// State
const editorDialog = ref(false)
const deleteDialog = ref(false)
const selectedSpec = ref<EntityResolutionListItem | null>(null)
const specToDelete = ref<EntityResolutionListItem | null>(null)
const isNewSpec = ref(false)
const deletingSpec = ref(false)
// One request per entity: specifications that share an entity reuse the same pending or finished request.
const entityFieldsRequests = new Map<string, Promise<string[]>>()
// Column check results per specification. Manifest compatibility is not stored here; see getValidationStatus.
const columnCheckCache = ref<Record<string, ColumnCheckResult>>({})
const validationLoading = ref(false)

// Table headers
const headers = [
  { title: 'Status', key: 'status', sortable: false, width: '80' },
  { title: 'Entity', key: 'entity_name', sortable: true },
  { title: 'Search Field', key: 'target_field', sortable: true },
  { title: 'Remote Type', key: 'remote', sortable: false },
  { title: 'Mappings', key: 'mapping_count', sortable: true },
  { title: 'Thresholds', key: 'thresholds', sortable: false },
  { title: 'Actions', key: 'actions', sortable: false, align: 'end' as const },
]

// Methods
function isRemoteTypeValid(item: EntityResolutionListItem): boolean {
  return getCompatibility(item).status === 'supported'
}

function getCompatibility(item: EntityResolutionListItem) {
  return getReconciliationCompatibility(props.manifestResult, item.remote?.service_type, item.property_mappings ?? {})
}

function openAddDialog() {
  selectedSpec.value = null
  isNewSpec.value = true
  editorDialog.value = true
}

function editSpecification(item: EntityResolutionListItem) {
  selectedSpec.value = item
  isNewSpec.value = false
  editorDialog.value = true
}

function reconcileSpec(item: EntityResolutionListItem) {
  emit('reconcile', item.entity_name, item.target_field)
}

/**
 * Reconcile and Review need a business key and a configured target type, but not candidate matching.
 * Compatibility with Find Candidates never gates these actions.
 */
function canReview(item: EntityResolutionListItem): boolean {
  return item.has_business_keys !== false && Boolean(item.remote?.service_type)
}

function reviewTooltip(item: EntityResolutionListItem): string {
  if (item.has_business_keys === false) {
    return 'Add business keys to the entity before reviewing rows'
  }
  if (!item.remote?.service_type) {
    return 'Configure a remote service type before reviewing rows'
  }
  return 'Review rows without running Find Candidates'
}

function reconcileTooltip(item: EntityResolutionListItem): string {
  if (!canReview(item)) return reviewTooltip(item)
  const { canMatch, message } = getCompatibility(item)
  return canMatch ? 'Reconcile this specification' : `${message} Candidate search is unavailable.`
}

function reviewSpec(item: EntityResolutionListItem) {
  emit('review', item.entity_name, item.target_field)
}

function confirmDelete(item: EntityResolutionListItem) {
  specToDelete.value = item
  deleteDialog.value = true
}

async function performDelete() {
  if (!specToDelete.value) return

  deletingSpec.value = true
  try {
    const removedEntries = await reconciliationStore.deleteSpecification(
      props.projectName,
      specToDelete.value.entity_name,
      specToDelete.value.target_field,
      true // force delete even with mappings
    )
    deleteDialog.value = false
    specToDelete.value = null
    success(
      `Specification deleted. ${removedEntries.removedOwnedLinks} owned mapping link(s) and ` +
        `${removedEntries.removedOwnedApprovals} New-row approval${removedEntries.removedOwnedApprovals === 1 ? '' : 's'} removed.`
    )
  } catch (err: any) {
    console.error('Failed to delete specification:', err)
    const message = err.response?.data?.detail || err.message || 'Unknown error'
    showError(`Failed to delete specification: ${message}`)
  } finally {
    deletingSpec.value = false
  }
}

async function handleSpecSaved() {
  editorDialog.value = false
  selectedSpec.value = null
  // List is automatically reloaded by store actions
}

// Validation
interface ValidationStatus {
  hasErrors: boolean
  hasWarnings: boolean
  errors: string[]
  warnings: string[]
}

/** Errors found by comparing a specification with the columns its entity produces. */
interface ColumnCheckResult {
  errors: string[]
}

function specKey(spec: EntityResolutionListItem): string {
  return `${spec.entity_name}.${spec.target_field}`
}

/**
 * Returns the fields the backend reports for an entity: keys, columns, extra columns,
 * foreign key join columns and unnest columns. Returns an empty list if the request fails.
 * Concurrent and later calls for the same entity share one request; a failed request is
 * dropped so the next check asks again.
 */
function getEntityFields(entityName: string): Promise<string[]> {
  let request = entityFieldsRequests.get(entityName)
  if (!request) {
    request = reconciliationStore.getAvailableFields(props.projectName, entityName).catch((error: unknown) => {
      console.error(`Failed to fetch fields for entity '${entityName}':`, error)
      entityFieldsRequests.delete(entityName)
      return []
    })
    entityFieldsRequests.set(entityName, request)
  }
  return request
}

/** Checks that the search field and mapped property columns exist in the source entity. */
async function checkSpecificationColumns(spec: EntityResolutionListItem): Promise<ColumnCheckResult> {
  const errors: string[] = []

  // Determine which entity to validate against
  let entityForValidation = spec.entity_name

  // Check if using "Another Entity" as source
  if (spec.source && typeof spec.source === 'string') {
    entityForValidation = spec.source
  }

  const entityColumns = await getEntityFields(entityForValidation)
  if (entityColumns.length === 0) {
    errors.push(`Entity '${entityForValidation}' not found or has no columns`)
  } else {
    if (!entityColumns.includes(spec.target_field)) {
      errors.push(`Search field '${spec.target_field}' not found in entity '${entityForValidation}'`)
    }

    const missingColumns: string[] = []
    Object.entries(spec.property_mappings || {}).forEach(([prop, sourceCol]) => {
      if (sourceCol && !entityColumns.includes(sourceCol)) {
        missingColumns.push(`${prop} → ${sourceCol}`)
      }
    })

    if (missingColumns.length > 0) {
      errors.push(`Missing columns in mappings: ${missingColumns.join(', ')}`)
    }
  }

  return { errors }
}

/**
 * Combines the stored column check with the manifest compatibility check. The compatibility
 * part is computed on each render, so a new manifest updates the status without new requests.
 */
function getValidationStatus(spec: EntityResolutionListItem): ValidationStatus {
  const columnCheck = columnCheckCache.value[specKey(spec)]
  if (!columnCheck) {
    return {
      hasErrors: false,
      hasWarnings: true,
      errors: [],
      warnings: [
        validationLoading.value
          ? 'Checking specification compatibility.'
          : 'Specification compatibility has not been checked.',
      ],
    }
  }

  const status: ValidationStatus = {
    hasErrors: columnCheck.errors.length > 0,
    hasWarnings: false,
    errors: [...columnCheck.errors],
    warnings: [],
  }

  const compatibility = getCompatibility(spec)
  if (compatibility.status === 'unsupported' || compatibility.status === 'unknown') {
    status.hasErrors = true
    status.errors.push(compatibility.message ?? 'Reconciliation compatibility could not be verified.')
  } else if (compatibility.status === 'disabled') {
    status.hasWarnings = true
    status.warnings.push(compatibility.message ?? 'No remote service type configured')
  }

  return status
}

let columnCheckRun = 0

/**
 * Runs the column check for every listed specification and replaces the stored results when
 * all checks are done. Earlier results stay visible until then, so the status icons do not
 * reset while a check runs. Results from a run that a newer run has replaced are dropped.
 */
async function checkAllSpecificationColumns() {
  const run = ++columnCheckRun
  const specs = specifications.value
  if (!specs.length) {
    columnCheckCache.value = {}
    return
  }

  validationLoading.value = true
  try {
    const results = await Promise.all(
      specs.map(async (spec) => [specKey(spec), await checkSpecificationColumns(spec)] as const)
    )
    if (run === columnCheckRun) {
      columnCheckCache.value = Object.fromEntries(results)
    }
  } finally {
    if (run === columnCheckRun) {
      validationLoading.value = false
    }
  }
}

// ReconciliationView loads the specification list. This component only reacts to it.
// The store replaces the array on every load, so a shallow watch sees each new list.
watch(specifications, checkAllSpecificationColumns, { immediate: true })

watch(
  () => props.projectName,
  () => {
    entityFieldsRequests.clear()
    columnCheckCache.value = {}
  }
)
</script>

<style scoped>
.specifications-list {
  width: 100%;
}

.gap-1 {
  gap: 4px;
}

.gap-2 {
  gap: 8px;
}
</style>
