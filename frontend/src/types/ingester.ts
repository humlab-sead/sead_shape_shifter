/**
 * TypeScript types for ingester functionality
 */

// The ingestion response reuses the execute API shape for output expectation checks.
import type { OutputExpectationResult } from '@/api/execute'

export interface IngesterMetadata {
  key: string
  name: string
  description: string
  version: string
  supported_formats: string[]
  deprecated?: boolean
  deprecation_message?: string | null
}

export interface SubmissionContextInput {
  submission_name: string
  project_name: string
  data_provider_code: string
  timestamp: string
  datatype: string
  identifier: string
  description?: string | null
  issue_identifier?: string | null
  author?: string | null
}

export interface PendingConfirmationReport {
  submission_name: string
  project_name: string
  binding_set_uuid?: string | null
  binding_set_state?: string | null
  blocked_entities: string[]
  blocked_rows: number
  outstanding_step: string
  operator_action: string
  rerun_instruction: string
}

export interface DeployArtifact {
  metadata?: Record<string, any>
  metadata_artifact?: Record<string, any>
  bundle_files?: Record<string, string>
}

export interface ValidateRequest {
  source: string
  project_name?: string
  config?: Record<string, any>
  submission_context?: SubmissionContextInput
  deploy_strategy?: string
}

export interface ValidateResponse {
  is_valid: boolean
  errors: string[]
  warnings: string[]
  infos: string[]
  pending_confirmation_report?: PendingConfirmationReport
  /** SIMS answered HTTP 409, so a run ID that was used before cannot be used again. */
  run_id_conflict?: boolean
}

export interface IngestRequest {
  source: string
  project_name?: string
  config?: Record<string, any>
  submission_name: string
  data_types: string
  output_folder?: string
  do_register?: boolean
  explode?: boolean
  submission_context?: SubmissionContextInput
  deploy_strategy?: string
}

export interface ProjectSubmissionOptions {
  submission_name: string
  timestamp: string
  datatype: string
  identifier: string
  description?: string | null
  issue_identifier?: string | null
  author?: string | null
  run_id?: string | null
}

export interface ProjectIngesterRequest {
  project_name: string
  translate?: boolean
  drop_foreign_keys?: boolean
  default_entity?: string | null
  submission_context: ProjectSubmissionOptions
  deploy_strategy?: string | null
}

export interface IngestResponse {
  success: boolean
  records_processed: number
  message: string
  submission_id?: number
  output_path?: string
  error_details?: string
  scope_name?: string | null
  run_id?: string | null
  deploy_artifact?: DeployArtifact
  pending_confirmation_report?: PendingConfirmationReport
  /** SIMS answered HTTP 409, so a run ID that was used before cannot be used again. */
  run_id_conflict?: boolean
  output_expectation_results: OutputExpectationResult[]
}

export interface DryRunResponse {
  success: boolean
  message: string
  output_path?: string | null
  error_details?: string | null
  scope_name?: string | null
  run_id?: string | null
  /** Number of distinct new SIMS identities per entity. */
  simulated_new_identities: Record<string, number>
  /** Number of SEAD lookups per table that were not made because they contain a placeholder ID. */
  skipped_sead_checks: Record<string, number>
  sims_checks_not_made: string[]
  output_expectation_results: OutputExpectationResult[]
}

export interface DatabaseConfig {
  host: string
  port: number
  dbname: string
  user: string
}

export interface IngesterConfig {
  database?: DatabaseConfig
  ignore_columns?: string[]
  [key: string]: any // Allow additional custom config
}
