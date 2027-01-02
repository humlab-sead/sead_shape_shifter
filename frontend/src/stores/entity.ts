import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { api } from '@/api'
import type {
  EntityResponse,
  EntityCreateRequest,
  EntityUpdateRequest,
  MappingSyncPending,
  MappingSyncRetryResult,
} from '@/api/entities'

/** A change to a saved entity that the editor opens as an unsaved change. */
export interface EntityDraft {
  /** The whole configuration of the entity with the change, without its name. */
  configuration: Record<string, unknown>
  changedSettings: string[]
}

export const useEntityStore = defineStore('entity', () => {
  // State
  const entities = ref<EntityResponse[]>([])
  const selectedEntity = ref<EntityResponse | null>(null)
  const currentProjectName = ref<string | null>(null)
  const completedCacheProjectName = ref<string | null>(null)
  const loading = ref(false)
  const error = ref<string | null>(null)
  const hasUnsavedChanges = ref(false)
  const conflictInfo = ref<{
    entityName: string
    currentEtag: string
    currentEntity: Record<string, unknown>
  } | null>(null)
  // Pending mapping changes from a partial fixed-row save, scoped to one project/entity.
  const mappingSyncPending = ref<MappingSyncPending | null>(null)
  const mappingSyncRetrying = ref(false)
  let entityFetchGeneration = 0

  // Overlay state
  const showEditorOverlay = ref(false)
  const overlayEntityName = ref<string | null>(null)
  const overlayInitialTab = ref<'form' | 'yaml'>('form')
  const overlayDraft = ref<EntityDraft | null>(null)

  // Diagnostic logging helper for state sync debugging
  // function logState(action: string, details: Record<string, unknown> = {}) {
  //   console.info(`[EntityStore] ${action}`, {
  //     ...details,
  //     currentProject: currentProjectName.value,
  //     entityCount: entities.value.length,
  //     entityNames: entities.value.map((e) => e.name),
  //     timestamp: new Date().toISOString(),
  //   })
  // }

  function syncSelectedEntityFromList() {
    const selectedName = selectedEntity.value?.name
    if (!selectedName) {
      return
    }

    const refreshedEntity = entities.value.find((entity: EntityResponse) => entity.name === selectedName)
    selectedEntity.value = refreshedEntity ?? null
  }

  function getCompletedEntitiesFor(projectName: string): EntityResponse[] | null {
    if (currentProjectName.value !== projectName || completedCacheProjectName.value !== projectName) {
      return null
    }

    return entities.value
  }

  function retainCacheOwnershipForMutation(projectName: string) {
    if (currentProjectName.value !== projectName || completedCacheProjectName.value !== projectName) {
      completedCacheProjectName.value = null
    }
  }

  function syncCachedEntity(entity: EntityResponse, projectName?: string) {
    if (!projectName) {
      completedCacheProjectName.value = null
    } else {
      retainCacheOwnershipForMutation(projectName)
    }

    const index = entities.value.findIndex((cachedEntity: EntityResponse) => cachedEntity.name === entity.name)

    if (index === -1) {
      entities.value.push(entity)
    } else {
      entities.value[index] = entity
    }

    if (selectedEntity.value?.name === entity.name) {
      selectedEntity.value = entity
    }
  }

  // Getters
  const entitiesByType = computed(() => {
    const grouped: Record<string, EntityResponse[]> = {}
    entities.value.forEach((entity: EntityResponse) => {
      const type = (entity.entity_data.type as string) || 'unknown'
      if (!grouped[type]) {
        grouped[type] = []
      }
      grouped[type].push(entity)
    })
    return grouped
  })

  const entityCount = computed(() => entities.value.length)

  const sortedEntities = computed(() => {
    return [...entities.value].sort((a, b) => a.name.localeCompare(b.name))
  })

  const entityByName = computed(() => {
    return (name: string) => entities.value.find((e: EntityResponse) => e.name === name)
  })

  const rootEntities = computed(() => {
    return entities.value.filter((e: EntityResponse) => !e.entity_data.source)
  })

  const childrenOf = computed(() => {
    return (parentName: string) => {
      return entities.value.filter((e: EntityResponse) => e.entity_data.source === parentName)
    }
  })

  const hasForeignKeys = computed(() => {
    return (entityName: string) => {
      const entity = entities.value.find((e: EntityResponse) => e.name === entityName)
      const foreignKeys = entity?.entity_data.foreign_keys
      return Array.isArray(foreignKeys) && foreignKeys.length > 0
    }
  })

  // Actions
  async function fetchEntities(projectName: string) {
    // logState('fetchEntities:before', { projectName })
    const requestGeneration = ++entityFetchGeneration
    loading.value = true
    error.value = null
    currentProjectName.value = projectName
    completedCacheProjectName.value = null
    try {
      const fetchedEntities = await api.entities.list(projectName)
      if (requestGeneration !== entityFetchGeneration) {
        return
      }

      entities.value = fetchedEntities
      syncSelectedEntityFromList()
      completedCacheProjectName.value = projectName
      // logState('fetchEntities:after', { projectName })
    } catch (err) {
      if (requestGeneration === entityFetchGeneration) {
        error.value = err instanceof Error ? err.message : 'Failed to fetch entities'
      }
      throw err
    } finally {
      if (requestGeneration === entityFetchGeneration) {
        loading.value = false
      }
    }
  }

  async function selectEntity(_projectName: string, entityName: string) {
    loading.value = true
    error.value = null
    try {
      // Use client-cached entity (instant, no server round-trip)
      // Values are lazy-loaded separately via /values endpoint in EntityFormDialog
      const entity = entityByName.value(entityName)
      if (!entity) {
        throw new Error(`Entity '${entityName}' not found in cache`)
      }
      selectedEntity.value = entity
      hasUnsavedChanges.value = false
      return selectedEntity.value
    } catch (err) {
      error.value = err instanceof Error ? err.message : 'Failed to select entity'
      throw err
    } finally {
      loading.value = false
    }
  }

  async function createEntity(projectName: string, data: EntityCreateRequest) {
    // logState('createEntity:before', { projectName, entityName: data.name })
    loading.value = true
    error.value = null
    try {
      const entity = await api.entities.create(projectName, data)
      retainCacheOwnershipForMutation(projectName)
      entities.value.push(entity)
      selectedEntity.value = entity
      hasUnsavedChanges.value = false

      // logState('createEntity:after', { projectName, entityName: data.name })

      return entity
    } catch (err) {
      error.value = err instanceof Error ? err.message : 'Failed to create entity'
      throw err
    } finally {
      loading.value = false
    }
  }

  async function updateEntity(projectName: string, entityName: string, data: EntityUpdateRequest) {
    loading.value = true
    error.value = null
    conflictInfo.value = null
    try {
      const ifMatch = entityByName.value(entityName)?.etag ?? selectedEntity.value?.etag
      const entity = await api.entities.update(projectName, entityName, data, ifMatch)
      retainCacheOwnershipForMutation(projectName)

      // Update entity in list
      const index = entities.value.findIndex((e: EntityResponse) => e.name === entityName)
      if (index !== -1) {
        entities.value[index] = entity
      } else {
        syncCachedEntity(entity, projectName)
      }

      selectedEntity.value = entity
      hasUnsavedChanges.value = false

      // Retain or clear pending mapping changes for this project/entity only.
      if (entity.mapping_sync) {
        mappingSyncPending.value = entity.mapping_sync
      } else if (isPendingFor(projectName, entityName)) {
        mappingSyncPending.value = null
      }

      // Note: Backend already persists entity to disk.
      // Don't call refreshProjectState() here as it causes component recreation
      // which resets dialog state (closes the entity editor).

      return entity
    } catch (err: unknown) {
      const axiosErr = err as {
        response?: {
          status?: number
          data?: {
            detail?: { context?: { current_etag?: string; current_entity?: Record<string, unknown> }; message?: string }
          }
        }
      }
      const detail = axiosErr?.response?.data?.detail
      if (axiosErr?.response?.status === 409 && detail?.context?.current_etag) {
        const ctx = detail.context
        conflictInfo.value = {
          entityName,
          currentEtag: ctx?.current_etag ?? '',
          currentEntity: ctx?.current_entity ?? {},
        }
      }
      error.value = detail?.message ?? (err instanceof Error ? err.message : 'Failed to update entity')
      throw err
    } finally {
      loading.value = false
    }
  }

  async function deleteEntity(projectName: string, entityName: string) {
    // logState('deleteEntity:before', { projectName, entityName })
    loading.value = true
    error.value = null
    try {
      await api.entities.delete(projectName, entityName)
      retainCacheOwnershipForMutation(projectName)
      entities.value = entities.value.filter((e: EntityResponse) => e.name !== entityName)
      if (selectedEntity.value?.name === entityName) {
        selectedEntity.value = null
      }
      // logState('deleteEntity:after', { projectName, entityName })
    } catch (err) {
      error.value = err instanceof Error ? err.message : 'Failed to delete entity'
      throw err
    } finally {
      loading.value = false
    }
  }

  function markAsChanged() {
    hasUnsavedChanges.value = true
  }

  function clearError() {
    error.value = null
  }

  function isPendingFor(projectName: string, entityName: string): boolean {
    const pending = mappingSyncPending.value
    return !!pending && pending.project === projectName && pending.entity === entityName
  }

  function setMappingSyncPending(pending: MappingSyncPending | null) {
    mappingSyncPending.value = pending
  }

  async function retryMappingSync(projectName: string, entityName: string): Promise<MappingSyncRetryResult | null> {
    const pending = mappingSyncPending.value
    if (!pending) {
      return null
    }
    mappingSyncRetrying.value = true
    try {
      const result = await api.entities.retryFixedEntityMapping(projectName, entityName, pending)
      mappingSyncPending.value = null
      return result
    } finally {
      mappingSyncRetrying.value = false
    }
  }

  function reset() {
    // logState('reset:before')
    entityFetchGeneration += 1
    entities.value = []
    selectedEntity.value = null
    currentProjectName.value = null
    completedCacheProjectName.value = null
    loading.value = false
    error.value = null
    hasUnsavedChanges.value = false
    showEditorOverlay.value = false
    overlayEntityName.value = null
    overlayDraft.value = null
    mappingSyncPending.value = null
    // logState('reset:after')
  }

  // Overlay management
  /** Opens the editor with the saved entity, or with a draft of it that is not saved yet. */
  function openEditorOverlay(
    entityName: string,
    initialTab: 'form' | 'yaml' = 'form',
    draft: EntityDraft | null = null
  ) {
    overlayEntityName.value = entityName
    overlayInitialTab.value = initialTab
    overlayDraft.value = draft
    showEditorOverlay.value = true
  }

  function closeEditorOverlay() {
    showEditorOverlay.value = false
    overlayEntityName.value = null
    overlayInitialTab.value = 'form'
    overlayDraft.value = null
  }

  return {
    // State
    entities,
    selectedEntity,
    currentProjectName,
    loading,
    error,
    hasUnsavedChanges,
    conflictInfo,
    mappingSyncPending,
    mappingSyncRetrying,
    showEditorOverlay,
    overlayEntityName,
    overlayInitialTab,
    overlayDraft,
    // Getters
    entitiesByType,
    entityCount,
    sortedEntities,
    entityByName,
    rootEntities,
    childrenOf,
    hasForeignKeys,
    getCompletedEntitiesFor,
    syncCachedEntity,
    // Actions
    fetchEntities,
    selectEntity,
    createEntity,
    updateEntity,
    deleteEntity,
    markAsChanged,
    clearError,
    setMappingSyncPending,
    retryMappingSync,
    reset,
    openEditorOverlay,
    closeEditorOverlay,
  }
})
