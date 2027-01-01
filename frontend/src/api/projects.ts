/**
 * API service for project management
 */

import type {
  CustomGraphLayout,
  Project,
  ProjectFileInfo,
  ProjectIdentityOverride,
  ProjectMetadata,
  ValidationResult,
} from '@/types'
import { apiClient, apiRequest } from './client'

export interface ProjectCreateRequest {
  name: string
  data_provider_code: string
  provider_schema: string
  entities?: Record<string, unknown>
}

export interface BackupInfo {
  file_name: string
  created_at: number
}

export interface RestoreBackupRequest {
  backup_name: string
}

export interface MetadataUpdateRequest {
  name?: string | null
  description?: string | null
  version?: string | null
  default_entity?: string | null
  target_model?: string | null
  identity_overrides?: Record<string, ProjectIdentityOverride> | null
  data_provider_code?: string | null
  provider_schema?: string | null
}

export interface TargetModelFileOption {
  name: string
  label: string
  value: string
  location: 'project' | 'shared'
}

export type TargetModelEntityRole = 'fact' | 'lookup' | 'classifier' | 'bridge'

export interface TargetModelRequiredLink {
  path: string[]
  missing_entities: string[]
  required_when_has_new_rows: string | null
}

export interface TargetModelEntityOption {
  name: string
  role: TargetModelEntityRole | null
  required: boolean
  description: string | null
  target_table: string | null
  public_id: string | null
  required_columns: string[]
  required_links: TargetModelRequiredLink[]
}

export interface TargetModelEntityOptionsResponse {
  configured: boolean
  entities: TargetModelEntityOption[]
}

export type TargetModelDirectForeignKeysState = 'not_configured' | 'unresolvable' | 'resolved'

export interface TargetModelDirectForeignKeyOption {
  target_entity: string
  public_id: string
  target_table: string
}

export interface TargetModelDirectForeignKeysResponse {
  state: TargetModelDirectForeignKeysState
  relationships: TargetModelDirectForeignKeyOption[]
}

/**
 * Project API service
 */
