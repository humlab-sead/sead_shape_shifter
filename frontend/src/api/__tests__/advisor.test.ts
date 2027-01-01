import { beforeEach, describe, expect, it, vi } from 'vitest'

const clientMocks = vi.hoisted(() => ({
  apiRequest: vi.fn(),
  apiClient: { defaults: { baseURL: 'http://backend/api/v1' } },
}))

vi.mock('../client', () => clientMocks)

import { advisorApi } from '../advisor'

describe('advisorApi', () => {
  beforeEach(() => {
    clientMocks.apiRequest.mockReset()
  })

  it('fetches whether the Advisor is enabled', async () => {
    clientMocks.apiRequest.mockResolvedValue({ enabled: true })

    await expect(advisorApi.getStatus('arbodat')).resolves.toEqual({ enabled: true })
    expect(clientMocks.apiRequest).toHaveBeenCalledWith({ method: 'GET', url: '/projects/arbodat/advisor' })
  })

  it('sends a question with its conversation', async () => {
    const started = { operation_id: 'op-1', conversation_id: 'conv-1' }
    clientMocks.apiRequest.mockResolvedValue(started)
    const request = { question: 'Why does sample fail?', conversation_id: 'conv-1' }

    await expect(advisorApi.ask('arbodat', request)).resolves.toEqual(started)
    expect(clientMocks.apiRequest).toHaveBeenCalledWith({
      method: 'POST',
      url: '/projects/arbodat/advisor/questions',
      data: request,
    })
  })

  it('cancels with the route that needs only read access', async () => {
    await advisorApi.cancel('op-1')

    expect(clientMocks.apiRequest).toHaveBeenCalledWith({ method: 'POST', url: '/advisor/questions/op-1/cancel' })
  })

  it('returns the full address of the progress stream', () => {
    expect(advisorApi.streamUrl('op-1')).toBe('http://backend/api/v1/operations/op-1/stream')
  })
})
