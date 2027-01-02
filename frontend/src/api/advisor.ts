/**
 * API client for the AI Project Advisor
 */

import type { ValidationError, ValidationSeverity } from '@/types'
import { apiClient, apiRequest } from './client'

export interface AdvisorStatus {
  enabled: boolean
}

/** The parts of a validation message that the backend accepts. Its metadata can contain source values. */
export type AdvisorValidationMessage = Pick<
  ValidationError,
  'severity' | 'category' | 'entity' | 'field' | 'code' | 'message' | 'suggestion'
>

export interface AdvisorQuestionRequest {
  question: string
  /** The conversation to continue. The backend opens a new one without it. */
  conversation_id?: string | null
  /** The entity that the user has selected. */
  entity_name?: string | null
  /** The validation message that the user has selected. */
  validation_message?: AdvisorValidationMessage | null
}

export interface AdvisorQuestionResponse {
  operation_id: string
  conversation_id: string
}

/** Something that the Advisor looked at. The backend builds the list from the tool calls that ran. */
export interface AdvisorSource {
  kind: 'project' | 'entity' | 'check' | 'preview' | 'target_model' | 'document'
  label: string
}

/** A change to a saved entity that passed the checks. It is only saved when the user saves it in the editor. */
export interface AdvisorSuggestion {
  entity_name: string
  /** The version of the saved entity that the change was made for. */
  base_etag: string
  /** The whole configuration of the entity with the change, without its name. */
  configuration: Record<string, unknown>
  changed_settings: string[]
  /** What the saved entity has and the change does not, such as `foreign_keys[sample_type].constraints`. */
  removed_settings: string[]
  /** A unified diff of the two configurations as YAML. */
  difference: string
  /** Null when the saved entity cannot be previewed. */
  rows_before: number | null
  rows_after: number
  messages: { severity: ValidationSeverity; text: string }[]
  not_checked: string[]
}

/** One event of the progress stream. The last one has the status completed, failed, or cancelled. */
export type AdvisorOperation =
  | { status: 'pending' | 'running' | 'cancelled'; message: string }
  | {
      status: 'completed'
      message: string
      metadata: { answer: string; sources: AdvisorSource[]; suggestion: AdvisorSuggestion | null }
    }
  | { status: 'failed'; message: string; error: string }

export const advisorApi = {
  /**
   * Fetch whether the Advisor is configured in this deployment
   */
  getStatus: async (projectName: string): Promise<AdvisorStatus> => {
    return apiRequest<AdvisorStatus>({ method: 'GET', url: `/projects/${projectName}/advisor` })
  },

  /**
   * Start answering a question. Returns before the answer is ready
   */
  ask: async (projectName: string, request: AdvisorQuestionRequest): Promise<AdvisorQuestionResponse> => {
    return apiRequest<AdvisorQuestionResponse>({
      method: 'POST',
      url: `/projects/${projectName}/advisor/questions`,
      data: request,
    })
  },

  /**
   * Cancel a running question. Does nothing when the answer is already there
   */
  cancel: async (operationId: string): Promise<void> => {
    await apiRequest<void>({ method: 'POST', url: `/advisor/questions/${operationId}/cancel` })
  },

  /**
   * Return the address for an EventSource that reads the progress and the answer
   */
  streamUrl: (operationId: string): string => {
    return `${apiClient.defaults.baseURL}/operations/${operationId}/stream`
  },
}
