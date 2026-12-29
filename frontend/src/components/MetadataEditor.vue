<template>
  <v-card variant="outlined">
    <v-card-title>Project Metadata</v-card-title>
    <v-divider />

    <!-- Loading State -->
    <v-card-text v-if="loading" class="text-center py-8">
      <v-progress-circular indeterminate color="primary" />
      <p class="mt-4 text-grey">Updating metadata...</p>
    </v-card-text>

    <!-- Metadata Form -->
    <v-card-text v-else>
      <v-form ref="formRef" @submit.prevent="handleSave">
        <v-row dense>
          <v-col cols="12" sm="8">
            <v-text-field
              v-model="formData.name"
              label="Project Name"
              variant="outlined"
              density="comfortable"
              readonly
              :rules="[rules.required]"
              class="mb-4"
            >
              <template #prepend-inner>
                <v-icon icon="mdi-lock-outline" size="small" />
              </template>
              <template #append-inner>
                <v-tooltip
                  location="top"
                  max-width="400"
                  text="Project name is determined by the filename and cannot be edited here"
                >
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
            </v-text-field>
          </v-col>
          <v-col cols="12" sm="4">
            <v-text-field
              v-model="formData.version"
              label="Version"
              persistent-hint
              variant="outlined"
              density="comfortable"
              :rules="[rules.version]"
              class="mb-4"
            />
          </v-col>
        </v-row>

        <v-textarea
          v-model="formData.description"
          label="Description"
          persistent-hint
          variant="outlined"
          density="comfortable"
          rows="3"
          class="mb-4"
        />

        <div v-if="hasProviderBinding">
          <v-row dense>
            <v-col cols="12" sm="6">
              <v-text-field
                :model-value="providerDisplay"
                label="Data Provider"
                variant="outlined"
                density="comfortable"
                readonly
                class="mb-4"
              />
            </v-col>
            <v-col cols="12" sm="6">
              <v-text-field
                :model-value="formData.provider_schema"
                label="Provider Schema"
                variant="outlined"
                density="comfortable"
                readonly
                class="mb-4"
              />
            </v-col>
          </v-row>
        </div>
        <div v-else>
          <v-row dense>
            <v-col cols="12" sm="6">
              <v-select
                v-model="formData.data_provider_code"
                :items="providerOptions"
                :loading="providersLoading"
                :rules="[rules.required]"
                label="Data Provider"
                item-title="title"
                item-value="value"
                variant="outlined"
                density="comfortable"
                clearable
                class="mb-4"
              />
            </v-col>
            <v-col cols="12" sm="6">
              <v-select
                v-model="formData.provider_schema"
                :items="schemaOptions"
                :disabled="!formData.data_provider_code || providersLoading || schemaOptions.length === 0"
                :rules="[rules.required]"
                label="Provider Schema"
                item-title="title"
                item-value="value"
                variant="outlined"
                density="comfortable"
                clearable
                class="mb-4"
              />
            </v-col>
          </v-row>
          <v-alert v-if="providerListError" type="error" variant="tonal" class="mb-4">
            {{ providerListError }}
          </v-alert>
        </div>

        <v-row dense>
          <v-col cols="12" sm="6">
            <v-select
              v-model="formData.default_entity"
              :items="availableEntities"
              label="Default Entity"
              persistent-hint
              variant="outlined"
              density="comfortable"
              clearable
              class="mb-4"
            >
              <template #prepend-inner>
                <v-icon icon="mdi-cube-outline" />
              </template>
            </v-select>
          </v-col>
          <v-col cols="12" sm="6">
            <v-combobox
              v-model="formData.target_model"
              :items="targetModelItems"
              item-title="label"
              item-value="value"
              :return-object="false"
              :loading="yamlFilesLoading"
              label="Target Model"
              variant="outlined"
              density="comfortable"
              clearable
              class="mb-4"
              placeholder="@load: target_model.yml"
            >
              <template #prepend-inner>
                <v-icon icon="mdi-check-decagram-outline" size="small" />
              </template>
              <template #append-inner>
                <v-tooltip
                  location="top"
                  max-width="400"
                  text="Select a project-local or shared YAML target model, or type an @load: path. Shared models are read-only."
                >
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
              <template #no-data>
                <v-list-item>
                  <v-list-item-title class="text-caption text-grey">
                    {{ yamlFilesLoading ? 'Loading files...' : 'No YAML files found — type a path manually' }}
                  </v-list-item-title>
                </v-list-item>
              </template>
            </v-combobox>
          </v-col>
        </v-row>

        <v-divider class="my-4" />
        <div class="d-flex align-center ga-1 mb-4">
          <h3 class="text-subtitle-1">Identity strategy overrides</h3>
          <v-tooltip
            location="top"
            max-width="400"
            text="Override a reconciled target entity with the paired tracked/allocate strategy. The shared target model is not changed."
          >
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
        </div>

        <v-alert v-if="hasUnsavedTargetModel" type="info" variant="tonal" class="mb-4">
          Save the target model selection before choosing identity override entities.
        </v-alert>
        <v-alert v-else-if="identityOptionsError" type="error" variant="tonal" class="mb-4">
          {{ identityOptionsError }}
        </v-alert>
        <template v-else>
          <div class="d-flex align-center ga-2 mb-4">
            <v-select
              v-model="pendingIdentityEntity"
              :items="identityOverrideEntityItems"
              :loading="identityOptionsLoading"
              :disabled="identityOverrideEntityItems.length === 0"
              label="Target-model entity"
              item-title="title"
              item-value="value"
              variant="outlined"
              density="comfortable"
              hide-details
            />
            <v-btn
              prepend-icon="mdi-plus"
              :disabled="!pendingIdentityEntity || identityOptionsLoading"
              @click="addIdentityOverride"
            >
              Add
            </v-btn>
          </div>

          <v-alert
            v-if="identityOptionsLoaded && identityEntityOptions.length === 0"
            type="info"
            variant="tonal"
            class="mb-4"
          >
            Select and save a target model to configure identity overrides.
          </v-alert>

          <v-card v-for="entry in identityOverrideEntries" :key="entry.entityName" variant="tonal" class="mb-3 pa-3">
            <div class="d-flex align-center justify-space-between mb-2">
              <span class="text-subtitle-2">{{ entry.entityName }}</span>
              <v-btn
                icon="mdi-delete-outline"
                variant="text"
                color="error"
                :aria-label="`Remove identity override for ${entry.entityName}`"
                @click="removeIdentityOverride(entry.entityName)"
              />
            </div>
            <v-row dense>
              <v-col cols="12" sm="6">
                <v-text-field
                  :model-value="entry.override.identity_tracking"
                  label="Identity tracking"
                  variant="outlined"
                  density="comfortable"
                  readonly
                  hide-details
                />
              </v-col>
              <v-col cols="12" sm="6">
                <v-text-field
                  :model-value="entry.override.reconciliation"
                  label="Reconciliation"
                  variant="outlined"
                  density="comfortable"
                  readonly
                  hide-details
                />
              </v-col>
            </v-row>
          </v-card>
        </template>

        <v-alert v-if="error" type="error" variant="tonal" class="mb-4">
          {{ error }}
        </v-alert>

        <v-alert v-if="successMessage" type="success" variant="tonal" class="mb-4">
          {{ successMessage }}
        </v-alert>

        <div class="d-flex gap-2">
          <v-btn
            color="primary"
            prepend-icon="mdi-content-save"
            :disabled="
              !hasChanges ||
              (!hasProviderBinding &&
                (!formData.data_provider_code ||
                  !formData.provider_schema ||
                  providersLoading ||
                  providerListError !== null))
            "
            :loading="saving"
            @click="handleSave"
          >
            Save Metadata
          </v-btn>
          <v-btn variant="outlined" :disabled="!hasChanges" @click="handleReset"> Reset </v-btn>
        </div>
      </v-form>
    </v-card-text>
  </v-card>
