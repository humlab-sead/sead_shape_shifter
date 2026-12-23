import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

import { ingesterApi } from '@/api/ingester'
import { useIngesterStore } from '../ingester'
import type { DryRunResponse, IngestResponse, ProjectIngesterRequest, ValidateResponse } from '@/types/ingester'

vi.mock('@/api/ingester', () => ({
  ingesterApi: {
    listIngesters: vi.fn(),
    validate: vi.fn(),
    ingest: vi.fn(),
    validateProject: vi.fn(),
    ingestProject: vi.fn(),
    dryRunProject: vi.fn(),
  },
}))

const projectRequest: ProjectIngesterRequest = {
  project_name: 'pilot_bugs',
  submission_context: {
    submission_name: 'pilot_bugs_bugs',
    timestamp: '2026-10-19T12:00',
    datatype: 'bugs',
    identifier: 'PILOT_BUGS',
  },
}

const validResult: ValidateResponse = { is_valid: true, errors: [], warnings: [], infos: [] }
const ingestedResult: IngestResponse = {
  success: true,
  records_processed: 2,
  message: 'Bundle created',
  output_expectation_results: [],
}
const dryRunResult: DryRunResponse = {
  success: true,
  message: 'Dry run completed',
  output_path: '/projects/pilot_bugs/output/dry-runs/20261220T090807Z',
  simulated_new_identities: { site: 2 },
  skipped_sead_checks: { tbl_sites: 2 },
  sims_checks_not_made: ['Whether the entity types are enabled in SIMS'],
  output_expectation_results: [],
}
let nextRunId = 0

function requestWithRunId(runId: string, request = projectRequest): ProjectIngesterRequest {
  return {
    ...request,
    submission_context: {
      ...request.submission_context,
      run_id: runId,
    },
  }
}

