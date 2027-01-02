/**
 * The chat with the AI Project Advisor about the open project.
 *
 * Each question runs in the background on the server. The store reads its progress and answer from an event stream.
 * The server stops a question when nobody reads its stream, so a lost stream cannot be continued.
 */

import { ref } from 'vue'
import { defineStore } from 'pinia'
import {
  advisorApi,
  type AdvisorOperation,
  type AdvisorQuestionRequest,
  type AdvisorSource,
  type AdvisorSuggestion,
  type AdvisorValidationMessage,
} from '@/api/advisor'
import type { ValidationError } from '@/types'
import { formatErrorMessage } from '@/utils/errors'

/** The entity or validation message that a question is about. */
export type AdvisorSelection = { kind: 'entity'; entityName: string } | { kind: 'message'; message: ValidationError }

export interface AdvisorMessage {
  role: 'user' | 'advisor'
  text: string
  sources: AdvisorSource[]
  /** Only for a question: the item that was selected when it was sent. */
  selection?: AdvisorSelection
  /** Only for an answer: a change to an entity that the user can open in the editor. */
  suggestion?: AdvisorSuggestion
  /** Only for an answer: the milliseconds from sending the question until the answer arrived. */
  responseMs?: number
}

const CONNECTION_LOST = 'The connection was lost. Send the question again.'
const CANCEL_FAILED = 'The question could not be cancelled. Try again.'
const MESSAGE_QUESTION = 'What does this message mean, and how can I fix it?'

/** The backend rejects a validation message with a longer text. */
const MAX_MESSAGE_LENGTH = 4000