</template>

<script setup lang="ts">
import { ref, computed, watch, onMounted } from 'vue'
import { useProjectStore } from '@/stores/project'
import { storeToRefs } from 'pinia'
import { projectsApi } from '@/api/projects'
import { dataProvidersApi, type DataProvider } from '@/api/data-providers'
import type { MetadataUpdateRequest, TargetModelEntityOption, TargetModelFileOption } from '@/api/projects'
import type { ProjectIdentityOverride } from '@/types'

const props = defineProps<{
  projectName: string
}>()

const projectStore = useProjectStore()
const { selectedProject, loading } = storeToRefs(projectStore)

const formRef = ref()
const saving = ref(false)
const error = ref<string | null>(null)
const successMessage = ref<string | null>(null)

// YAML files available to the target model picker
const targetModelFiles = ref<TargetModelFileOption[]>([])
const yamlFilesLoading = ref(false)
const identityEntityOptions = ref<TargetModelEntityOption[]>([])
const identityOptionsLoading = ref(false)
const identityOptionsLoaded = ref(false)
const identityOptionsError = ref<string | null>(null)
const pendingIdentityEntity = ref<string | null>(null)
const providers = ref<DataProvider[]>([])
const providersLoading = ref(false)
const providerListError = ref<string | null>(null)

