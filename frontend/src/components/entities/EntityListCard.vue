<template>
  <v-card variant="flat">
    <v-card-title class="d-flex align-center justify-space-between">
      <span>Entities</span>
      <div class="d-flex gap-2">
        <v-btn color="primary" size="small" prepend-icon="mdi-plus" @click="showCreateDialog = true">
          Add Entity
        </v-btn>
      </div>
    </v-card-title>

    <v-card-text>
      <!-- Search and Filter -->
      <v-row class="mb-4">
        <v-col cols="12" md="6">
          <v-text-field
            v-model="searchQuery"
            prepend-inner-icon="mdi-magnify"
            label="Search entities"
            variant="outlined"
            density="compact"
            clearable
            hide-details
          />
        </v-col>
        <v-col cols="12" md="6">
          <v-select
            v-model="filterType"
            :items="entityTypes"
            label="Filter by type"
            variant="outlined"
            density="compact"
            clearable
            hide-details
          />
        </v-col>
      </v-row>

      <!-- Loading State -->
      <div v-if="loading" class="text-center py-8">
        <v-progress-circular indeterminate color="primary" />
        <p class="mt-2 text-grey">Loading entities...</p>
      </div>

      <!-- Error State -->
      <v-alert v-else-if="error" type="error" variant="tonal">
        {{ error }}
      </v-alert>

      <!-- Empty State -->
      <div v-else-if="filteredEntities.length === 0" class="text-center py-8">
        <v-icon icon="mdi-cube-off-outline" size="64" color="grey" />
        <p class="text-h6 mt-4 mb-2">
          {{ searchQuery || filterType ? 'No matching entities' : 'No entities yet' }}
        </p>
        <p class="text-grey mb-4">
          {{
            searchQuery || filterType
              ? 'Try adjusting your search or filter'
              : 'Add entities to define your data structure'
          }}
        </p>
        <v-btn
          v-if="!searchQuery && !filterType"
          color="primary"
          prepend-icon="mdi-plus"
          @click="showCreateDialog = true"
        >
          Add First Entity
        </v-btn>
      </div>

      <!-- Entity List -->
      <v-list v-else density="compact">
        <v-list-item
          v-for="entity in filteredEntities"
          :key="entity.name"
          :value="entity.name"
          class="entity-list-item"
          @click="handleSelectEntity(entity)"
        >
          <template #prepend>
            <v-icon :icon="getEntityIcon(entity.entity_data.type)" size="small" />
          </template>

          <v-list-item-title class="entity-title-row">
            <span class="entity-name">{{ entity.name }}</span>
            <v-chip size="x-small" variant="outlined" class="mx-2">
              {{ entity.entity_data.type || 'entity' }}
            </v-chip>
            <v-chip v-if="entity.materialized?.enabled" size="x-small" color="primary" variant="flat" class="mr-2">
              <v-icon size="x-small" class="mr-1">mdi-database-check</v-icon>
              Materialized
            </v-chip>
            <v-chip v-if="hasExternalStorage(entity)" size="x-small" color="info" variant="tonal" class="mr-2">
              <v-icon size="x-small" class="mr-1">mdi-file-sync-outline</v-icon>
              <v-tooltip activator="parent" location="top">
                <div class="text-caption">
                  <strong>External Storage</strong><br />
                  Values loaded from: <code>{{ getStoragePath(entity) }}</code>
                </div>
              </v-tooltip>
              External
            </v-chip>
            <span v-if="entity.entity_data.source" class="text-caption text-medium-emphasis">
              Source: {{ entity.entity_data.source }}
            </span>
          </v-list-item-title>

          <template #append>
            <v-btn
              v-if="advisorEnabled"
              icon
              variant="text"
              size="x-small"
              :aria-label="`Ask the Advisor about ${entity.name}`"
              data-testid="ask-advisor"
              @click.stop="emit('ask-advisor', entity.name)"
            >
              <v-icon>mdi-chat-question-outline</v-icon>
              <v-tooltip activator="parent" location="top">Ask the Advisor</v-tooltip>
            </v-btn>
            <v-btn icon="mdi-pencil" variant="text" size="x-small" @click.stop="handleEditEntity(entity)" />
            <v-btn
              icon="mdi-delete"
              variant="text"
              size="x-small"
              color="error"
              @click.stop="handleDeleteClick(entity)"
            />
          </template>
        </v-list-item>
      </v-list>
    </v-card-text>

    <!-- Entity Form Dialog -->
    <entity-form-dialog
      v-model="showFormDialog"
      :project-name="projectName"
      :entity="selectedEntity"
      :mode="dialogMode"
      :initial-focus="pendingEditFocus"
      @saved="handleEntitySaved"
    />

    <!-- Delete Confirmation -->
    <delete-confirmation-dialog
      v-model="showDeleteDialog"
      :item-name="entityToDelete?.name"
      item-type="entity"
      @confirm="handleDeleteConfirm"
    />

    <!-- Success Snackbar -->
    <v-snackbar v-model="showSuccessSnackbar" color="success" timeout="3000">
      {{ successMessage }}
    </v-snackbar>
  </v-card>
