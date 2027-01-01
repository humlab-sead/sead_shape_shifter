import { describe, expect, it, vi } from 'vitest'
import { flushPromises, shallowMount } from '@vue/test-utils'

import QueryEditor from '../QueryEditor.vue'

const mocks = vi.hoisted(() => ({
  executeQuery: vi.fn(async () => ({ rows: [], columns: [], row_count: 0, execution_time_ms: 1, is_truncated: false })),
  validateQuery: vi.fn(async () => ({ is_valid: true, errors: [], warnings: [] })),
}))

vi.mock('@/api/query', () => ({ queryApi: mocks, default: mocks }))
vi.mock('@/stores/data-source', () => ({
  useDataSourceStore: () => ({ dataSources: [{ name: 'sead' }], fetchDataSources: vi.fn() }),
}))

describe('QueryEditor', () => {
  it('asks for as many rows as the Query Tester promises', async () => {
    const wrapper = shallowMount(QueryEditor, {
      props: { initialQuery: 'select 1', initialDataSource: 'sead' },
      global: { stubs: { VueMonacoEditor: true } },
    })

    await (wrapper.vm as any).executeQuery()
    await flushPromises()

    expect(mocks.executeQuery).toHaveBeenCalledWith('sead', { query: 'select 1', limit: 10000, timeout: 30 })
  })
})