describe('useIngesterStore project actions', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
    nextRunId = 0
    vi.stubGlobal('crypto', { randomUUID: vi.fn(() => `attempt-${++nextRunId}`) })
  })

  it('stores project validation results and clears previous state', async () => {
    const store = useIngesterStore()
    store.ingesters = [
      { key: 'sead_change_request', name: 'SEAD Change Request', description: '', version: '', supported_formats: [] },
    ]
    store.selectIngester('sead_change_request')
    store.error = 'Old error'
    store.validationResult = { is_valid: false, errors: ['Old result'], warnings: [], infos: [] }
    vi.mocked(ingesterApi.validateProject).mockResolvedValue(validResult)

    await store.validateProject(projectRequest)

    expect(ingesterApi.validateProject).toHaveBeenCalledWith(requestWithRunId('attempt-1'))
    expect(store.validationResult).toEqual(validResult)
    expect(store.error).toBeNull()
    expect(store.loading).toBe(false)
  })

  it('stores project validation API errors and clears loading state', async () => {
    const store = useIngesterStore()
    store.ingesters = [
      { key: 'sead_change_request', name: 'SEAD Change Request', description: '', version: '', supported_formats: [] },
    ]
    store.selectIngester('sead_change_request')
    vi.mocked(ingesterApi.validateProject).mockRejectedValue({ response: { data: { detail: 'Project denied' } } })
    vi.spyOn(console, 'error').mockImplementation(() => {})

    await store.validateProject(projectRequest)

    expect(store.validationResult).toBeNull()
    expect(store.error).toBe('Project denied')
    expect(store.loading).toBe(false)
  })

  it('stores project ingestion results and clears previous state', async () => {
    const store = useIngesterStore()
    store.ingesters = [
      { key: 'sead_change_request', name: 'SEAD Change Request', description: '', version: '', supported_formats: [] },
    ]
    store.selectIngester('sead_change_request')
    store.error = 'Old error'
    store.ingestionResult = {
      success: false,
      records_processed: 0,
      message: 'Old result',
      output_expectation_results: [],
    }
    vi.mocked(ingesterApi.ingestProject).mockResolvedValue(ingestedResult)

    await store.ingestProject(projectRequest)

    expect(ingesterApi.ingestProject).toHaveBeenCalledWith(requestWithRunId('attempt-1'))
    expect(store.ingestionResult).toEqual(ingestedResult)
    expect(store.error).toBeNull()
    expect(store.loading).toBe(false)
  })

  it('keeps output expectation results on failed project ingestion', async () => {
    const store = useIngesterStore()
    store.ingesters = [
      { key: 'sead_change_request', name: 'SEAD Change Request', description: '', version: '', supported_formats: [] },
    ]
    store.selectIngester('sead_change_request')
    const failedResult: IngestResponse = {
      success: false,
      records_processed: 0,
      message: 'Output expectation checks failed; no tables were ingested.',
      error_details: 'Expected 2 rows but measured 3.',
      output_expectation_results: [
        {
          name: 'site-count',
          entity: 'site',
          metric: 'row_count',
          group_value: null,
          measured_value: 3,
          expected_limit: { equals: 2 },
          status: 'fail',
          failure_reason: 'Expected 2 rows but measured 3.',
        },
      ],
    }
    vi.mocked(ingesterApi.ingestProject).mockResolvedValue(failedResult)

    await store.ingestProject(projectRequest)

    expect(store.ingestionResult).toEqual(failedResult)
    expect(store.ingestionResult?.output_expectation_results[0]?.status).toBe('fail')
    expect(store.error).toBeNull()
    expect(store.loading).toBe(false)
  })

  it('stores project ingestion API errors and clears loading state', async () => {
    const store = useIngesterStore()
    store.ingesters = [
      { key: 'sead_change_request', name: 'SEAD Change Request', description: '', version: '', supported_formats: [] },
    ]
    store.selectIngester('sead_change_request')
    vi.mocked(ingesterApi.ingestProject).mockRejectedValue(new Error('Request failed'))
    vi.spyOn(console, 'error').mockImplementation(() => {})

    await store.ingestProject(projectRequest)

    expect(store.ingestionResult).toBeNull()
    expect(store.error).toBe('Request failed')
    expect(store.loading).toBe(false)
  })

  it('uses a fresh attempt ID for every real action after validate, failure, or lost response', async () => {
    const store = useIngesterStore()
    store.ingesters = [
      { key: 'sead_change_request', name: 'SEAD Change Request', description: '', version: '', supported_formats: [] },
    ]
    store.selectIngester('sead_change_request')
    vi.mocked(ingesterApi.validateProject).mockResolvedValue(validResult)
    vi.mocked(ingesterApi.ingestProject)
      .mockResolvedValueOnce({
        success: false,
        records_processed: 0,
        message: 'Validation failed',
        error_details: "Binding Set 'binding-123' was rejected",
        output_expectation_results: [],
      })
      .mockRejectedValueOnce(new Error('Temporary connection failure'))
      .mockResolvedValueOnce(ingestedResult)
    vi.spyOn(console, 'error').mockImplementation(() => {})

    await store.validateProject(projectRequest)
    await store.ingestProject(projectRequest)
    await store.ingestProject(projectRequest)
    await store.ingestProject(projectRequest)

    expect(ingesterApi.validateProject).toHaveBeenCalledWith(requestWithRunId('attempt-1'))
    expect(ingesterApi.ingestProject).toHaveBeenNthCalledWith(1, requestWithRunId('attempt-2'))
    expect(ingesterApi.ingestProject).toHaveBeenNthCalledWith(2, requestWithRunId('attempt-3'))
    expect(ingesterApi.ingestProject).toHaveBeenNthCalledWith(3, requestWithRunId('attempt-4'))

    const changedIdentityRequest: ProjectIngesterRequest = {
      ...projectRequest,
      submission_context: { ...projectRequest.submission_context, identifier: 'PILOT_BUGS_2' },
    }
    vi.mocked(ingesterApi.validateProject).mockClear()
    await store.validateProject(changedIdentityRequest)
    expect(ingesterApi.validateProject).toHaveBeenCalledWith(requestWithRunId('attempt-5', changedIdentityRequest))

    vi.mocked(ingesterApi.validateProject).mockClear()
    await store.validateProject(projectRequest)
    expect(ingesterApi.validateProject).toHaveBeenCalledWith(requestWithRunId('attempt-6'))
  })

  describe('when SIMS refuses the run ID', () => {
    const conflictedValidation: ValidateResponse = {
      is_valid: false,
      errors: [
        "Entity 'sample' row '0': SIMS rejected the batch (HTTP 409): unresolved proposed binding in binding set leftover-set-1",
      ],
      warnings: [],
      infos: [],
      run_id_conflict: true,
    }
    const conflictedIngestion: IngestResponse = {
      success: false,
      records_processed: 0,
      message: 'Identity resolution incomplete',
      error_details: 'SIMS rejected the batch (HTTP 409): unresolved proposed binding in binding set leftover-set-1',
      run_id_conflict: true,
      output_expectation_results: [],
    }

    beforeEach(() => {
      vi.mocked(ingesterApi.validateProject).mockReset()
      vi.mocked(ingesterApi.ingestProject).mockReset()
    })

    function changeRequestStore() {
      const store = useIngesterStore()
      store.ingesters = [
        {
          key: 'sead_change_request',
          name: 'SEAD Change Request',
          description: '',
          version: '',
          supported_formats: [],
        },
      ]
      store.selectIngester('sead_change_request')
      return store
    }

    it('shows the ingestion conflict once with the fresh ID after validation', async () => {
      const store = changeRequestStore()
      vi.mocked(ingesterApi.validateProject).mockResolvedValue(validResult)
      vi.mocked(ingesterApi.ingestProject).mockResolvedValue(conflictedIngestion)

      await store.validateProject(projectRequest)
      await store.ingestProject(projectRequest)

      expect(ingesterApi.validateProject).toHaveBeenCalledWith(requestWithRunId('attempt-1'))
      expect(ingesterApi.ingestProject).toHaveBeenCalledTimes(1)
      expect(ingesterApi.ingestProject).toHaveBeenCalledWith(requestWithRunId('attempt-2'))
      expect(store.ingestionResult).toEqual(conflictedIngestion)
      expect(store.ingestionResult?.error_details).toContain('leftover-set-1')
      expect(store.loading).toBe(false)
    })

    it('shows a validation conflict without repeating and uses a new ID for the next action', async () => {
      const store = changeRequestStore()
      vi.mocked(ingesterApi.validateProject)
        .mockResolvedValueOnce(validResult)
        .mockResolvedValueOnce(conflictedValidation)
        .mockResolvedValueOnce(validResult)
      vi.mocked(ingesterApi.ingestProject).mockResolvedValue(ingestedResult)

      await store.validateProject(projectRequest)
      await store.validateProject(projectRequest)

      expect(ingesterApi.validateProject).toHaveBeenCalledTimes(2)
      expect(ingesterApi.validateProject).toHaveBeenNthCalledWith(1, requestWithRunId('attempt-1'))
      expect(ingesterApi.validateProject).toHaveBeenNthCalledWith(2, requestWithRunId('attempt-2'))
      expect(store.validationResult).toEqual(conflictedValidation)
      expect(store.validationResult?.errors.join(' ')).toContain('leftover-set-1')

      await store.ingestProject(projectRequest)
      expect(ingesterApi.ingestProject).toHaveBeenCalledWith(requestWithRunId('attempt-3'))
      expect(store.ingestionResult).toEqual(ingestedResult)
    })

    it('reports a conflict on a fresh validation ID without retrying', async () => {
      const store = changeRequestStore()
      vi.mocked(ingesterApi.validateProject).mockResolvedValue(conflictedValidation)

      await store.validateProject(projectRequest)

      expect(ingesterApi.validateProject).toHaveBeenCalledTimes(1)
      expect(ingesterApi.validateProject).toHaveBeenCalledWith(requestWithRunId('attempt-1'))
      expect(store.validationResult).toEqual(conflictedValidation)
    })

    it('does not repeat a conflicted ingestion even when the next ID is fresh', async () => {
      const store = changeRequestStore()
      vi.mocked(ingesterApi.ingestProject).mockResolvedValue(conflictedIngestion)

      await store.ingestProject(projectRequest)

      expect(ingesterApi.ingestProject).toHaveBeenCalledTimes(1)
      expect(ingesterApi.ingestProject).toHaveBeenCalledWith(requestWithRunId('attempt-1'))
      expect(store.ingestionResult).toEqual(conflictedIngestion)
      expect(store.error).toBeNull()
    })
  })

  it('stores dry-run results and keeps the run ID for the next run', async () => {
    const store = useIngesterStore()
    store.ingesters = [
      { key: 'sead_change_request', name: 'SEAD Change Request', description: '', version: '', supported_formats: [] },
    ]
    store.selectIngester('sead_change_request')
    store.error = 'Old error'
    vi.mocked(ingesterApi.dryRunProject).mockResolvedValue(dryRunResult)
    vi.mocked(ingesterApi.ingestProject).mockResolvedValue(ingestedResult)

    await store.dryRunProject(projectRequest)

    expect(ingesterApi.dryRunProject).toHaveBeenCalledWith(requestWithRunId('attempt-1'))
    expect(store.dryRunResult).toEqual(dryRunResult)
    expect(store.error).toBeNull()
    expect(store.loading).toBe(false)

    await store.ingestProject(projectRequest)
    expect(ingesterApi.ingestProject).toHaveBeenCalledWith(requestWithRunId('attempt-1'))

    store.clearDryRun()
    expect(store.dryRunResult).toBeNull()
  })

  it('stores dry-run API errors and clears the previous result', async () => {
    const store = useIngesterStore()
    store.ingesters = [
      { key: 'sead_change_request', name: 'SEAD Change Request', description: '', version: '', supported_formats: [] },
    ]
    store.selectIngester('sead_change_request')
    store.dryRunResult = dryRunResult
    vi.mocked(ingesterApi.dryRunProject).mockRejectedValue({ response: { data: { detail: 'Dry run failed' } } })
    vi.spyOn(console, 'error').mockImplementation(() => {})

    await store.dryRunProject(projectRequest)

    expect(store.dryRunResult).toBeNull()
    expect(store.error).toBe('Dry run failed')
    expect(store.loading).toBe(false)
  })

  it('starts a new project attempt when explicitly reset', async () => {
    const store = useIngesterStore()
    store.ingesters = [
      { key: 'sead_change_request', name: 'SEAD Change Request', description: '', version: '', supported_formats: [] },
    ]
    store.selectIngester('sead_change_request')
    vi.mocked(ingesterApi.validateProject).mockResolvedValue(validResult)

    await store.validateProject(projectRequest)
    store.resetProjectAttempt()
    await store.validateProject(projectRequest)

    expect(ingesterApi.validateProject).toHaveBeenNthCalledWith(1, requestWithRunId('attempt-1'))
    expect(ingesterApi.validateProject).toHaveBeenNthCalledWith(2, requestWithRunId('attempt-2'))
  })

  it('keeps file actions on the existing ingester methods', async () => {
    const store = useIngesterStore()
    store.ingesters = [
      { key: 'example_ingester', name: 'Example Ingester', description: '', version: '', supported_formats: ['xlsx'] },
    ]
    store.selectIngester('example_ingester')
    vi.mocked(ingesterApi.validate).mockResolvedValue(validResult)
    vi.mocked(ingesterApi.ingest).mockResolvedValue(ingestedResult)

    await store.validate({ source: 'input.xlsx' })
    await store.ingest({ source: 'input.xlsx', submission_name: 'test', data_types: 'bugs' })

    expect(ingesterApi.validate).toHaveBeenCalledWith('example_ingester', { source: 'input.xlsx' })
    expect(ingesterApi.ingest).toHaveBeenCalledWith('example_ingester', {
      source: 'input.xlsx',
      submission_name: 'test',
      data_types: 'bugs',
    })
    expect(ingesterApi.validateProject).not.toHaveBeenCalled()
    expect(ingesterApi.ingestProject).not.toHaveBeenCalled()
  })

  it('does not run project actions when Change Request is not selected', async () => {
    const store = useIngesterStore()
    store.ingesters = [
      { key: 'example_ingester', name: 'Example Ingester', description: '', version: '', supported_formats: ['xlsx'] },
    ]
    store.selectIngester('example_ingester')

    await store.validateProject(projectRequest)
    await store.ingestProject(projectRequest)
    await store.dryRunProject(projectRequest)

    expect(store.error).toBe('SEAD Change Request must be selected')
    expect(ingesterApi.dryRunProject).not.toHaveBeenCalled()
    expect(ingesterApi.validateProject).not.toHaveBeenCalled()
    expect(ingesterApi.ingestProject).not.toHaveBeenCalled()
  })
})