</template>

<script setup lang="ts">
import { ref, computed, watch } from 'vue'
import { useEntities } from '@/composables'
import type { EntityResponse } from '@/api/entities'
import type { ValidationEntityFocus } from '@/types'
import EntityFormDialog from './EntityFormDialog.vue'
import DeleteConfirmationDialog from '@/components/common/DeleteConfirmationDialog.vue'

interface Props {
  projectName: string
  entityToEdit?: string | null
  entityEditFocus?: ValidationEntityFocus | null
  advisorEnabled?: boolean
}

interface Emits {
  (e: 'entity-updated'): void
  (e: 'entity-edit-request-consumed', entityName: string): void
  (e: 'ask-advisor', entityName: string): void
}

const props = withDefaults(defineProps<Props>(), { advisorEnabled: false })
const emit = defineEmits<Emits>()

const { entities, loading, error, remove } = useEntities({
  projectName: props.projectName,
  autoFetch: true,
})

// Local state
const searchQuery = ref('')
const filterType = ref<string | null>(null)
const showFormDialog = ref(false)
const showCreateDialog = ref(false)
const showDeleteDialog = ref(false)
const selectedEntity = ref<EntityResponse | null>(null)
const entityToDelete = ref<EntityResponse | null>(null)
const dialogMode = ref<'create' | 'edit'>('create')
const showSuccessSnackbar = ref(false)
const successMessage = ref('')

const pendingEntityToEdit = ref<string | null>(null)
// Edit focus for the next dialog opening. Captured when an edit request opens the
// dialog and cleared on close so a manual edit never shows stale guidance.
const pendingEditFocus = ref<ValidationEntityFocus | null>(null)

watch(
  () => props.entityToEdit,
  (entityName) => {
    pendingEntityToEdit.value = entityName ?? null
  },
  { immediate: true }
)

// Resolve edit requests once the requested entity is available in the loaded list.
watch(
  [pendingEntityToEdit, entities],
  ([entityName]) => {
    if (!entityName) {
      return
    }

    const entity = entities.value.find((entry) => entry.name === entityName)
    if (!entity) {
      return
    }

    handleEditEntity(entity)
    pendingEditFocus.value = props.entityEditFocus ?? null
    pendingEntityToEdit.value = null
    emit('entity-edit-request-consumed', entityName)
  },
  { immediate: true }
)

watch(showFormDialog, (open) => {
  if (!open) {
    pendingEditFocus.value = null
  }
})

// Computed
const entityTypes = computed(() => {
  const types = new Set<string>()
  entities.value.forEach((e) => {
    types.add((e.entity_data.type as string) || 'unknown')
  })
  return Array.from(types).map((type) => ({ title: type, value: type }))
})