async function loadTargetModelFiles() {
  yamlFilesLoading.value = true
  try {
    targetModelFiles.value = await projectsApi.listTargetModels(props.projectName)
  } catch {
    targetModelFiles.value = []
  } finally {
    yamlFilesLoading.value = false
  }
}

async function loadIdentityEntityOptions() {
  identityOptionsError.value = null
  identityOptionsLoaded.value = false
  if (hasUnsavedTargetModel.value) return

  identityOptionsLoading.value = true
  try {
    const response = await projectsApi.getTargetModelEntityOptions(props.projectName, true)
    identityEntityOptions.value = response.entities
    identityOptionsLoaded.value = true
  } catch {
    identityEntityOptions.value = []
    identityOptionsError.value = 'Could not load target-model entities. Check the target model and try again.'
  } finally {
    identityOptionsLoading.value = false
  }
}

async function loadProviders() {
  providersLoading.value = true
  providerListError.value = null
  try {
    providers.value = await dataProvidersApi.list()
    if (providers.value.length === 0) {
      providerListError.value = 'No registered data providers are available.'
    }
  } catch {
    providers.value = []
    providerListError.value = 'Could not load registered data providers. Try again later.'
  } finally {
    providersLoading.value = false
  }
}

const targetModelItems = computed(() => targetModelFiles.value)
const providerOptions = computed(() =>
  providers.value.map((provider) => ({ title: `${provider.name} (${provider.code})`, value: provider.code }))
)
const selectedProvider = computed(() =>
  providers.value.find((provider) => provider.code === formData.value.data_provider_code)
)
const schemaOptions = computed(() =>
  (selectedProvider.value?.schemas ?? []).map((schema) => ({
    title: schema.provider_schema,
    value: schema.provider_schema,
  }))
)
const providerDisplay = computed(() => {
  const code = formData.value.data_provider_code
  const provider = providers.value.find((entry) => entry.code === code)
  return code && provider ? `${provider.name} (${code})` : (code ?? '')
})

// Form data
const formData = ref<{
  name: string
  description: string | null
  version: string | null
  default_entity: string | null
  target_model: string | null
  identity_overrides: Record<string, ProjectIdentityOverride>
  data_provider_code: string | null
  provider_schema: string | null
}>({
  name: '',
  description: null,
  version: null,
  default_entity: null,
  target_model: null,
  identity_overrides: {},
  data_provider_code: null,
  provider_schema: null,
})

// Initial values for change detection
const initialValues = ref<typeof formData.value | null>(null)
const hasProviderBinding = computed(() =>
  Boolean(initialValues.value?.data_provider_code && initialValues.value?.provider_schema)
)

// Validation rules
const rules = {
  required: (value: string) => !!value || 'This field is required',
  version: (value: string | null) => {
    if (!value) return true
    const versionPattern = /^\d+\.\d+\.\d+$/
    return versionPattern.test(value) || 'Version must be in x.y.z format (e.g., 1.0.0)'
  },
}

// Computed
const availableEntities = computed(() => {
  if (!selectedProject.value?.entities) return []
  return Object.keys(selectedProject.value.entities)
})

const hasUnsavedTargetModel = computed(
  () => initialValues.value !== null && formData.value.target_model !== initialValues.value.target_model
)
const identityOverrideEntityItems = computed(() => {
  const existing = new Set(Object.keys(formData.value.identity_overrides))
  return identityEntityOptions.value
    .filter((entity) => !existing.has(entity.name))
    .map((entity) => ({ title: entity.name, value: entity.name }))
})
const identityOverrideEntries = computed(() =>
  Object.entries(formData.value.identity_overrides).map(([entityName, override]) => ({ entityName, override }))
)

