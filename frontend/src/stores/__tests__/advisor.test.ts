import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { flushPromises } from '@vue/test-utils'

const apiMocks = vi.hoisted(() => ({
  getStatus: vi.fn(),
  ask: vi.fn(),
  cancel: vi.fn(),
  streamUrl: vi.fn((operationId: string) => `/stream/${operationId}`),
}))

vi.mock('@/api/advisor', () => ({ advisorApi: apiMocks }))

import { useAdvisorStore } from '../advisor'
import { FakeEventSource } from './fakeEventSource'

const SOURCE = { kind: 'entity', label: 'Read `sample`' }

function httpError(status: number, detail: unknown) {
  return Object.assign(new Error(`Request failed with status code ${status}`), {
    isAxiosError: true,
    response: { status, data: { detail } },
  })
}

describe('advisor store', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
    vi.stubGlobal('EventSource', FakeEventSource)
    FakeEventSource.all = []
    apiMocks.getStatus.mockResolvedValue({ enabled: true })
    apiMocks.ask.mockResolvedValue({ operation_id: 'op-1', conversation_id: 'conv-1' })
    apiMocks.cancel.mockResolvedValue(undefined)
  })

  afterEach(() => {
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  /** Opens a project and sends a question, up to the point where the browser follows its progress. */
  async function askQuestion(question = 'Why does sample fail?') {
    const store = useAdvisorStore()
    if (!store.enabled) await store.openProject('arbodat')
    store.draft = question
    await store.ask()
    return store
  }

  describe('status', () => {
    it('is disabled until the backend says otherwise', async () => {
      const store = useAdvisorStore()
      expect(store.enabled).toBe(false)

      await store.openProject('arbodat')

      expect(store.enabled).toBe(true)
      expect(apiMocks.getStatus).toHaveBeenCalledWith('arbodat')
    })

    it('is disabled when the status cannot be read', async () => {
      apiMocks.getStatus.mockRejectedValue(new Error('offline'))
      const store = useAdvisorStore()

      await store.openProject('arbodat')

      expect(store.enabled).toBe(false)
    })

    it('ignores a late answer about the previous project', async () => {
      let answerFirst: (status: { enabled: boolean }) => void = () => undefined
      apiMocks.getStatus
        .mockReturnValueOnce(new Promise((resolve) => (answerFirst = resolve)))
        .mockResolvedValueOnce({ enabled: false })
      const store = useAdvisorStore()

      const first = store.openProject('arbodat')
      await store.openProject('dendro')
      answerFirst({ enabled: true })
      await first

      expect(store.enabled).toBe(false)
    })
  })

  describe('success', () => {
    it('shows the question and the progress, and then the answer with its sources', async () => {
      const store = await askQuestion('  Why does sample fail?  ')

      expect(apiMocks.ask).toHaveBeenCalledWith('arbodat', {
        question: 'Why does sample fail?',
        conversation_id: null,
      })
      expect(FakeEventSource.latest.url).toBe('/stream/op-1')
      expect(store.loading).toBe(true)
      expect(store.draft).toBe('')
      expect(store.messages).toEqual([{ role: 'user', text: 'Why does sample fail?', sources: [] }])

      FakeEventSource.latest.send({ status: 'running', message: 'Reading `sample`' })
      expect(store.progress).toBe('Reading `sample`')

      FakeEventSource.latest.send({
        status: 'completed',
        message: 'Answer ready',
        metadata: { answer: 'A column is missing.', sources: [SOURCE] },
      })

      expect(store.messages[1]).toMatchObject({ role: 'advisor', text: 'A column is missing.', sources: [SOURCE] })
      expect(store.loading).toBe(false)
      expect(store.progress).toBeNull()
      expect(store.error).toBeNull()
      expect(FakeEventSource.latest.closed).toBe(true)
    })

    it('measures each answer from sending its question until the answer arrives', async () => {
      const clock = vi.spyOn(performance, 'now').mockReturnValue(10_000)
      const store = await askQuestion()
      clock.mockReturnValue(11_000)
      FakeEventSource.latest.send({ status: 'running', message: 'Thinking' })
      clock.mockReturnValue(11_400)
      FakeEventSource.latest.send({ status: 'completed', message: '', metadata: { answer: 'First.', sources: [] } })

      clock.mockReturnValue(60_000)
      await askQuestion('And site?')
      clock.mockReturnValue(60_700)
      FakeEventSource.latest.send({ status: 'completed', message: '', metadata: { answer: 'Second.', sources: [] } })

      expect(store.messages.map((message) => message.responseMs)).toEqual([undefined, 1_400, undefined, 700])
    })

    it('does not count the time of a question that failed before it was sent again', async () => {
      const clock = vi.spyOn(performance, 'now').mockReturnValue(10_000)
      const store = await askQuestion()
      clock.mockReturnValue(30_000)
      FakeEventSource.latest.send({ status: 'failed', message: '', error: 'The Advisor took too long.' })

      await store.ask()
      clock.mockReturnValue(32_000)
      FakeEventSource.latest.send({ status: 'completed', message: '', metadata: { answer: 'Ready.', sources: [] } })

      expect(store.messages[1]?.responseMs).toBe(2_000)
    })

    it('continues the same conversation with a follow-up question', async () => {
      const store = await askQuestion()
      FakeEventSource.latest.send({ status: 'completed', message: '', metadata: { answer: 'First.', sources: [] } })

      await askQuestion('And site?')

      expect(apiMocks.ask).toHaveBeenLastCalledWith('arbodat', { question: 'And site?', conversation_id: 'conv-1' })
      expect(store.messages.map((message) => message.text)).toEqual(['Why does sample fail?', 'First.', 'And site?'])
    })

    it('sends nothing without a question, or while another question is running', async () => {
      const store = useAdvisorStore()
      await store.openProject('arbodat')
      store.draft = '   '
      await store.ask()
      expect(apiMocks.ask).not.toHaveBeenCalled()

      await askQuestion('First')
      await askQuestion('Second')
      expect(apiMocks.ask).toHaveBeenCalledTimes(1)
    })
  })

  describe('failure', () => {
    it('shows the message and gives the question back', async () => {
      const store = await askQuestion()

      FakeEventSource.latest.send({
        status: 'failed',
        message: '',
        error: 'The Advisor took too long. Ask a narrower question.',
      })

      expect(store.error).toBe('The Advisor took too long. Ask a narrower question.')
      expect(store.draft).toBe('Why does sample fail?')
      expect(store.messages).toEqual([])
      expect(store.loading).toBe(false)
      expect(FakeEventSource.latest.closed).toBe(true)
    })

    it.each([
      [
        'a conflict',
        httpError(409, {
          error_type: 'ResourceConflictError',
          message: 'This conversation has reached its limit of 20 questions. Start a new chat.',
          tips: ['Start a new chat to ask more questions.'],
          recoverable: true,
        }),
        'This conversation has reached its limit of 20 questions. Start a new chat.',
      ],
      ['a missing configuration', httpError(503, 'The Advisor is not configured'), 'The Advisor is not configured'],
    ])('shows the message of %s when the question is refused', async (_name, error, message) => {
      apiMocks.ask.mockRejectedValue(error)

      const store = await askQuestion()

      expect(store.error).toBe(message)
      expect(store.draft).toBe('Why does sample fail?')
      expect(store.messages).toEqual([])
      expect(store.loading).toBe(false)
      expect(FakeEventSource.all).toHaveLength(0)
    })

    it('says that the connection was lost, and can send the question again', async () => {
      const store = await askQuestion()

      FakeEventSource.latest.onerror?.()

      expect(store.error).toContain('The connection was lost')
      expect(store.draft).toBe('Why does sample fail?')
      expect(store.loading).toBe(false)
      // The browser would connect again on its own, but the backend has already stopped the question.
      expect(FakeEventSource.latest.closed).toBe(true)

      await store.ask()

      expect(store.error).toBeNull()
      expect(FakeEventSource.all).toHaveLength(2)
      expect(store.messages).toHaveLength(1)
    })
  })

  describe('cancel', () => {
    it('waits for the backend, and then gives the question back without an error', async () => {
      const store = await askQuestion()

      await store.cancel()

      expect(apiMocks.cancel).toHaveBeenCalledWith('op-1')
      expect(store.cancelling).toBe(true)
      expect(store.loading).toBe(true)

      FakeEventSource.latest.send({ status: 'cancelled', message: '' })

      expect(store.cancelling).toBe(false)
      expect(store.loading).toBe(false)
      expect(store.error).toBeNull()
      expect(store.draft).toBe('Why does sample fail?')
      expect(store.messages).toEqual([])
    })

    it('shows an answer that was ready before the question could be cancelled', async () => {
      const store = await askQuestion()

      await store.cancel()
      FakeEventSource.latest.send({ status: 'completed', message: '', metadata: { answer: 'Ready.', sources: [] } })

      expect(store.messages[1]?.text).toBe('Ready.')
      expect(store.cancelling).toBe(false)
    })

    it('can be tried again when the request fails', async () => {
      apiMocks.cancel.mockRejectedValueOnce(new Error('offline'))
      const store = await askQuestion()

      await store.cancel()

      expect(store.error).toBe('The question could not be cancelled. Try again.')
      expect(store.cancelling).toBe(false)
      expect(store.loading).toBe(true)
    })

    it('works before the server has confirmed the question', async () => {
      let start: (started: { operation_id: string; conversation_id: string }) => void = () => undefined
      apiMocks.ask.mockReturnValueOnce(new Promise((resolve) => (start = resolve)))
      const store = useAdvisorStore()
      await store.openProject('arbodat')
      store.draft = 'Why does sample fail?'
      const asking = store.ask()

      await store.cancel()

      expect(store.loading).toBe(false)
      expect(store.draft).toBe('Why does sample fail?')
      expect(apiMocks.cancel).not.toHaveBeenCalled()

      start({ operation_id: 'op-1', conversation_id: 'conv-1' })
      await asking

      expect(apiMocks.cancel).toHaveBeenCalledWith('op-1')
      expect(FakeEventSource.all).toHaveLength(0)
    })

    it('does nothing when no question is running', async () => {
      await useAdvisorStore().cancel()

      expect(apiMocks.cancel).not.toHaveBeenCalled()
    })
  })

  describe('new chat and project change', () => {
    it('starts a new conversation and stops following the running question', async () => {
      const store = await askQuestion()

      store.startNewChat()

      expect(FakeEventSource.latest.closed).toBe(true)
      expect(store.messages).toEqual([])
      expect(store.loading).toBe(false)

      await askQuestion('New')
      expect(apiMocks.ask).toHaveBeenLastCalledWith('arbodat', { question: 'New', conversation_id: null })
    })

    it('keeps the unsent question for the new chat', async () => {
      apiMocks.ask.mockRejectedValueOnce(httpError(404, 'This conversation is no longer available. Start a new chat.'))
      const store = await askQuestion()

      store.startNewChat()

      expect(store.error).toBeNull()
      expect(store.draft).toBe('Why does sample fail?')
    })

    it('clears everything when another project is opened', async () => {
      const store = await askQuestion()
      const stream = FakeEventSource.latest

      await store.openProject('dendro')

      expect(stream.closed).toBe(true)
      expect(store.messages).toEqual([])
      expect(store.draft).toBe('')
      expect(store.loading).toBe(false)

      await askQuestion('New')
      expect(apiMocks.ask).toHaveBeenLastCalledWith('dendro', { question: 'New', conversation_id: null })
    })

    it('keeps the conversation when the same project is opened again', async () => {
      const store = await askQuestion()

      await store.openProject('arbodat')

      expect(store.messages).toHaveLength(1)
      expect(FakeEventSource.latest.closed).toBe(false)
    })

    it('cancels a question that started after the chat was cleared', async () => {
      let start: (started: { operation_id: string; conversation_id: string }) => void = () => undefined
      apiMocks.ask.mockReturnValueOnce(new Promise((resolve) => (start = resolve)))
      const store = useAdvisorStore()
      await store.openProject('arbodat')
      store.draft = 'Old question'
      const asking = store.ask()

      store.startNewChat()
      start({ operation_id: 'op-old', conversation_id: 'conv-old' })
      await asking
      await flushPromises()

      expect(apiMocks.cancel).toHaveBeenCalledWith('op-old')
      expect(FakeEventSource.all).toHaveLength(0)
      expect(store.messages).toEqual([])

      await askQuestion('New')
      expect(apiMocks.ask).toHaveBeenLastCalledWith('arbodat', { question: 'New', conversation_id: null })
    })

    it('ignores the error of a question that was cleared', async () => {
      let refuse: (error: Error) => void = () => undefined
      apiMocks.ask.mockReturnValueOnce(new Promise((_resolve, reject) => (refuse = reject)))
      const store = useAdvisorStore()
      await store.openProject('arbodat')
      store.draft = 'Old question'
      const asking = store.ask()

      store.startNewChat()
      refuse(new Error('offline'))
      await asking

      expect(store.error).toBeNull()
      expect(store.draft).toBe('')
    })
  })
})