export const useAdvisorStore = defineStore('advisor', () => {
  // State
  const projectName = ref<string | null>(null)
  const enabled = ref(false)
  const messages = ref<AdvisorMessage[]>([])
  const conversationId = ref<string | null>(null)
  /** The text in the input field. A question without an answer is put back here, so that it can be sent again. */
  const draft = ref('')
  /** The item that the next question is about. It is sent once, and comes back together with the text. */
  const selection = ref<AdvisorSelection | null>(null)
  const loading = ref(false)
  const cancelling = ref(false)
  const progress = ref<string | null>(null)
  const error = ref<string | null>(null)

  let operationId: string | null = null
  let stream: EventSource | null = null
  /** Changes when a question starts or ends. A response that arrives with an older number is ignored. */
  let currentQuestion = 0
  /** When the running question was sent, on the clock of `performance.now()`. */
  let sentAt = 0

  /** Reads whether the Advisor is available, and clears the chat when it was about another project. */
  async function openProject(name: string): Promise<void> {
    if (name !== projectName.value) {
      startNewChat()
      draft.value = ''
      selection.value = null
      enabled.value = false
      projectName.value = name
    }

    let isEnabled = false
    try {
      isEnabled = (await advisorApi.getStatus(name)).enabled
    } catch {
      // The API client has logged the error. The rest of the page works without the Advisor.
    }
    if (name === projectName.value) enabled.value = isEnabled
  }

  /** Selects the item that the next question is about, or nothing. Suggests a question about a validation message. */
  function select(selected: AdvisorSelection | null): void {
    // The suggested question makes no sense without the message.
    if (draft.value === MESSAGE_QUESTION) draft.value = ''
    if (selected?.kind === 'message' && !draft.value.trim()) draft.value = MESSAGE_QUESTION
    selection.value = selected
  }

  /** Sends the text in the input field with the selected item, and starts reading its progress. */
  async function ask(): Promise<void> {
    const question = draft.value.trim()
    if (!question || !projectName.value || loading.value) return

    const questionNumber = ++currentQuestion
    sentAt = performance.now()
    const selected = selection.value
    messages.value.push({ role: 'user', text: question, sources: [], selection: selected ?? undefined })
    draft.value = ''
    selection.value = null
    error.value = null
    progress.value = 'Sending the question'
    loading.value = true

    try {
      const started = await advisorApi.ask(projectName.value, {
        question,
        conversation_id: conversationId.value,
        ...describeSelection(selected),
      })
      if (questionNumber !== currentQuestion) {
        // The question was cancelled or the chat was cleared in the meantime, so nobody will read this answer.
        void advisorApi.cancel(started.operation_id).catch(() => undefined)
        return
      }
      conversationId.value = started.conversation_id
      operationId = started.operation_id
      readStream(started.operation_id)
    } catch (err) {
      if (questionNumber === currentQuestion) returnQuestion(formatErrorMessage(err).message)
    }
  }

  /** Asks the server to stop the running question. The stream then reports that it was cancelled. */
  async function cancel(): Promise<void> {
    if (!loading.value || cancelling.value) return
    if (!operationId) {
      // The server has not confirmed the question yet. `ask` cancels it when it does.
      returnQuestion(null)
      return
    }

    const questionNumber = currentQuestion
    error.value = null
    cancelling.value = true
    try {
      await advisorApi.cancel(operationId)
    } catch {
      if (questionNumber === currentQuestion) {
        cancelling.value = false
        error.value = CANCEL_FAILED
      }
    }
  }

  /** Clears the chat and stops a running question. Keeps the text in the input field and the selected item. */
  function startNewChat(): void {
    endQuestion()
    messages.value = []
    conversationId.value = null
    error.value = null
  }

  function readStream(id: string): void {
    stream = new EventSource(advisorApi.streamUrl(id), { withCredentials: true })
    stream.onmessage = (event: MessageEvent<string>) => {
      const operation = JSON.parse(event.data) as AdvisorOperation
      switch (operation.status) {
        case 'completed':
          messages.value.push({
            role: 'advisor',
            text: operation.metadata.answer,
            sources: operation.metadata.sources,
            suggestion: operation.metadata.suggestion ?? undefined,
            responseMs: performance.now() - sentAt,
          })
          error.value = null
          endQuestion()
          break
        case 'failed':
          returnQuestion(operation.error)
          break
        case 'cancelled':
          returnQuestion(null)
          break
        default:
          progress.value = operation.message
      }
    }
    stream.onerror = () => returnQuestion(CONNECTION_LOST)
  }

  /**
   * Ends a question without an answer and puts it back in the input field. The server has not kept it either.
   * An item that was selected in the meantime is replaced, because it does not belong to this question.
   */
  function returnQuestion(message: string | null): void {
    const question = messages.value.pop()
    draft.value = question?.text ?? ''
    selection.value = question?.selection ?? null
    error.value = message
    endQuestion()
  }

  /** Stops reading the stream and makes the chat ready for the next question. */
  function endQuestion(): void {
    // Without this, the browser connects again and gets 404, because the server has removed the operation.
    stream?.close()
    stream = null
    operationId = null
    currentQuestion++
    loading.value = false
    cancelling.value = false
    progress.value = null
  }

  return {
    enabled,
    messages,
    draft,
    selection,
    loading,
    cancelling,
    progress,
    error,
    openProject,
    select,
    ask,
    cancel,
    startNewChat,
  }
})

/** Returns the field of the request that holds the selected item, or nothing. */
function describeSelection(
  selected: AdvisorSelection | null
): Pick<AdvisorQuestionRequest, 'entity_name' | 'validation_message'> {
  if (!selected) return {}
  if (selected.kind === 'entity') return { entity_name: selected.entityName }

  const { severity, category, entity, field, code, message, suggestion } = selected.message
  const sent: AdvisorValidationMessage = {
    severity,
    category,
    entity,
    field,
    code,
    message: cutText(message),
    suggestion: suggestion && cutText(suggestion),
  }
  return { validation_message: sent }
}

/** Cuts a text by characters, as the backend counts them. An emoji has more than one unit in a JavaScript string. */
function cutText(text: string): string {
  return text.length > MAX_MESSAGE_LENGTH ? Array.from(text).slice(0, MAX_MESSAGE_LENGTH).join('') : text
}
