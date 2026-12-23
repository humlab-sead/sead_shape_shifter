import { mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import YamlEditor from '../YamlEditor.vue'

const mocks = vi.hoisted(() => {
  const model = {}
  const monaco = {}

  return {
    editor: { getModel: () => model },
    model,
    monaco,
    registerProjectCompletions: vi.fn(),
    setupYamlIntelligence: vi.fn(),
  }
})

vi.mock('@guolao/vue-monaco-editor', async () => {
  const { defineComponent, h, onMounted } = await import('vue')

  return {
    VueMonacoEditor: defineComponent({
      emits: ['mount'],
      setup(_props, { emit }) {
        onMounted(() => emit('mount', mocks.editor, mocks.monaco))
        return () => h('div')
      },
    }),
  }
})

vi.mock('@/composables/useMonacoYamlIntelligence', () => ({
  setupYamlIntelligence: mocks.setupYamlIntelligence,
}))

vi.mock('@/utils/projectYamlCompletions', () => ({
  registerProjectCompletions: mocks.registerProjectCompletions,
}))

describe('YamlEditor completion provider lifecycle', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('registers against the editor model and disposes the provider on unmount', () => {
    const disposable = { dispose: vi.fn() }
    mocks.registerProjectCompletions.mockReturnValue(disposable)

    const wrapper = mount(YamlEditor, {
      props: { modelValue: 'entities: {}' },
      global: { stubs: { 'v-alert': true } },
    })

    expect(mocks.registerProjectCompletions).toHaveBeenCalledWith(mocks.monaco, mocks.model, undefined)

    wrapper.unmount()

    expect(disposable.dispose).toHaveBeenCalledOnce()
  })
})
