import { beforeEach, describe, expect, it, vi } from 'vitest'
import { nextTick, reactive, toRefs } from 'vue'
import { flushPromises, shallowMount } from '@vue/test-utils'

import IngesterForm from '../IngesterForm.vue'
import type {
  DryRunResponse,
  IngestResponse,
  IngesterMetadata,
  ProjectIngesterRequest,
  ValidateResponse,
} from '@/types/ingester'

vi.mock('pinia', async () => {
  const actual = await vi.importActual<typeof import('pinia')>('pinia')

  return {
    ...actual,
    storeToRefs: (store: object) => toRefs(store),
  }
})

const ingesterStore = reactive({
  ingesters: [] as IngesterMetadata[],
  selectedIngester: null as IngesterMetadata | null,
  validationResult: null as ValidateResponse | null,
  ingestionResult: null as IngestResponse | null,
  dryRunResult: null as DryRunResponse | null,
  error: null as string | null,
  isValidating: false,
  isIngesting: false,
  fetchIngesters: vi.fn(async () => {}),
  validate: vi.fn(async () => {}),
  ingest: vi.fn(async () => {}),
  validateProject: vi.fn(async () => {}),
  ingestProject: vi.fn(async () => {}),
  dryRunProject: vi.fn(async () => {}),
  resetProjectAttempt: vi.fn(),
  selectIngester: vi.fn((key: string) => {
    ingesterStore.selectedIngester = ingesterStore.ingesters.find((ingester) => ingester.key === key) ?? null
  }),
  clearError: vi.fn(() => {
    ingesterStore.error = null
  }),
  clearValidation: vi.fn(() => {
    ingesterStore.validationResult = null
  }),
  clearIngestion: vi.fn(() => {
    ingesterStore.ingestionResult = null
  }),
  clearDryRun: vi.fn(() => {
    ingesterStore.dryRunResult = null
  }),
})

const dataSourceStore = reactive({
  dataSources: [{ name: 'sead_staging', host: 'db.local', port: 5432, database: 'sead_staging' }],
  fetchDataSources: vi.fn(async () => {}),
  dataSourceByName: vi.fn((name: string) => {
    return dataSourceStore.dataSources.find((dataSource) => dataSource.name === name) ?? null
  }),
})

const projectStore = reactive({
  selectedProject: {
    metadata: {
      name: 'pilot_bugs',
      description: 'Pilot bugs change package',
      data_provider_code: 'SEAD',
    },
    options: {
      ingesters: {
        sead_change_request: {
          data_source: 'sead_staging',
          defaults: {
            datatype: 'mal',
            deploy_strategy: 'copy_csv',
            author: 'SEAD Lab',
          },
          options: {
            ignore_columns: ['date_updated'],
          },
        },
      },
    },
  },
})

vi.mock('@/stores/ingester', () => ({
  useIngesterStore: () => ingesterStore,
}))

vi.mock('@/stores/data-source', () => ({
  useDataSourceStore: () => dataSourceStore,
}))

vi.mock('@/stores/project', () => ({
  useProjectStore: () => projectStore,
}))

const slotStub = (name: string) => ({
  name,
  template: '<div><slot /></div>',
})

const textFieldStub = {
  name: 'VTextField',
  props: ['modelValue', 'label', 'rules', 'hint', 'type', 'readonly'],
  template: '<div class="v-text-field-stub" />',
}

const textareaStub = {
  name: 'VTextarea',
  props: ['modelValue', 'label', 'rules', 'hint'],
  template: '<div class="v-textarea-stub" />',
}

const selectStub = {
  name: 'VSelect',
  props: ['modelValue', 'label', 'items', 'rules', 'hint'],
  template: '<div class="v-select-stub" />',
}

const stubs = {
  VCard: slotStub('VCard'),
  VCardTitle: slotStub('VCardTitle'),
  VCardText: slotStub('VCardText'),
  VCardActions: slotStub('VCardActions'),
  VAlert: slotStub('VAlert'),
  VSelect: selectStub,
  VForm: slotStub('VForm'),
  VTextField: textFieldStub,
  VTextarea: textareaStub,
  VExpansionPanels: slotStub('VExpansionPanels'),
  VExpansionPanel: slotStub('VExpansionPanel'),
  VExpansionPanelText: slotStub('VExpansionPanelText'),
  VSwitch: slotStub('VSwitch'),
  VBtn: { name: 'VBtn', props: ['disabled'], template: '<button><slot /></button>' },
  VIcon: true,
  VSpacer: true,
  VTooltip: { name: 'VTooltip', props: ['text'], template: '<span />' },
  FieldTooltip: false, // render the real component
  IngesterMessages: false, // render the real component
}

