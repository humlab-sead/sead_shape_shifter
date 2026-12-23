/**
 * TypeScript types for project.
 */

import type { Entity } from './entity'
import type { ValidationError } from './validation'

export interface ProjectIdentityOverride {
  identity_tracking: 'tracked'
  reconciliation: 'allocate'
}

export interface ProjectMetadata {
  name: string
  description?: string | null
  version?: string | null
  data_provider_code?: string | null
  provider_schema?: string | null
  file_path?: string | null
  entity_count: number
  created_at?: string | null
  modified_at?: string | null
  is_valid?: boolean
  default_entity?: string | null
  target_model?: string | Record<string, unknown> | null
  identity_overrides?: Record<string, ProjectIdentityOverride> | null
}

export interface SeadChangeRequestDefaults {
  datatype?: string
  deploy_strategy?: 'inline_insert' | 'copy_csv' | 'inline_staging'
  author?: string
}

export interface IngesterProjectConfig {
  data_source?: string
  options?: {
    ignore_columns?: string[]
    do_register?: boolean
    explode?: boolean
  }
  defaults?: SeadChangeRequestDefaults
}

export interface Project {
  entities: Record<string, Entity>
  options?: Record<string, any>
  metadata?: ProjectMetadata | null
  load_warnings?: string[]
  load_errors?: ValidationError[]
}

export interface ProjectFileInfo {
  name: string
  path: string
  location: 'global' | 'local'
  size_bytes: number
  modified_at?: string | null
}

// Helper types for API operations
export interface ProjectListItem {
  name: string
  entity_count: number
  modified_at?: string | null
  is_valid?: boolean
}

export interface ProjectCreateRequest {
  name: string
  data_provider_code: string
  provider_schema: string
  entities?: Record<string, Entity>
  options?: Record<string, any>
}

export interface ProjectLoadRequest {
  file_path: string
}

export interface ProjectSaveRequest {
  file_path?: string
  create_backup?: boolean
}
