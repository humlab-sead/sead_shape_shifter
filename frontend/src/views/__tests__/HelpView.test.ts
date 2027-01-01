import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { reactive } from 'vue'
import { createVuetify } from 'vuetify'
import * as components from 'vuetify/components'
import * as directives from 'vuetify/directives'

import HelpView from '../HelpView.vue'

const USER_GUIDE = readFileSync(resolve(__dirname, '../../../../docs/USER_GUIDE.md'), 'utf-8')

const mockRoute = reactive({ query: {} as Record<string, string>, hash: '' })
const mockRouter = { push: vi.fn(), replace: vi.fn() }

vi.mock('vue-router', () => ({
  useRoute: () => mockRoute,
  useRouter: () => mockRouter,
}))

async function mountHelpView(markdown: string) {
  // jsdom has no ResizeObserver, which the chip group uses.
  vi.stubGlobal(
    'ResizeObserver',
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    }
  )
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => ({ ok: true, text: async () => markdown }))
  )
  const wrapper = mount(HelpView, {
    attachTo: document.body,
    global: { plugins: [createVuetify({ components, directives })] },
  })
  await flushPromises()
  return wrapper
}

describe('HelpView chapter shortcuts', () => {
  const scrolledTo: string[] = []

  beforeEach(() => {
    scrolledTo.length = 0
    mockRoute.query = {}
    mockRoute.hash = ''
    vi.clearAllMocks()
    Element.prototype.scrollIntoView = function () {
      scrolledTo.push(this.textContent ?? '')
    }
  })

  afterEach(() => {
    document.body.innerHTML = ''
    vi.unstubAllGlobals()
  })

  it('scrolls to the matching chapter of the User Guide for every shortcut', async () => {
    const chapters = [...USER_GUIDE.matchAll(/^# (\d+\. .+)$/gm)].map((match) => match[1])
    expect(chapters.length).toBeGreaterThan(5)

    const wrapper = await mountHelpView(USER_GUIDE)
    const shortcuts = wrapper.findAll('[data-testid="chapter-shortcut"]')
    for (const shortcut of shortcuts) {
      await shortcut.trigger('click')
    }

    expect(scrolledTo).toEqual(chapters)
    expect(shortcuts.map((shortcut) => shortcut.text())).toEqual(
      chapters.map((chapter) => chapter?.replace(/^\d+\. /, ''))
    )
  })

  it('follows the guide when its chapters are renumbered or renamed', async () => {
    const wrapper = await mountHelpView('# Guide\n\n# Table of Contents\n\n# 1. First\n\n## Detail\n\n# 2. Brand New\n')

    const shortcuts = wrapper.findAll('[data-testid="chapter-shortcut"]')

    expect(shortcuts.map((shortcut) => shortcut.text())).toEqual(['First', 'Brand New'])
  })

  it('shows no chapter shortcuts for other documents', async () => {
    mockRoute.query = { doc: 'CONFIGURATION_GUIDE' }

    const wrapper = await mountHelpView('# 1. First\n')

    expect(wrapper.find('[data-testid="chapter-shortcut"]').exists()).toBe(false)
  })
})
