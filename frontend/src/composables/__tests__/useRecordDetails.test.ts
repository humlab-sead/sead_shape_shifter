import { beforeEach, describe, expect, it, vi } from 'vitest'
import { effectScope, nextTick, ref } from 'vue'
import { flushPromises } from '@vue/test-utils'
import type { ReconciliationRecordDetails } from '@/types/reconciliation'
import { useRecordDetails } from '../useRecordDetails'

const mocks = vi.hoisted(() => ({ loadRecordDetails: vi.fn() }))

vi.mock('@/stores/reconciliation', () => ({ useReconciliationStore: () => mocks }))

function details(targetId: number): ReconciliationRecordDetails {
  return { target_id: targetId, type: 'site', name: `Site ${targetId}`, description: null, fields: {} }
}

function deferred() {
  let resolve!: (value: ReconciliationRecordDetails) => void
  const promise = new Promise<ReconciliationRecordDetails>((done) => (resolve = done))
  return { promise, resolve }
}

function setup(targetId: number | null = null, active = false) {
  const target = ref(targetId)
  const open = ref(active)
  const entity = ref('site')
  const result = effectScope().run(() =>
    useRecordDetails({
      scope: () => ['p', entity.value, 'site_name'],
      targetId: () => target.value,
      active: () => open.value,
    })
  )!
  return { target, open, entity, ...result }
}

describe('useRecordDetails', () => {
  beforeEach(() => {
    mocks.loadRecordDetails.mockReset()
    mocks.loadRecordDetails.mockImplementation((...args: unknown[]) => Promise.resolve(details(args[3] as number)))
  })

  it('requests a record only while active with a target ID', async () => {
    const { target, open, record, state } = setup(101, false)
    await flushPromises()
    open.value = true
    target.value = null
    await flushPromises()

    expect(mocks.loadRecordDetails).not.toHaveBeenCalled()
    expect(state.value).toBe('idle')

    target.value = 101
    await flushPromises()

    expect(mocks.loadRecordDetails).toHaveBeenCalledExactlyOnceWith('p', 'site', 'site_name', 101)
    expect(state.value).toBe('ready')
    expect(record.value?.name).toBe('Site 101')
  })

  it('does not request a record again', async () => {
    const { target, open, record } = setup(101, true)
    await flushPromises()
    target.value = 102
    await flushPromises()
    target.value = 101
    await flushPromises()
    open.value = false
    await nextTick()
    open.value = true
    await flushPromises()

    expect(mocks.loadRecordDetails).toHaveBeenCalledTimes(2)
    expect(record.value?.target_id).toBe(101)
  })

  it('does not show a late response under another record', async () => {
    const first = deferred()
    const second = deferred()
    mocks.loadRecordDetails.mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise)
    const { target, record, state } = setup(101, true)
    target.value = 102
    await nextTick()

    first.resolve(details(101))
    await flushPromises()

    expect(record.value).toBeNull()
    expect(state.value).toBe('loading')

    second.resolve(details(102))
    await flushPromises()

    expect(record.value?.target_id).toBe(102)
    expect(state.value).toBe('ready')
  })

  it('waits for a request that is already on its way', async () => {
    const first = deferred()
    mocks.loadRecordDetails.mockReturnValueOnce(first.promise)
    const { target, record } = setup(101, true)
    target.value = 102
    await flushPromises()
    target.value = 101
    await nextTick()
    first.resolve(details(101))
    await flushPromises()

    expect(mocks.loadRecordDetails).toHaveBeenCalledTimes(2)
    expect(record.value?.target_id).toBe(101)
  })

  it('reports a failure and requests the record again on return', async () => {
    mocks.loadRecordDetails.mockRejectedValueOnce({ response: { data: { detail: { message: 'No record values.' } } } })
    const { target, record, state, error } = setup(101, true)
    await flushPromises()

    expect(state.value).toBe('error')
    expect(error.value).toBe('No record values.')
    expect(record.value).toBeNull()

    target.value = 102
    await flushPromises()
    expect(error.value).toBe('')
    target.value = 101
    await flushPromises()

    expect(mocks.loadRecordDetails).toHaveBeenCalledTimes(3)
    expect(state.value).toBe('ready')
  })

  it('keeps the records of different specifications apart', async () => {
    const { entity, record } = setup(101, true)
    await flushPromises()
    entity.value = 'location'
    await flushPromises()

    expect(mocks.loadRecordDetails).toHaveBeenLastCalledWith('p', 'location', 'site_name', 101)
    expect(record.value?.target_id).toBe(101)
  })
})
