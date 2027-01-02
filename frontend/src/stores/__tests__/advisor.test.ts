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
import type { ValidationError } from '@/types'

const SOURCE = { kind: 'entity', label: 'Read `sample`' }
const ENTITY = { kind: 'entity', entityName: 'sample' } as const
const WARNING: ValidationError = {
  severity: 'warning',
  category: 'data',
  entity: 'sample',
  branch_name: 'dendro',
  field: 'site_id',
  code: 'FK_DATA_INTEGRITY',
  message: "2 foreign key value(s) not found in 'site'",
  suggestion: 'Compare the key columns',
  priority: 'high',
  auto_fixable: false,
  metadata: { orphan_values: 'Umeå' },
}
const MESSAGE = { kind: 'message', message: WARNING } as const
const MESSAGE_QUESTION = 'What does this message mean, and how can I fix it?'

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
    it.each([null, { entity_name: 'sample', base_etag: 'etag-1' }])(
      'keeps a suggested change with its answer: %o',
      async (sent) => {
        const store = await askQuestion('Add a key to sample.')

        FakeEventSource.latest.send({
          status: 'completed',
          message: 'Answer ready',
          metadata: { answer: 'An answer.', sources: [], suggestion: sent },
        })

        expect(store.messages.map((message) => message.suggestion)).toEqual([undefined, sent ?? undefined])
      }
    )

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

  describe('selection', () => {
    async function openStore() {
      const store = useAdvisorStore()
      await store.openProject('arbodat')
      return store
    }

    it('sends the selected entity with one question only', async () => {
      const store = await openStore()
      store.select(ENTITY)
      expect(store.draft).toBe('')

      await askQuestion('What is it for?')

      expect(apiMocks.ask).toHaveBeenCalledWith('arbodat', {
        question: 'What is it for?',
        conversation_id: null,
        entity_name: 'sample',
      })
      expect(store.selection).toBeNull()
      expect(store.messages[0]?.selection).toEqual(ENTITY)

      FakeEventSource.latest.send({ status: 'completed', message: '', metadata: { answer: 'Samples.', sources: [] } })
      await askQuestion('And site?')

      expect(Object.keys(apiMocks.ask.mock.lastCall?.[1])).toEqual(['question', 'conversation_id'])
    })

    it('sends a selected message with a ready question and without its metadata', async () => {
      const store = await openStore()

      store.select(MESSAGE)
      expect(store.draft).toBe(MESSAGE_QUESTION)
      await store.ask()

      expect(apiMocks.ask.mock.lastCall?.[1]).toStrictEqual({
        question: MESSAGE_QUESTION,
        conversation_id: null,
        validation_message: {
          severity: 'warning',
          category: 'data',
          entity: 'sample',
          field: 'site_id',
          code: 'FK_DATA_INTEGRITY',
          message: "2 foreign key value(s) not found in 'site'",
          suggestion: 'Compare the key columns',
        },
      })
    })

    it('cuts long texts of a message at the length that the backend accepts', async () => {
      const store = await openStore()

      // An emoji is two units in a JavaScript string, but one character for the backend.
      store.select({
        kind: 'message',
        message: { severity: 'error', message: '🌲'.repeat(4001), suggestion: 'x'.repeat(4001) },
      })
      await store.ask()

      const sent = apiMocks.ask.mock.lastCall?.[1].validation_message
      expect(sent.message).toBe('🌲'.repeat(4000))
      expect(sent.suggestion).toBe('x'.repeat(4000))
    })

    it('keeps the text that the user has typed', async () => {
      const store = await openStore()
      store.draft = 'Is this real?'

      store.select(MESSAGE)
      store.select(null)

      expect(store.draft).toBe('Is this real?')
      expect(store.selection).toBeNull()
    })

    it.each([
      ['it is removed', null],
      ['an entity is selected instead', ENTITY],
    ])('takes the ready question away with the message when %s', async (_name, next) => {
      const store = await openStore()
      store.select(MESSAGE)

      store.select(next)

      expect(store.draft).toBe('')
      expect(store.selection).toEqual(next)
    })

    it.each([
      ['a failure', () => FakeEventSource.latest.send({ status: 'failed', message: '', error: 'Too slow.' })],
      ['a lost connection', () => FakeEventSource.latest.onerror?.()],
      ['Cancel', () => FakeEventSource.latest.send({ status: 'cancelled', message: '' })],
    ])('comes back with its question after %s, and replaces a newer selection', async (_name, end) => {
      const store = await openStore()
      store.select(MESSAGE)
      await askQuestion('Is this real?')
      store.select(ENTITY)

      end()

      expect(store.draft).toBe('Is this real?')
      expect(store.selection).toEqual(MESSAGE)

      await store.ask()
      expect(apiMocks.ask.mock.lastCall?.[1].validation_message.code).toBe('FK_DATA_INTEGRITY')
    })

    it('does not add a newer selection to a question that comes back without one', async () => {
      const store = await askQuestion()
      store.select(ENTITY)

      FakeEventSource.latest.send({ status: 'failed', message: '', error: 'Too slow.' })

      expect(store.draft).toBe('Why does sample fail?')
      expect(store.selection).toBeNull()
    })

    it('comes back when the question is cancelled before the server has confirmed it', async () => {
      apiMocks.ask.mockReturnValueOnce(new Promise(() => undefined))
      const store = await openStore()
      store.select(ENTITY)
      store.draft = 'What is it for?'
      void store.ask()

      await store.cancel()

      expect(store.selection).toEqual(ENTITY)
    })

    it('is kept for a new chat, and cleared when another project is opened', async () => {
      const store = await openStore()
      store.select(MESSAGE)

      store.startNewChat()
      await store.openProject('arbodat')
      expect(store.selection).toEqual(MESSAGE)

      await store.openProject('dendro')
      expect(store.selection).toBeNull()
      expect(store.draft).toBe('')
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