function mountForm(props: { excludedIngesterKeys?: string[]; projectName?: string; projectLoading?: boolean } = {}) {
  return shallowMount(IngesterForm, {
    props,
    global: {
      renderStubDefaultSlot: true,
      stubs,
    },
  })
}

function findTextField(wrapper: ReturnType<typeof mountForm>, label: string) {
  return wrapper.findAllComponents({ name: 'VTextField' }).find((node) => node.props('label') === label)
}

/** Returns the tooltip text of the field with the given label. */
function tooltipOf(wrapper: ReturnType<typeof mountForm>, label: string): string | undefined {
  return wrapper
    .findAllComponents({ name: 'FieldTooltip' })
    .find((tooltip) =>
      ['VTextField', 'VTextarea', 'VSelect'].some(
        (name) => tooltip.findComponent({ name }).exists() && tooltip.findComponent({ name }).props('label') === label
      )
    )
    ?.props('text')
}

function findTextarea(wrapper: ReturnType<typeof mountForm>, label: string) {
  return wrapper.findAllComponents({ name: 'VTextarea' }).find((node) => node.props('label') === label)
}

describe('IngesterForm', () => {
  beforeEach(() => {
    ingesterStore.validate.mockClear()
    ingesterStore.ingest.mockClear()
    ingesterStore.validateProject.mockClear()
    ingesterStore.ingestProject.mockClear()
    ingesterStore.resetProjectAttempt.mockClear()
    projectStore.selectedProject = {
      metadata: {
        name: 'pilot_bugs',
        description: 'Pilot bugs change package',
        data_provider_code: 'SEAD',
      },
      options: {
        ingesters: {
          sead_change_request: {
            data_source: 'sead_staging',
            defaults: {
              datatype: 'mal',
              deploy_strategy: 'copy_csv',
              author: 'SEAD Lab',
            },
            options: {
              ignore_columns: ['date_updated'],
            },
          },
        },
      },
    }
    ingesterStore.ingesters = [
      {
        key: 'sead_change_request',
        name: 'SEAD Change Request',
        description: 'Emit an MVP Delivery change package',
        version: '1.0.0',
        supported_formats: [],
      },
    ]
    ingesterStore.selectedIngester = ingesterStore.ingesters[0] ?? null
    ingesterStore.validationResult = null
    ingesterStore.ingestionResult = null
    ingesterStore.dryRunResult = null
    ingesterStore.error = null
    ingesterStore.dryRunProject.mockClear()
  })

  it('uses project-only actions for Change Request and keeps confirmation guidance for Dispatch only', async () => {
    ingesterStore.validationResult = {
      is_valid: false,
      errors: [],
      warnings: [],
      infos: [],
      pending_confirmation_report: {
        submission_name: 'bugs_delivery_1',
        project_name: 'pilot_bugs',
        binding_set_uuid: 'binding-123',
        binding_set_state: 'proposed',
        blocked_entities: ['sample'],
        blocked_rows: 2,
        outstanding_step: 'Confirm the Binding Set before change-package generation can continue',
        operator_action: 'Confirm the Binding Set in SIMS, then rerun the ingester with the same submission context',
        rerun_instruction: "Rerun bugs_delivery_1 after confirmation with run ID 'run-abc-123'",
      },
    }
    ingesterStore.ingestionResult = {
      success: false,
      records_processed: 0,
      message: 'Binding Set confirmation incomplete',
      run_id: 'run-abc-123',
      output_expectation_results: [],
      pending_confirmation_report: {
        submission_name: 'bugs_delivery_1',
        project_name: 'pilot_bugs',
        binding_set_uuid: 'binding-123',
        binding_set_state: 'proposed',
        blocked_entities: ['sample'],
        blocked_rows: 2,
        outstanding_step: 'Confirm the Binding Set before change-package generation can continue',
        operator_action: 'Confirm the Binding Set in SIMS, then rerun the ingester with the same submission context',
        rerun_instruction: "Rerun bugs_delivery_1 after confirmation with run ID 'run-abc-123'",
      },
    }

    const wrapper = mountForm({ projectName: 'pilot_bugs' })
    const vm = wrapper.vm as unknown as {
      formValid: boolean
      canRunSelectedIngester: boolean
      selectedIngesterAllowed: boolean
      handleValidate: () => Promise<void>
      handleIngest: () => Promise<void>
      buildProjectRequest: () => ProjectIngesterRequest
    }
    vm.formValid = true
    await nextTick()

    ingesterStore.validate.mockClear()
    ingesterStore.ingest.mockClear()
    ingesterStore.validateProject.mockClear()
    ingesterStore.ingestProject.mockClear()

    expect(wrapper.text()).not.toContain('Binding Set Confirmation Required')
    expect(wrapper.find('[data-test="validation-pending-confirmation"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="ingestion-pending-confirmation"]').text()).toContain('run-abc-123')
    expect(wrapper.find('[data-test="ingestion-pending-confirmation"]').text()).toContain(
      'Confirm the Binding Set in SIMS'
    )
    expect(findTextField(wrapper, 'Source File Path *')).toBeUndefined()
    expect(wrapper.text()).not.toContain('Ignore Columns')
    expect(wrapper.text()).not.toContain('Target Database:')

    const actionButtons = wrapper
      .findAllComponents({ name: 'VBtn' })
      .filter((button) => button.text().includes('Validate') || button.text().includes('Dispatch'))
    expect(actionButtons).toHaveLength(2)
    expect(vm.canRunSelectedIngester).toBe(true)
    expect(vm.selectedIngesterAllowed).toBe(true)
    expect(actionButtons.every((button) => !button.props('disabled'))).toBe(true)

    await vm.handleValidate()
    await vm.handleIngest()

    expect(ingesterStore.validateProject).toHaveBeenCalledWith(vm.buildProjectRequest())
    expect(ingesterStore.ingestProject).toHaveBeenCalledWith(vm.buildProjectRequest())
    expect(ingesterStore.validate).not.toHaveBeenCalled()
    expect(ingesterStore.ingest).not.toHaveBeenCalled()
  })

  it('shows a leftover proposed Binding Set from a structured failure without prompting to confirm it', async () => {
    ingesterStore.ingestionResult = {
      success: false,
      records_processed: 0,
      message: 'Identity resolution incomplete',
      error_details:
        "Entity 'sample' row '0': SIMS rejected the batch (HTTP 409): unresolved proposed binding in binding set leftover-set-1",
      run_id: 'run-next',
      output_expectation_results: [],
    }

    const wrapper = mountForm({ projectName: 'pilot_bugs' })
    await nextTick()

    expect(wrapper.text()).toContain('leftover-set-1')
    expect(wrapper.text()).not.toContain('Confirm the Binding Set in SIMS')
    expect(wrapper.text()).not.toContain('Binding Set Confirmation Required')
    expect(wrapper.text()).not.toContain('Binding Set Confirmation Incomplete')
  })

  it('renders deploy artifact summary and handoff guidance for successful change-package output', () => {
    ingesterStore.ingestionResult = {
      success: true,
      records_processed: 2,
      message: 'Deploy artifact emitted to output/pilot-bugs-001',
      output_path: 'output/pilot-bugs-001',
      scope_name: 'provider://mal/archeobotany/arbodat-pilot',
      run_id: 'run-abc-123',
      output_expectation_results: [],
      deploy_artifact: {
        metadata: {
          deploy_strategy: 'copy_csv',
          scope_name: 'provider://mal/archeobotany/arbodat-pilot',
          run_id: 'run-abc-123',
          binding_set_uuid: 'binding-123',
          change_request_name: 'CR-2026-001',
          non_revertible: true,
        },
        metadata_artifact: {
          cr_name: 'pilot-bugs-001',
          issue_identifier: '455',
        },
        bundle_files: {
          'payload/sample.tsv.gz': 'content',
        },
      },
    }

    const wrapper = mountForm()

    expect(wrapper.text()).toContain('Deploy strategy:')
    expect(wrapper.text()).toContain('copy_csv')
    expect(wrapper.text()).toContain('Bundle name:')
    expect(wrapper.text()).toContain('pilot-bugs-001')
    expect(wrapper.text()).toContain('provider://mal/archeobotany/arbodat-pilot')
    expect(wrapper.text()).toContain('run-abc-123')
    expect(wrapper.text()).toContain('The package uses copy-statements to load data.')
  })

  const dryRunResult: DryRunResponse = {
    success: true,
    message: 'Dry run completed',
    output_path: '/projects/pilot_bugs/output/dry-runs/20261220T090807Z',
    simulated_new_identities: { site: 2, sample_group: 14 },
    skipped_sead_checks: { tbl_sites: 3 },
    sims_checks_not_made: ['Whether the entity types are enabled in SIMS', 'Whether SIMS accepts the batch'],
    output_expectation_results: [],
  }

  it('starts a dry run with the project request from its own button', async () => {
    const wrapper = mountForm({ projectName: 'pilot_bugs' })
    const vm = wrapper.vm as unknown as { formValid: boolean; buildProjectRequest: () => ProjectIngesterRequest }
    const button = wrapper.find('[data-test="dry-run-button"]')
    const buttonComponent = wrapper.findAllComponents({ name: 'VBtn' }).find((node) => node.text().includes('Dry run'))!
    vm.formValid = false
    await nextTick()
    expect(buttonComponent.props('disabled')).toBe(true)

    vm.formValid = true
    await nextTick()
    expect(buttonComponent.props('disabled')).toBe(false)
    await button.trigger('click')
    await flushPromises()

    expect(ingesterStore.dryRunProject).toHaveBeenCalledTimes(1)
    expect(ingesterStore.dryRunProject).toHaveBeenCalledWith(vm.buildProjectRequest())
    expect(ingesterStore.ingestProject).not.toHaveBeenCalled()
  })

  it('shows what a dry run simulated, what it did not check and where the files are', () => {
    ingesterStore.dryRunResult = dryRunResult

    const result = mountForm({ projectName: 'pilot_bugs' }).find('[data-test="dry-run-result"]')

    expect(result.text()).toContain('SIMS was not contacted')
    expect(result.text()).toContain('Simulated new identities')
    expect(result.text()).toContain('site: 2')
    expect(result.text()).toContain('sample_group: 14')
    expect(result.text()).toContain('Whether the entity types are enabled in SIMS')
    expect(result.text()).toContain('Whether SIMS accepts the batch')
    expect(result.text()).toContain('tbl_sites: 3')
    expect(result.text()).toContain('/projects/pilot_bugs/output/dry-runs/20261220T090807Z')
    expect(result.text()).not.toContain('Handoff')
  })

  it('shows the error of a failed dry run, with the folder only when it was kept', async () => {
    ingesterStore.dryRunResult = {
      ...dryRunResult,
      success: false,
      message: 'Target collision checks failed',
      error_details: 'Row 1 collides',
    }
    const wrapper = mountForm({ projectName: 'pilot_bugs' })
    const result = () => wrapper.find('[data-test="dry-run-result"]').text()

    expect(result()).toContain('Target collision checks failed')
    expect(result()).toContain('Row 1 collides')
    expect(result()).toContain('/output/dry-runs/')

    ingesterStore.dryRunResult = { ...ingesterStore.dryRunResult, output_path: null }
    await nextTick()
    expect(result()).not.toContain('Files')
  })

  it('groups many row errors per entity for a dry run, Dispatch and Validate', async () => {
    const errors = [
      "Entity 'taxa' has 1200 row(s) without a resolved target ID for 'taxon_id'",
      ...Array.from({ length: 1200 }, (_, row) => `Entity 'taxa' row '${row}': No approval for this business key`),
    ]
    ingesterStore.dryRunResult = {
      ...dryRunResult,
      success: false,
      message: 'Validation failed',
      error_details: errors.join('\n'),
    }
    ingesterStore.ingestionResult = {
      success: false,
      records_processed: 0,
      message: 'Validation failed',
      error_details: errors.join('\n'),
      output_expectation_results: [],
    }
    ingesterStore.validationResult = { is_valid: false, errors, warnings: [], infos: [] }

    const lists = mountForm({ projectName: 'pilot_bugs' }).findAll('[data-testid="ingester-messages"]')

    expect(lists).toHaveLength(3)
    for (const list of lists) {
      expect(list.findAll('li')).toHaveLength(2)
      expect(list.text()).toContain('taxa (1201 messages)')
      expect(list.text()).toContain('No approval for this business key')
      expect(list.text()).toContain('1200 rows: 0–1199')
    }
  })

  it('clears the dry-run result on Dispatch and Reset', async () => {
    const wrapper = mountForm({ projectName: 'pilot_bugs' })
    const vm = wrapper.vm as unknown as { formValid: boolean; handleIngest: () => Promise<void>; resetForm: () => void }
    vm.formValid = true
    await nextTick()

    ingesterStore.dryRunResult = dryRunResult
    await vm.handleIngest()
    expect(ingesterStore.dryRunResult).toBeNull()

    ingesterStore.dryRunResult = dryRunResult
    vm.resetForm()
    expect(ingesterStore.dryRunResult).toBeNull()
  })

  it('shows backend errors for blocked Change Request business keys', () => {
    ingesterStore.validationResult = {
      is_valid: false,
      errors: ["Entity 'sample' has duplicate values for declared business key 'sample_code'."],
      warnings: ["Entity 'site' row '2': Check the site name"],
      infos: ["Entity 'site' row '2': Using the configured site mapping"],
    }

    const wrapper = mountForm()
    const result = wrapper.find('[data-test="project-ingester-validation-result"]')

    expect(result.text()).toContain('Validation Results')
    expect(result.text()).toContain('Validation Failed')
    expect(result.text()).toContain('1 error, 1 warning, 1 informational message')
    expect(result.text()).toContain('Errors (1)')
    expect(result.text()).toContain('Warnings (1)')
    expect(result.text()).toContain('Info (1)')
    expect(result.text()).toContain('sample (1 message)')
    expect(result.text()).toContain("has duplicate values for declared business key 'sample_code'.")
    expect(result.text()).toContain('site (1 message)')
    expect(result.text()).toContain('1 row: 2')
    expect(result.text()).toContain('Check the site name')
    expect(result.text()).toContain('Using the configured site mapping')
  })

  it('prefills project-derived submission context fields and exposes backend-matched validation rules', async () => {
    const wrapper = mountForm({ projectName: 'pilot_bugs' })
    await nextTick()

    const submissionNameField = findTextField(wrapper, 'Submission Name *')
    const identifierField = findTextField(wrapper, 'Submission Identifier *')
    const timestampField = findTextField(wrapper, 'Dispatch Timestamp *')
    const descriptionField = findTextarea(wrapper, 'Description')

    expect(findTextField(wrapper, 'Project Name *')).toBeUndefined()
    expect(submissionNameField?.props('modelValue')).toBe('pilot_bugs_mal')
    expect(findTextField(wrapper, 'Submission Identifier *')?.props('modelValue')).toBe('PILOT_BUGS')
    expect(descriptionField?.props('modelValue')).toBe('Pilot bugs change package')
    expect(tooltipOf(wrapper, 'Submission Name *')).toContain(
      'Auto-derived from the active project and selected datatype'
    )
    expect(tooltipOf(wrapper, 'Submission Identifier *')).toContain('Auto-derived from the active project name')
    expect(tooltipOf(wrapper, 'Description')).toContain('Auto-derived from project metadata')

    const identifierRules = identifierField!.props('rules') as Array<(value: string) => boolean | string>
    const timestampRules = timestampField!.props('rules') as Array<(value: string) => boolean | string>
    const descriptionRules = descriptionField!.props('rules') as Array<(value: string) => boolean | string>

    expect(identifierRules[1]?.('bad-id')).toBe('Use only A-Z, 0-9, and _; max 39 characters')
    expect(identifierRules[1]?.('pilot_bugs')).toBe(true)
    expect(timestampRules[1]?.('not-a-date')).toBe('Use the format YYYY-MM-DD HH:MM:SS')
    expect(descriptionRules[0]?.('line one\nline two')).toBe('Use a single line shorter than 80 characters')

    const request = (
      wrapper.vm as unknown as { buildProjectRequest: () => ProjectIngesterRequest }
    ).buildProjectRequest()
    expect(request).toMatchObject({
      project_name: 'pilot_bugs',
      deploy_strategy: 'copy_csv',
      submission_context: {
        submission_name: 'pilot_bugs_mal',
        datatype: 'mal',
        identifier: 'PILOT_BUGS',
        description: 'Pilot bugs change package',
        author: 'SEAD Lab',
      },
    })
    expect(request).not.toHaveProperty('source')
    expect(request).not.toHaveProperty('config')
    expect(request.submission_context).not.toHaveProperty('project_name')
    expect(request.submission_context).not.toHaveProperty('data_provider_code')
  })

  it('shows field help only in tooltips and leaves the notices to the context help', async () => {
    const wrapper = mountForm({ projectName: 'pilot_bugs' })
    await nextTick()

    const fields = ['VTextField', 'VTextarea', 'VSelect'].flatMap((name) => wrapper.findAllComponents({ name }))
    expect(fields.length).toBeGreaterThan(8)
    for (const field of fields) {
      expect(field.props('hint'), field.props('label')).toBeUndefined()
      expect(tooltipOf(wrapper, field.props('label')), field.props('label')).toBeTruthy()
    }
    expect(wrapper.findAllComponents({ name: 'VAlert' })).toHaveLength(0)
    expect(wrapper.text()).not.toContain('Auto-derived')
    expect(wrapper.text()).not.toContain('Operator')
  })

  it('says in the tooltip when a project-derived value has been changed', async () => {
    const wrapper = mountForm({ projectName: 'pilot_bugs' })
    await nextTick()

    findTextField(wrapper, 'Submission Identifier *')!.vm.$emit('update:modelValue', 'MY_ID')
    await nextTick()

    expect(tooltipOf(wrapper, 'Submission Identifier *')).toContain('Changed for this run')
    expect(tooltipOf(wrapper, 'Submission Identifier *')).not.toContain('Auto-derived')
  })

  it('does not call a field changed when the project has no value for it', async () => {
    projectStore.selectedProject.metadata.description = ''
    const wrapper = mountForm({ projectName: 'pilot_bugs' })
    await nextTick()

    expect(tooltipOf(wrapper, 'Description')).toBe('Optional package description shown in deploy metadata.')
  })

  it('shows the timestamp as YYYY-MM-DD HH:MM:SS and sends it as ISO-8601', async () => {
    vi.useFakeTimers()
    try {
      vi.setSystemTime(new Date(2026, 0, 2, 3, 4, 5))
      const wrapper = mountForm({ projectName: 'pilot_bugs' })
      await nextTick()

      const field = findTextField(wrapper, 'Dispatch Timestamp *')!
      expect(field.props('modelValue')).toBe('2026-01-02 03:04:05')
      expect(field.props('type')).toBeUndefined()

      field.vm.$emit('update:modelValue', ' 2026-12-21 05:30:07 ')
      await nextTick()
      const vm = wrapper.vm as unknown as { buildProjectRequest: () => ProjectIngesterRequest }
      expect(vm.buildProjectRequest().submission_context.timestamp).toBe('2026-12-21T05:30:07')
    } finally {
      vi.useRealTimers()
    }
  })

  it('accepts only real dates and times in the timestamp format', () => {
    const wrapper = mountForm({ projectName: 'pilot_bugs' })
    const rules = findTextField(wrapper, 'Dispatch Timestamp *')!.props('rules') as Array<
      (value: string) => boolean | string
    >
    const check = (value: string) => rules[1]?.(value)

    expect(check('2026-12-21 05:30:07')).toBe(true)
    expect(check('2028-02-29 00:00:00')).toBe(true)
    for (const value of [
      '2026-02-29 00:00:00',
      '2026-13-01 00:00:00',
      '2026-12-21 24:00:00',
      '2026-12-21 05:60:00',
      '2026-12-21 05:30',
      '12/21/2026 05:30:07',
    ]) {
      expect(check(value), value).toBe('Use the format YYYY-MM-DD HH:MM:SS')
    }
  })

  it('offers inline staging for Change Request runs and sends it with the project request', async () => {
    const wrapper = mountForm({ projectName: 'pilot_bugs' })
    await nextTick()

    const deploySelect = wrapper
      .findAllComponents({ name: 'VSelect' })
      .find((node) => node.props('label') === 'Deploy Output *')
    expect(deploySelect?.props('items')).toContainEqual(
      expect.objectContaining({ title: 'Inline Staging SQL Package', value: 'inline_staging' })
    )

    deploySelect!.vm.$emit('update:modelValue', 'inline_staging')
    await nextTick()

    const request = (
      wrapper.vm as unknown as { buildProjectRequest: () => ProjectIngesterRequest }
    ).buildProjectRequest()
    expect(request.deploy_strategy).toBe('inline_staging')
  })

  it('enables Change Request actions only after the route project is loaded and matches', async () => {
    const wrapper = mountForm({ projectName: 'route_project', projectLoading: true })
    const vm = wrapper.vm as unknown as {
      formValid: boolean
      buildProjectRequest: () => ProjectIngesterRequest
    }
    vm.formValid = true
    await nextTick()

    expect(vm.buildProjectRequest().project_name).toBe('route_project')
    const actionButtons = wrapper
      .findAllComponents({ name: 'VBtn' })
      .filter((button) => button.text().includes('Validate') || button.text().includes('Dispatch'))
    expect(actionButtons.every((button) => button.props('disabled'))).toBe(true)

    projectStore.selectedProject.metadata.name = 'route_project'
    await wrapper.setProps({ projectLoading: false })
    await nextTick()

    expect(vm.buildProjectRequest().project_name).toBe('route_project')
    expect(actionButtons.every((button) => !button.props('disabled'))).toBe(true)
  })

  it('keeps Change Request actions disabled when there is no route project', async () => {
    const wrapper = mountForm()
    const vm = wrapper.vm as unknown as { formValid: boolean; handleValidate: () => Promise<void> }
    vm.formValid = true
    await nextTick()

    const actionButtons = wrapper.findAllComponents({ name: 'VBtn' }).slice(0, 2)
    expect(actionButtons.every((button) => button.props('disabled'))).toBe(true)
    await vm.handleValidate()
    expect(ingesterStore.validateProject).not.toHaveBeenCalled()
  })

  it('resets the stored project attempt when the form is reset', () => {
    const wrapper = mountForm({ projectName: 'pilot_bugs' })
    const vm = wrapper.vm as unknown as { resetForm: () => void }
    vm.resetForm()
    expect(ingesterStore.resetProjectAttempt).toHaveBeenCalled()
  })

  it('resets the stored project attempt when any submission identity field changes', async () => {
    const wrapper = mountForm({ projectName: 'pilot_bugs' })
    const vm = wrapper.vm as unknown as {
      form: { submission_name: string }
      seadChangeRequest: { timestamp: string; datatype: string; identifier: string }
    }
    await nextTick()

    vm.form.submission_name = 'new_submission'
    await nextTick()
    expect(ingesterStore.resetProjectAttempt).toHaveBeenCalled()

    for (const field of ['timestamp', 'datatype', 'identifier'] as const) {
      ingesterStore.resetProjectAttempt.mockClear()
      vm.seadChangeRequest[field] = `${vm.seadChangeRequest[field]}_changed`
      await nextTick()
      expect(ingesterStore.resetProjectAttempt).toHaveBeenCalled()
    }

    ingesterStore.resetProjectAttempt.mockClear()
    await wrapper.setProps({ projectName: 'different_route_project' })
    await nextTick()
    expect(ingesterStore.resetProjectAttempt).toHaveBeenCalled()
  })

  it('filters excluded ingesters and keeps ordinary ingesters actionable', async () => {
    const ordinaryIngester: IngesterMetadata = {
      key: 'ordinary',
      name: 'Ordinary Ingester',
      description: 'Project-independent',
      version: '1.0.0',
      supported_formats: ['xlsx'],
    }
    ingesterStore.ingesters.push(ordinaryIngester)
    ingesterStore.selectedIngester = ordinaryIngester

    const wrapper = mountForm({ excludedIngesterKeys: ['sead_change_request'] })
    const vm = wrapper.vm as unknown as { formValid: boolean; form: { source: string } }
    vm.formValid = true
    vm.form.source = 'input.xlsx'
    await nextTick()

    const workflowSelector = wrapper.findComponent({ name: 'VSelect' })
    expect(workflowSelector.props('items')).toEqual([ordinaryIngester])

    await (wrapper.vm as unknown as { handleValidate: () => Promise<void> }).handleValidate()
    await (wrapper.vm as unknown as { handleIngest: () => Promise<void> }).handleIngest()

    expect(ingesterStore.validate).toHaveBeenCalledOnce()
    expect(ingesterStore.ingest).toHaveBeenCalledOnce()
    expect(ingesterStore.validate).toHaveBeenCalledWith(expect.objectContaining({ source: 'input.xlsx' }))
    expect(ingesterStore.ingest).toHaveBeenCalledWith(expect.objectContaining({ source: 'input.xlsx' }))
    expect(ingesterStore.validateProject).not.toHaveBeenCalled()
    expect(ingesterStore.ingestProject).not.toHaveBeenCalled()
  })
})