const filteredEntities = computed(() => {
  let filtered = entities.value

  // Filter by search query
  if (searchQuery.value) {
    const query = searchQuery.value.toLowerCase()
    filtered = filtered.filter((e) => e.name.toLowerCase().includes(query))
  }

  // Filter by type
  if (filterType.value) {
    filtered = filtered.filter((e) => e.entity_data.type === filterType.value)
  }

  return filtered
})

// Methods
function getEntityIcon(type: unknown): string {
  switch (type) {
    case 'entity':
      return 'mdi-database'
    case 'sql':
      return 'mdi-code-braces'
    case 'fixed':
      return 'mdi-table-lock'
    case 'xlsx':
      return 'mdi-file-excel'
    case 'csv':
      return 'mdi-file-delimited'
    case 'openpyxl':
      return 'mdi-file-spreadsheet'
    default:
      return 'mdi-cube'
  }
}

function hasExternalStorage(entity: EntityResponse): boolean {
  const values = entity.entity_data.values
  return typeof values === 'string' && values.startsWith('@load:')
}

function getStoragePath(entity: EntityResponse): string {
  const values = entity.entity_data.values
  if (typeof values === 'string' && values.startsWith('@load:')) {
    return values.substring(6) // Strip "@load:" prefix
  }
  return ''
}

function handleSelectEntity(entity: EntityResponse) {
  pendingEditFocus.value = null
  selectedEntity.value = entity
  dialogMode.value = 'edit'
  showFormDialog.value = true
}

function handleEditEntity(entity: EntityResponse) {
  pendingEditFocus.value = null
  selectedEntity.value = entity
  dialogMode.value = 'edit'
  showFormDialog.value = true
}

function handleDeleteClick(entity: EntityResponse) {
  entityToDelete.value = entity
  showDeleteDialog.value = true
}

async function handleDeleteConfirm() {
  if (!entityToDelete.value) return

  try {
    await remove(entityToDelete.value.name)
    successMessage.value = `Entity "${entityToDelete.value.name}" deleted`
    showSuccessSnackbar.value = true
    emit('entity-updated')
    entityToDelete.value = null
  } catch (err) {
    console.error('Failed to delete entity:', err)
  }
}

async function handleEntitySaved(entityName: string, mappingPending = false) {
  const wasCreate = dialogMode.value === 'create'
  if (!mappingPending) {
    successMessage.value = wasCreate ? 'Entity created' : 'Entity updated'
    showSuccessSnackbar.value = true
  }
  emit('entity-updated')

  // If we just created an entity, switch to edit mode so tabs become available
  if (wasCreate) {
    // Entity is already in the list via reactive computed from store.createEntity()
    // Backend returned entity data, store added it to entities array, computed updated automatically
    const entity = entities.value?.find((e) => e.name === entityName)
    if (entity) {
      selectedEntity.value = entity
      dialogMode.value = 'edit'
    } else {
      console.warn(`Entity "${entityName}" not found in list - store sync issue`)
    }
  } else {
    const entity = entities.value?.find((item) => item.name === entityName)
    if (entity) {
      selectedEntity.value = entity
    }
  }
}

// Watch for create dialog trigger
watch(showCreateDialog, (newValue) => {
  if (newValue) {
    selectedEntity.value = null
    dialogMode.value = 'create'
    showFormDialog.value = true
    showCreateDialog.value = false
  }
})
</script>

<style scoped>
.entity-list-item {
  font-size: 0.9rem;
}

.entity-title-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px;
}

.entity-name {
  font-weight: 500;
  font-size: 0.9rem;
}

/* Compact mode adjustments */
.compact-mode .entity-list-item {
  font-size: 0.8125rem;
  min-height: 36px !important;
}

.compact-mode .entity-name {
  font-size: 0.8125rem;
}

.compact-mode .entity-title-row {
  gap: 2px;
}
</style>
