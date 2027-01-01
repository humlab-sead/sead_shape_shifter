/**
 * API client for the AI Project Advisor
 */

import { apiClient, apiRequest } from './client'

export interface AdvisorStatus {
  enabled: boolean
}

export interface AdvisorQuestionRequest {
  question: string
  /** The conversation to continue. The backend opens a new one without it. */
  conversation_id?: string | null
  /** The entity that the user has selected. */
  entity_name?: string | null
}

export interface AdvisorQuestionResponse {
  operation_id: string
  conversation_id: string
}

/** Something that the Advisor looked at. The backend builds the list from the tool calls that ran. */
export interface AdvisorSource {
  kind: 'project' | 'entity' | 'check'
  label: string
}

/** One event of the progress stream. The last one has the status completed, failed, or cancelled. */
export type AdvisorOperation =
  | { status: 'pending' | 'running' | 'cancelled'; message: string }
  | { status: 'completed'; message: string; metadata: { answer: string; sources: AdvisorSource[] } }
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
