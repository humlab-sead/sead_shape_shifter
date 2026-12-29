import { describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createVuetify } from 'vuetify'
import * as components from 'vuetify/components'
import * as directives from 'vuetify/directives'

import ProjectDataSources from '../ProjectDataSources.vue'

vi.mock('@/stores/project', () => ({
  useProjectStore: () => ({ getProjectDataSources: vi.fn(async () => ({})) }),
}))

vi.mock('@/stores/data-source', () => ({
  useDataSourceStore: () => ({
    dataSources: [],
    sortedDataSources: [],
    dataSourceCount: 1,
    fetchDataSources: vi.fn(),
  }),
}))

class ResizeObserverMock {
  observe() {}
  unobserve() {}
  disconnect() {}
}

vi.stubGlobal('ResizeObserver', ResizeObserverMock)

async function openConnectDialog() {
  const wrapper = mount(ProjectDataSources, {
    props: { projectName: 'test_project' },
    global: {
      plugins: [createVuetify({ components, directives })],
      stubs: {
        CreateEntityFromTableDialog: true,
        VDialog: { props: ['modelValue'], template: '<div v-if="modelValue" data-testid="dialog"><slot /></div>' },
      },
    },
  })
  await flushPromises()
  await wrapper
    .findAll('button')
    .find((button) => button.text() === 'Connect Data Source')!
    .trigger('click')
  return wrapper
}

describe('ProjectDataSources', () => {
  it.each([
    'Select a global data source file to connect to this project',
    "Name to use in this project (e.g., 'sead', 'arbodat_data')",
    'Select from available global data source files',
  ])('shows this help in the connect dialog only in a tooltip: %s', async (help) => {
    const wrapper = await openConnectDialog()
    const dialog = wrapper.get('[data-testid="dialog"]')

    expect(dialog.text()).not.toContain(help)
    expect(wrapper.findAllComponents(components.VTooltip).map((tooltip) => tooltip.props('text'))).toContain(help)
  })
})