const hasChanges = computed(() => {
  if (!initialValues.value) return false
  return (
    formData.value.name !== initialValues.value.name ||
    formData.value.description !== initialValues.value.description ||
    formData.value.version !== initialValues.value.version ||
    formData.value.default_entity !== initialValues.value.default_entity ||
    formData.value.target_model !== initialValues.value.target_model ||
    JSON.stringify(formData.value.identity_overrides) !== JSON.stringify(initialValues.value.identity_overrides) ||
    formData.value.data_provider_code !== initialValues.value.data_provider_code ||
    formData.value.provider_schema !== initialValues.value.provider_schema
  )
})

// Methods
function loadMetadata() {
  if (selectedProject.value?.metadata) {
    const metadata = selectedProject.value.metadata
    // target_model on ProjectMetadata may be a string (@load: ...) or (@include: ...) null; if it's an
    // object (resolved inline dict) we can't display it sensibly — show null instead.
    const rawTargetModel: string | null = typeof metadata.target_model === 'string' ? metadata.target_model : null
    formData.value = {
      name: metadata.name || props.projectName,
      description: metadata.description || null,
      version: metadata.version || null,
      default_entity: metadata.default_entity || null,
      target_model: rawTargetModel,
      identity_overrides: { ...(metadata.identity_overrides ?? {}) },
      data_provider_code: metadata.data_provider_code || null,
      provider_schema: metadata.provider_schema || null,
    }
    initialValues.value = { ...formData.value, identity_overrides: { ...formData.value.identity_overrides } }
  }
}

function addIdentityOverride() {
  if (!pendingIdentityEntity.value) return
  formData.value.identity_overrides = {
    ...formData.value.identity_overrides,
    [pendingIdentityEntity.value]: {
      identity_tracking: 'tracked',
      reconciliation: 'allocate',
    },
  }
  pendingIdentityEntity.value = null
}

function removeIdentityOverride(entityName: string) {
  const overrides = { ...formData.value.identity_overrides }
  delete overrides[entityName]
  formData.value.identity_overrides = overrides
}

async function handleSave() {
  error.value = null
  successMessage.value = null

  if (
    !hasProviderBinding.value &&
    (!formData.value.data_provider_code ||
      !formData.value.provider_schema ||
      providersLoading.value ||
      providerListError.value !== null)
  ) {
    error.value = providerListError.value ?? 'Select a registered data provider and provider schema before saving.'
    return
  }

  // Validate form
  const { valid } = await formRef.value.validate()
  if (!valid) {
    return
  }

  saving.value = true
  try {
    const updateData: MetadataUpdateRequest = {
      // Name is locked to filename, never send it for update
      description: formData.value.description,
      version: formData.value.version,
      default_entity: formData.value.default_entity,
      identity_overrides: formData.value.identity_overrides,
      ...(formData.value.target_model !== initialValues.value?.target_model
        ? { target_model: formData.value.target_model || null }
        : {}),
      ...(hasProviderBinding.value
        ? {}
        : {
            data_provider_code: formData.value.data_provider_code,
            provider_schema: formData.value.provider_schema,
          }),
    }

    await projectStore.updateMetadata(props.projectName, updateData)

    // Update initial values after successful save
    initialValues.value = { ...formData.value, identity_overrides: { ...formData.value.identity_overrides } }
    await loadIdentityEntityOptions()

    successMessage.value = 'Metadata updated successfully'

    // Clear success message after 3 seconds
    setTimeout(() => {
      successMessage.value = null
    }, 3000)
  } catch (err) {
    error.value = err instanceof Error ? err.message : 'Failed to update metadata'
  } finally {
    saving.value = false
  }
}

watch(
  () => formData.value.data_provider_code,
  (newCode, previousCode) => {
    if (newCode !== previousCode && !hasProviderBinding.value) {
      formData.value.provider_schema = null
    }
  }
)

function handleReset() {
  if (initialValues.value) {
    formData.value = { ...initialValues.value, identity_overrides: { ...initialValues.value.identity_overrides } }
  }
  error.value = null
  successMessage.value = null
}

// Watch for project changes
watch(
  () => selectedProject.value,
  () => {
    loadMetadata()
    void loadIdentityEntityOptions()
  },
  { immediate: true }
)

onMounted(() => {
  loadTargetModelFiles()
  void loadIdentityEntityOptions()
  loadProviders()
})
</script>