export const projectsApi = {
  /**
   * List all projects
   */
  list: async (): Promise<ProjectMetadata[]> => {
    return apiRequest<ProjectMetadata[]>({
      method: 'GET',
      url: '/projects',
    })
  },

  /**
   * Get specific project
   */
  get: async (name: string): Promise<Project> => {
    return apiRequest<Project>({
      method: 'GET',
      url: `/projects/${name}`,
    })
  },

  /**
   * Force reload project from disk, invalidating server-side cache
   *
   * Useful when YAML file has been modified externally (manual edit, git pull, etc.)
   */
  refresh: async (name: string): Promise<Project> => {
    return apiRequest<Project>({
      method: 'POST',
      url: `/projects/${name}/refresh`,
    })
  },

  /**
   * Create new project
   */
  create: async (data: ProjectCreateRequest): Promise<Project> => {
    return apiRequest<Project>({
      method: 'POST',
      url: '/projects',
      data,
    })
  },

  /**
   * Update project metadata
   */
  updateMetadata: async (name: string, data: MetadataUpdateRequest): Promise<Project> => {
    return apiRequest<Project>({
      method: 'PATCH',
      url: `/projects/${name}/metadata`,
      data,
    })
  },

  /**
   * Delete project
   */
  delete: async (name: string): Promise<void> => {
    return apiRequest<void>({
      method: 'DELETE',
      url: `/projects/${name}`,
    })
  },

  /**
   * Copy project to new name
   */
  copy: async (sourceName: string, targetName: string): Promise<Project> => {
    return apiRequest<Project>({
      method: 'POST',
      url: `/projects/${sourceName}/copy`,
      data: { target_name: targetName },
    })
  },

  /**
   * Validate project
   */
  validate: async (name: string): Promise<ValidationResult> => {
    return apiRequest<ValidationResult>({
      method: 'POST',
      url: `/projects/${name}/validate`,
    })
  },

  /**
   * List backups for project
   */
  listBackups: async (name: string): Promise<BackupInfo[]> => {
    return apiRequest<BackupInfo[]>({
      method: 'GET',
      url: `/projects/${name}/backups`,
    })
  },

  /**
   * Restore project from backup
   */
  restore: async (name: string, data: RestoreBackupRequest): Promise<Project> => {
    return apiRequest<Project>({
      method: 'POST',
      url: `/projects/${name}/restore`,
      data,
    })
  },

  /**
   * Get currently active project name
   */
  getActive: async (): Promise<{ name: string | null }> => {
    return apiRequest<{ name: string | null }>({
      method: 'GET',
      url: '/projects/active/name',
    })
  },

  /**
   * Activate (load) a project
   */
  activate: async (name: string): Promise<Project> => {
    return apiRequest<Project>({
      method: 'POST',
      url: `/projects/${name}/activate`,
    })
  },

  /**
   * Get data sources connected to a project
   * Returns a map of data source names to their configurations.
   * Configurations can be either:
   * - String references: "@include: filename.yml"
   * - Inline objects: {driver: "postgresql", options: {...}}
   */
  getDataSources: async (name: string): Promise<Record<string, string | Record<string, any>>> => {
    return apiRequest<Record<string, string | Record<string, any>>>({
      method: 'GET',
      url: `/projects/${name}/data-sources`,
    })
  },

  /**
   * Connect a data source to a project
   */
  connectDataSource: async (name: string, sourceName: string, sourceFilename: string): Promise<Project> => {
    return apiRequest<Project>({
      method: 'POST',
      url: `/projects/${name}/data-sources`,
      data: {
        source_name: sourceName,
        source_filename: sourceFilename,
      },
    })
  },

  /**
   * Disconnect a data source from a project
   */
  disconnectDataSource: async (name: string, sourceName: string): Promise<Project> => {
    return apiRequest<Project>({
      method: 'DELETE',
      url: `/projects/${name}/data-sources/${sourceName}`,
    })
  },

  /**
   * List files available for a project (uploads directory)
   */
  listFiles: async (name: string, extensions?: string[]): Promise<ProjectFileInfo[]> => {
    // Build query string manually to handle multiple ext parameters correctly
    const params = new URLSearchParams()
    if (extensions && extensions.length > 0) {
      extensions.forEach((ext) => params.append('ext', ext))
    }

    const query = params.toString()
    const url = query ? `/projects/${name}/files?${query}` : `/projects/${name}/files`

    return apiRequest<ProjectFileInfo[]>({
      method: 'GET',
      url,
    })
  },

  /**
   * Return file actions available to the current user for a project
   */
  getFileCapabilities: async (name: string): Promise<{ can_share_with_all_projects: boolean }> => {
    return apiRequest<{ can_share_with_all_projects: boolean }>({
      method: 'GET',
      url: `/projects/${name}/files/capabilities`,
    })
  },

  /**
   * Copy a project file into the global shared-data directory
   */
  shareFile: async (name: string, filename: string): Promise<ProjectFileInfo> => {
    return apiRequest<ProjectFileInfo>({
      method: 'POST',
      url: `/projects/${name}/files/${encodeURIComponent(filename)}/share`,
    })
  },

  /**
   * Delete a project file that is not referenced by a local entity
   */
  deleteFile: async (name: string, filename: string): Promise<void> => {
    return apiRequest<void>({
      method: 'DELETE',
      url: `/projects/${name}/files/${encodeURIComponent(filename)}`,
    })
  },

  /**
   * List project-local and shared YAML files available as target models
   */
  listTargetModels: async (name: string): Promise<TargetModelFileOption[]> => {
    return apiRequest<TargetModelFileOption[]>({
      method: 'GET',
      url: `/projects/${name}/target-models`,
    })
  },

  /**
   * Get missing entity choices from the project's associated target model
   */
  getTargetModelEntityOptions: async (
    name: string,
    includeConfigured = false
  ): Promise<TargetModelEntityOptionsResponse> => {
    return apiRequest<TargetModelEntityOptionsResponse>({
      method: 'GET',
      url: `/projects/${name}/target-model-entities${includeConfigured ? '?include_configured=true' : ''}`,
    })
  },

  /**
   * Get direct target-model foreign keys eligible for a direct target ID
   */
  getTargetModelDirectForeignKeys: async (
    name: string,
    entityName: string
  ): Promise<TargetModelDirectForeignKeysResponse> => {
    return apiRequest<TargetModelDirectForeignKeysResponse>({
      method: 'GET',
      url: `/projects/${name}/target-model-direct-foreign-keys/${encodeURIComponent(entityName)}`,
    })
  },

  /**
   * Upload a file into the project's uploads directory
   */
  uploadFile: async (name: string, file: File, overwrite = false): Promise<ProjectFileInfo> => {
    const formData = new FormData()
    formData.append('file', file)
    if (overwrite) {
      formData.append('overwrite', 'true')
    }

    // Use apiClient directly instead of apiRequest to ensure proper FormData handling
    const response = await apiClient.post<ProjectFileInfo>(`/projects/${name}/files`, formData, {
      headers: {
        'Content-Type': 'multipart/form-data',
      },
    })
    return response.data
  },

  getRawYaml: async (name: string): Promise<{ yaml_content: string }> => {
    return apiRequest<{ yaml_content: string }>({
      method: 'GET',
      url: `/projects/${name}/raw-yaml`,
    })
  },

  /**
   * Update project with raw YAML content.
   *
   * The save is refused with status 409 when the file no longer has the text in originalContent.
   */
  updateRawYaml: async (name: string, yamlContent: string, originalContent: string | null): Promise<Project> => {
    return apiRequest<Project>({
      method: 'PUT',
      url: `/projects/${name}/raw-yaml`,
      data: { yaml_content: yamlContent, original_content: originalContent },
    })
  },

  /**
   * Get the configured project-local or shared target model file as raw YAML
   */
  getTargetModelYaml: async (name: string): Promise<{ yaml_content: string }> => {
    return apiRequest<{ yaml_content: string }>({
      method: 'GET',
      url: `/projects/${name}/target-model-yaml`,
    })
  },

  /**
   * Update the project-local target model file with raw YAML content.
   *
   * The save is refused with status 409 when the file no longer has the text in originalContent.
   */
  updateTargetModelYaml: async (
    name: string,
    yamlContent: string,
    originalContent: string | null
  ): Promise<Project> => {
    return apiRequest<Project>({
      method: 'PUT',
      url: `/projects/${name}/target-model-yaml`,
      data: { yaml_content: yamlContent, original_content: originalContent },
    })
  },

  /**
   * Download target model documentation in specified format
   */
  downloadTargetModelDocs: async (
    name: string,
    format: 'html' | 'markdown' | 'excel' | 'schema-reference'
  ): Promise<Blob> => {
    const response = await apiClient.get(`/projects/${name}/target-model-docs`, {
      params: { format },
      responseType: 'blob',
    })
    return response.data
  },

  /**
   * Get custom graph layout for project
   */
  getLayout: async (name: string): Promise<{ layout: CustomGraphLayout; has_custom_layout: boolean }> => {
    return apiRequest<{ layout: CustomGraphLayout; has_custom_layout: boolean }>({
      method: 'GET',
      url: `/projects/${name}/layout`,
    })
  },

  /**
   * Save custom graph layout for project
   */
  saveLayout: async (name: string, layout: CustomGraphLayout): Promise<{ entities_positioned: number }> => {
    return apiRequest<{ entities_positioned: number }>({
      method: 'PUT',
      url: `/projects/${name}/layout`,
      data: { layout },
    })
  },

  /**
   * Clear custom graph layout for project
   */
  clearLayout: async (name: string): Promise<void> => {
    return apiRequest<void>({
      method: 'DELETE',
      url: `/projects/${name}/layout`,
    })
  },
}
