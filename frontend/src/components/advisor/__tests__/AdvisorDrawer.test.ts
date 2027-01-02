import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { h } from 'vue'
import { createVuetify } from 'vuetify'
import * as components from 'vuetify/components'
import * as directives from 'vuetify/directives'

const apiMocks = vi.hoisted(() => ({
  getStatus: vi.fn(),
  ask: vi.fn(),
  cancel: vi.fn(),
  streamUrl: vi.fn((operationId: string) => `/stream/${operationId}`),
}))

vi.mock('@/api/advisor', () => ({ advisorApi: apiMocks }))

import AdvisorDrawer from '../AdvisorDrawer.vue'
import type { AdvisorSuggestion } from '@/api/advisor'
import { useAdvisorStore } from '@/stores/advisor'
import { FakeEventSource } from '@/stores/__tests__/fakeEventSource'

class ResizeObserverMock {
  observe() {}
  unobserve() {}
  disconnect() {}
}

const UNSAVED_NOTICE = 'The Advisor sees only the saved version of this project.'

describe('AdvisorDrawer', () => {
  let wrapper: VueWrapper

  beforeEach(async () => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
    vi.stubGlobal('EventSource', FakeEventSource)
    FakeEventSource.all = []
    // jsdom has no layout, so it lacks what Vuetify and the drawer use to measure and scroll.
    vi.stubGlobal('ResizeObserver', ResizeObserverMock)
    Element.prototype.scrollIntoView = vi.fn()
    apiMocks.getStatus.mockResolvedValue({ enabled: true })
    apiMocks.ask.mockResolvedValue({ operation_id: 'op-1', conversation_id: 'conv-1' })
    apiMocks.cancel.mockResolvedValue(undefined)
    await useAdvisorStore().openProject('arbodat')
  })

  afterEach(() => {
    wrapper.unmount()
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  /** Mounts the open drawer inside the application layout that it needs. */
  function mountDrawer(props: { hasUnsavedChanges?: boolean } = {}) {
    wrapper = mount(
      { render: () => h(components.VApp, () => h(AdvisorDrawer, { modelValue: true, ...props })) },
      { global: { plugins: [createVuetify({ components, directives })] }, attachTo: document.body }
    )
    return wrapper.getComponent(AdvisorDrawer)
  }

  const question = () => wrapper.get('[data-testid="advisor-question"] textarea')
  const button = (name: string) => wrapper.find(`[data-testid="advisor-${name}"]`)

  async function ask(text = 'Why does sample fail?') {
    await question().setValue(text)
    await button('send').trigger('click')
    await flushPromises()
  }

  async function answer(
    text: string,
    sources: { kind: string; label: string }[] = [],
    suggestion: AdvisorSuggestion | null = null
  ) {
    const metadata = { answer: text, sources, suggestion }
    FakeEventSource.latest.send({ status: 'completed', message: 'Answer ready', metadata })
    await flushPromises()
  }

  it('says that advice can be wrong, and does not cover the page', () => {
    mountDrawer()

    expect(wrapper.text()).toContain('The Advisor gives advice and can be wrong. Check important answers.')
    expect(wrapper.find('.v-navigation-drawer__scrim').exists()).toBe(false)
  })

  it('shows a question, its progress, and the answer with its sources', async () => {
    mountDrawer()

    await ask()
    FakeEventSource.latest.send({ status: 'running', message: 'Running data checks for `sample`' })
    await flushPromises()

    expect(wrapper.text()).toContain('Why does sample fail?')
    expect(wrapper.get('[data-testid="advisor-progress"]').text()).toContain('Running data checks for sample')

    await answer('A column is **missing**.', [{ kind: 'check', label: 'Checked `sample`: data checks, sample mode' }])

    expect(wrapper.get('[data-testid="advisor-answer"] strong').text()).toBe('missing')
    const sources = wrapper.get('[data-testid="advisor-sources"]')
    expect(sources.text()).toContain('Checked sample: data checks, sample mode')
    expect(sources.get('code').text()).toBe('sample')
    expect(wrapper.find('[data-testid="advisor-progress"]').exists()).toBe(false)
  })

  it('shows below each answer how long it took', async () => {
    mountDrawer()
    const clock = vi.spyOn(performance, 'now').mockReturnValue(10_000)

    await ask()
    expect(wrapper.find('[data-testid="advisor-response-time"]').exists()).toBe(false)

    clock.mockReturnValue(11_350)
    await answer('A column is missing.')
    await ask('And site?')
    clock.mockReturnValue(85_350)
    await answer('Nothing is missing.')

    const times = wrapper.findAll('[data-testid="advisor-response-time"]')
    expect(times.map((time) => time.text())).toEqual(['Answered in 1.4 s', 'Answered in 74.0 s'])
  })

  it('shows no sources list when the Advisor looked at nothing', async () => {
    mountDrawer()

    await ask()
    await answer('Which entity do you mean?')

    expect(wrapper.find('[data-testid="advisor-sources"]').exists()).toBe(false)
  })

  it('shows a suggested change below its answer, and asks the page to open it', async () => {
    const drawer = mountDrawer()
    const suggestion: AdvisorSuggestion = {
      entity_name: 'sample',
      base_etag: 'etag-1',
      configuration: { type: 'sql' },
      changed_settings: ['keys'],
      removed_settings: [],
      difference: '--- saved\n+++ suggested\n@@ -1 +1,2 @@\n keys:\n+- site_name',
      rows_before: 3,
      rows_after: 3,
      messages: [],
      not_checked: [],
    }

    await ask('Which keys does sample have?')
    await answer('None.')
    expect(wrapper.find('[data-testid="advisor-suggestion"]').exists()).toBe(false)

    await ask('Add the key site_name.')
    await answer('I suggest a new key.', [], suggestion)
    expect(wrapper.findAll('[data-testid="advisor-suggestion"]')).toHaveLength(1)
    expect(wrapper.text()).toContain('+- site_name')
    expect(drawer.emitted('open-suggestion')).toBeUndefined()

    await wrapper.get('[data-testid="suggestion-open"]').trigger('click')
    expect(drawer.emitted('open-suggestion')).toEqual([[suggestion]])
  })

  it('shows HTML in an answer, a source, or a question as text', async () => {
    mountDrawer()
    const image = '<img src="https://evil.example">'

    await ask(image)
    await answer(`${image} ![x](https://evil.example)`, [{ kind: 'entity', label: `Read ${image}` }])

    expect(wrapper.find('img').exists()).toBe(false)
  })

  it('sends with Enter, but not with Shift+Enter or while composing a character', async () => {
    mountDrawer()
    await question().setValue('Why?')

    await question().trigger('keydown', { key: 'Enter', shiftKey: true })
    await question().trigger('keydown', { key: 'Enter', isComposing: true })
    expect(apiMocks.ask).not.toHaveBeenCalled()

    await question().trigger('keydown', { key: 'Enter' })
    expect(apiMocks.ask).toHaveBeenCalledOnce()
  })

  it('cannot send an empty question', async () => {
    mountDrawer()
    expect(button('send').attributes('disabled')).toBeDefined()

    await question().setValue('   ')
    expect(button('send').attributes('disabled')).toBeDefined()
  })

  it('cancels a question and is ready for another one', async () => {
    mountDrawer()
    await ask()
    expect(button('send').exists()).toBe(false)

    await button('cancel').trigger('click')
    expect(apiMocks.cancel).toHaveBeenCalledWith('op-1')
    FakeEventSource.latest.send({ status: 'cancelled', message: '' })
    await flushPromises()

    expect(button('cancel').exists()).toBe(false)
    expect(button('send').attributes('disabled')).toBeUndefined()
    expect((question().element as HTMLTextAreaElement).value).toBe('Why does sample fail?')
  })

  it('keeps the focus in the question field when a button disappears', async () => {
    mountDrawer()

    await ask()
    expect(document.activeElement).toBe(question().element)
    ;(document.activeElement as HTMLElement).blur()
    await button('cancel').trigger('click')
    expect(document.activeElement).toBe(question().element)
  })

  it('shows an error and keeps the question', async () => {
    mountDrawer()
    await ask()

    FakeEventSource.latest.send({
      status: 'failed',
      message: '',
      error: 'The model service is not available. Try again later.',
    })
    await flushPromises()

    expect(wrapper.get('[role="alert"]').text()).toContain('The model service is not available. Try again later.')
    expect((question().element as HTMLTextAreaElement).value).toBe('Why does sample fail?')
  })

  it('shows the selected message above the field, and above the question after sending', async () => {
    mountDrawer()
    const image = '<img src="https://evil.example">'
    expect(wrapper.find('[data-testid="advisor-selection"]').exists()).toBe(false)

    useAdvisorStore().select({
      kind: 'message',
      message: { severity: 'warning', entity: 'sample', message: `No rows ${image}` },
    })
    await flushPromises()

    const selection = wrapper.get('[data-testid="advisor-selection"]')
    expect(selection.text()).toContain('Warning in sample')
    expect(selection.text()).toContain(`No rows ${image}`)

    await question().trigger('keydown', { key: 'Enter' })
    await flushPromises()

    expect(wrapper.find('[data-testid="advisor-selection"]').exists()).toBe(false)
    expect(wrapper.get('[data-testid="advisor-sent-selection"]').text()).toContain(`No rows ${image}`)
    expect(wrapper.find('img').exists()).toBe(false)
    expect(apiMocks.ask.mock.lastCall?.[1].validation_message.entity).toBe('sample')
  })

  it('shows a message that is not about one entity', async () => {
    mountDrawer()

    useAdvisorStore().select({ kind: 'message', message: { severity: 'error', message: 'No entities' } })
    await flushPromises()

    expect(wrapper.get('[data-testid="advisor-selection"]').text()).toMatch(/^Error\s*No entities$/)
  })

  it('removes the selected entity', async () => {
    mountDrawer()
    useAdvisorStore().select({ kind: 'entity', entityName: 'sample' })
    await flushPromises()
    expect(wrapper.get('[data-testid="advisor-selection"]').text()).toContain('Entity sample')
    expect(button('remove-selection').attributes('aria-label')).toBe('Remove the selected item')

    await button('remove-selection').trigger('click')
    await ask()

    expect(wrapper.find('[data-testid="advisor-selection"]').exists()).toBe(false)
    expect(wrapper.find('[data-testid="advisor-sent-selection"]').exists()).toBe(false)
    expect(apiMocks.ask.mock.lastCall?.[1]).not.toHaveProperty('entity_name')
  })

  it('moves the focus to the question field when an item is selected, but not when one comes back', async () => {
    mountDrawer()
    useAdvisorStore().select({ kind: 'entity', entityName: 'sample' })
    await flushPromises()
    expect(document.activeElement).toBe(question().element)

    await ask()
    ;(document.activeElement as HTMLElement).blur()
    FakeEventSource.latest.send({ status: 'failed', message: '', error: 'Too slow.' })
    await flushPromises()

    expect(wrapper.find('[data-testid="advisor-selection"]').exists()).toBe(true)
    expect(document.activeElement).toBe(document.body)
  })

  it('starts a new chat', async () => {
    mountDrawer()
    await ask()
    await answer('Because.')

    await button('new-chat').trigger('click')

    expect(wrapper.text()).not.toContain('Because.')
  })

  it.each([
    [true, true],
    [false, false],
  ])('with unsaved changes %s, shows the notice: %s', (hasUnsavedChanges, isShown) => {
    mountDrawer({ hasUnsavedChanges })

    expect(wrapper.text().includes(UNSAVED_NOTICE)).toBe(isShown)
  })

  it('closes', async () => {
    const drawer = mountDrawer()

    await button('close').trigger('click')

    expect(drawer.emitted('update:modelValue')).toEqual([[false]])
  })
})
