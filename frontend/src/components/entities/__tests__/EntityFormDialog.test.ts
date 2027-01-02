import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { nextTick, type Component, type SetupContext } from 'vue'
import { createVuetify } from 'vuetify'
import { load as loadYaml } from 'js-yaml'
import * as components from 'vuetify/components'
import * as directives from 'vuetify/directives'

import type { ColumnAvailabilityResponse, EntityResponse } from '@/api/entities'
import type { TargetModelDirectForeignKeysResponse, TargetModelEntityOption } from '@/api/projects'
import { api } from '@/api'
import EntityFormDialog from '../EntityFormDialog.vue'
import { getExtraColumnDiagnostics } from '../extraColumnsEditorUtils'

const mockState = vi.hoisted(() => ({
  entities: [] as EntityResponse[],
  referenceEntities: null as EntityResponse[] | null,
  currentProjectName: 'arbodat',
  getCompletedEntitiesFor: vi.fn(),
  previewData: null as any,
  previewLoading: false,
  previewError: null as any,
  previewLastRefresh: new Date('2026-03-31T12:00:00Z'),
  create: vi.fn(),
  update: vi.fn(),
  previewEntity: vi.fn(async () => mockState.previewData),
  debouncedPreviewEntity: vi.fn(),
  getSuggestionsForEntity: vi.fn(),
  columnAvailability: null as ColumnAvailabilityResponse | null,
  columnAvailabilityError: null as { message: string; tips?: string[] } | null,
  refreshColumnAvailability: vi.fn(),
  showError: vi.fn(),
  showWarning: vi.fn(),
  getTargetModelEntityOptions: vi.fn(),
  getTargetModelDirectForeignKeys: vi.fn(),
  getEntityTypes: vi.fn(),
  getValidDirectives: vi.fn(async () => []),
  getEntity: vi.fn(),
  getValues: vi.fn(),
  updateValues: vi.fn(),
  retryFixedEntityMapping: vi.fn(),
  setMappingSyncPending: vi.fn(),
  introspectQueryColumns: vi.fn(async () => []),
  syncCachedEntity: vi.fn(),
  focusCombobox: vi.fn(),
}))

vi.mock('@/composables', async () => {
  const vue = await import('vue')

  return {
    useEntities: () => ({
      entities: vue.ref(mockState.entities),
      create: mockState.create,
      update: mockState.update,
    }),
    useSuggestions: () => ({
      getSuggestionsForEntity: mockState.getSuggestionsForEntity,
      loading: vue.ref(false),
    }),
    useColumnAvailability: () => ({
      availability: vue.ref(mockState.columnAvailability),
      loading: vue.ref(false),
      error: vue.ref(mockState.columnAvailabilityError),
      refresh: mockState.refreshColumnAvailability,
    }),
    useEntityPreview: () => ({
      previewData: vue.ref(mockState.previewData),
      loading: vue.ref(mockState.previewLoading),
      error: vue.ref(mockState.previewError),
      lastRefresh: vue.ref(mockState.previewLastRefresh),
      previewEntity: mockState.previewEntity,
      debouncedPreviewEntity: mockState.debouncedPreviewEntity,
      clearPreview: vi.fn(),
    }),
    useSettings: () => ({
      enableFkSuggestions: vue.ref(false),
    }),
  }
})

vi.mock('@/composables/useNotification', () => ({
  useNotification: () => ({
    error: mockState.showError,
    warning: mockState.showWarning,
  }),
}))

vi.mock('@/stores', () => ({
  useProjectStore: () => ({
    selectedProject: { options: { data_sources: {} } },
    currentProjectName: mockState.currentProjectName,
  }),
  useEntityStore: () => ({
    overlayInitialTab: 'form',
    syncCachedEntity: mockState.syncCachedEntity,
    getCompletedEntitiesFor: mockState.getCompletedEntitiesFor,
    setMappingSyncPending: mockState.setMappingSyncPending,
    mappingSyncPending: null,
  }),
}))

vi.mock('@/api', () => ({
  api: {
    entities: {
      get: mockState.getEntity,
      getValues: mockState.getValues,
      updateValues: mockState.updateValues,
      retryFixedEntityMapping: mockState.retryFixedEntityMapping,
    },
    projects: {
      getTargetModelEntityOptions: mockState.getTargetModelEntityOptions,
      getTargetModelDirectForeignKeys: mockState.getTargetModelDirectForeignKeys,
    },
    dataSources: {
      getEntityTypes: mockState.getEntityTypes,
    },
    excelMetadata: {
      fetch: vi.fn(async () => ({ sheets: [], columns: [] })),
    },
  },
}))

vi.mock('@/api/query', () => ({
  queryApi: {
    introspectQueryColumns: mockState.introspectQueryColumns,
  },
}))

const vuetify = createVuetify({ components, directives })

const childStubs = {
  teleport: true,
  VDialog: {
    props: ['modelValue', 'location', 'offset', 'height'],
    template:
      '<div class="v-dialog-stub" :data-location="location" :data-offset="offset" :data-height="height"><slot /></div>',
  },
  VTabs: {
    props: ['modelValue'],
    emits: ['update:modelValue'],
    setup(_props: Record<string, unknown>, { emit }: SetupContext) {
      return {
        handleTabClick: (event: MouseEvent) => {
          const tabValue = (event.target as HTMLElement).closest<HTMLElement>('[data-tab-value]')?.dataset.tabValue
          if (tabValue) emit('update:modelValue', tabValue)
        },
      }
    },
    template: '<div class="v-tabs-stub" @click="handleTabClick"><slot /></div>',
  },
  VTab: {
    name: 'VTab',
    props: ['value', 'disabled'],
    template:
      '<button type="button" class="v-tab-stub" :data-tab-value="value" :data-disabled="String(disabled)"><slot /></button>',
  },
  VWindow: {
    template: '<div class="v-window-stub"><slot /></div>',
  },
  VWindowItem: {
    props: ['value'],
    template: '<div class="v-window-item-stub" :data-window-value="value"><slot /></div>',
  },
  VTooltip: {
    template: '<div><slot name="activator" :props="{}" /><slot /></div>',
  },
  VOverlay: {
    template: '<div><slot /></div>',
  },
  VProgressCircular: {
    template: '<div class="v-progress-circular-stub" />',
  },
  VSelect: {
    name: 'VSelect',
    props: ['modelValue', 'label', 'items', 'disabled', 'loading'],
    template: '<div class="v-select-stub" :data-label="label" :data-disabled="String(disabled)"><slot /></div>',
  },
  VAutocomplete: {
    name: 'VAutocomplete',
    props: ['modelValue', 'label', 'items', 'disabled', 'clearable', 'loading', 'itemTitle', 'itemValue'],
    template:
      '<div class="v-autocomplete-stub" :data-label="label" :data-disabled="String(disabled)"><slot name="append-inner" /><slot /></div>',
  },
  VCombobox: {
    name: 'VCombobox',
    props: ['modelValue', 'label', 'items', 'disabled'],
    methods: { focus: mockState.focusCombobox },
    template:
      '<div class="v-combobox-stub" :data-label="label" :data-disabled="String(disabled)"><slot v-for="(item, index) in modelValue" name="chip" :item="{ raw: item, title: item }" :props="{ closable: true }" :key="index" /><slot name="append-inner" /><slot /></div>',
  },
  ValueReferenceChip: {
    name: 'ValueReferenceChip',
    props: ['value', 'chipProps', 'entities'],
    template: '<span data-testid="value-reference-chip">{{ value }}</span>',
  },
  VMenu: {
    props: ['modelValue'],
    emits: ['update:modelValue'],
    template: `<div>
      <slot name="activator" :props="{ onClick: () => $emit('update:modelValue', true) }" />
      <div v-if="modelValue"><slot /></div>
    </div>`,
  },
  YamlEditor: {
    name: 'YamlEditor',
    props: ['modelValue'],
    template: '<div data-testid="yaml-editor" />',
  },
  SqlEditor: { template: '<div data-testid="sql-editor" />' },
  ForeignKeyEditor: {
    name: 'ForeignKeyEditor',
    props: ['modelValue', 'columnCandidates', 'referenceEntities', 'referenceSuggestions'],
    template: '<div data-testid="foreign-key-editor" />',
  },
  FiltersEditor: { template: '<div data-testid="filters-editor" />' },
  UnnestEditor: {
    name: 'UnnestEditor',
    props: ['modelValue', 'idVarColumns', 'valueVarColumns', 'referenceEntities', 'referenceSuggestions'],
    template: '<div data-testid="unnest-editor" />',
  },
  AppendEditor: { template: '<div data-testid="append-editor" />' },
  BranchEditor: { template: '<div data-testid="branch-editor" />' },
  ExtraColumnsEditor: {
    name: 'ExtraColumnsEditor',
    props: ['availableColumns', 'reservedNames', 'publicIdName'],
    template: '<div data-testid="extra-columns-editor" />',
  },
  ReplacementsEditor: {
    name: 'ReplacementsEditor',
    props: ['modelValue', 'availableColumns'],
    template: '<div data-testid="replacements-editor" />',
  },
  FixedValuesGrid: {
    name: 'FixedValuesGrid',
    props: ['modelValue', 'columns', 'publicId', 'columnTypes'],
    template: '<div data-testid="fixed-values-grid" />',
  },
  SuggestionsPanel: { template: '<div data-testid="suggestions-panel" />' },
  MaterializeDialog: { name: 'MaterializeDialog', template: '<div data-testid="materialize-dialog" />' },
  UnmaterializeDialog: { name: 'UnmaterializeDialog', template: '<div data-testid="unmaterialize-dialog" />' },
  AgGridVue: { template: '<div data-testid="preview-grid" />' },
}

function createEntity(name: string, entity_data: Record<string, unknown>): EntityResponse {
  return {
    name,
    entity_data,
    etag: `etag-${name}`,
  }
}

function makeMappingPending(overrides: Record<string, unknown> = {}) {
  return {
    status: 'pending' as const,
    rows_saved: true,
    project: 'arbodat',
    entity: 'method',
    storage_kind: 'inline' as const,
    local_key: 'label',
    public_id: 'method_id',
    operations: [
      {
        op: 'upsert' as const,
        key: 'Sampling',
        target_id: 54,
        expected_row_present: true,
        expected_saved_id: 54,
        prior_link: null,
        row_index: 0,
      },
    ],
    entry: null,
    expected_row_version: 'rows-v1',
    expected_sidecar_version: 'sidecar-v1',
    ...overrides,
  }
}

const mergedEntity = createEntity('analysis_entity', {
  type: 'merged',
  public_id: 'analysis_entity_id',
  keys: ['sample_name'],
  columns: ['sample_name', 'dating_value'],
  branches: [
    { name: 'abundance', source: 'abundance_source', keys: ['sample_name'] },
    { name: 'relative_dating', source: 'relative_dating_source', keys: ['sample_name'] },
  ],
})

const fixedEntity: EntityResponse = {
  name: 'method',
  etag: 'etag-method',
  fixed_schema: {
    full_columns: ['system_id', 'method_id', 'label', 'created_at'],
    editable_columns: ['label', 'created_at'],
    identity_columns: ['system_id', 'method_id'],
    key_columns: ['label'],
    order_source: 'stored',
  },
  entity_data: {
    type: 'fixed',
    public_id: 'method_id',
    keys: ['label'],
    columns: ['system_id', 'method_id', 'label', 'created_at'],
    column_types: {
      label: 'string',
      created_at: 'date',
    },
    values: [[1, 53, 'Sampling', '2026-05-19']],
  },
}

// Backend metadata order differs from the business-key order: the produced key
// `label` follows `created_at` in the authoritative full schema.
const orderedFixedEntity: EntityResponse = {
  name: 'method',
  etag: 'etag-method-ordered',
  fixed_schema: {
    full_columns: ['system_id', 'method_id', 'created_at', 'label'],
    editable_columns: ['created_at'],
    identity_columns: ['system_id', 'method_id'],
    key_columns: ['label'],
    order_source: 'stored',
  },
  entity_data: {
    type: 'fixed',
    public_id: 'method_id',
    keys: ['label'],
    columns: ['created_at', 'label'],
    column_types: {
      label: 'string',
      created_at: 'date',
    },
    values: [[1, 53, '2026-05-19', 'Sampling']],
  },
}

// A fixed entity whose values live in external storage.
const externalFixedEntity: EntityResponse = {
  name: 'method',
  etag: 'etag-method-external',
  fixed_schema: {
    full_columns: ['system_id', 'method_id', 'created_at', 'label'],
    editable_columns: ['created_at'],
    identity_columns: ['system_id', 'method_id'],
    key_columns: ['label'],
    order_source: 'stored',
  },
  entity_data: {
    type: 'fixed',
    public_id: 'method_id',
    keys: ['label'],
    columns: ['created_at', 'label'],
    values: '@load:materialized/method.parquet',
  },
}

const sourceEntities = [
  createEntity('abundance_source', {
    type: 'entity',
    public_id: 'abundance_id',
    columns: ['sample_name', 'abundance_value'],
    keys: ['sample_name'],
  }),
  createEntity('relative_dating_source', {
    type: 'entity',
    public_id: 'relative_dating_id',
    columns: ['sample_name', 'dating_value'],
    keys: ['sample_name'],
  }),
  mergedEntity,
]

const mixedValueSources = {
  location_type: 'public_id',
  method: 'system_id',
  stale_target: 'public_id',
}

const locationForeignKeys = [{ entity: 'method', local_keys: ['method_id'], remote_keys: ['method_id'] }]
const locationDependsOn = ['method']

function createLocationEntity(valueSources?: Record<string, unknown>): EntityResponse {
  return createEntity('location', {
    type: 'entity',
    public_id: 'location_id',
    keys: ['location_name'],
    columns: ['location_name'],
    foreign_keys: locationForeignKeys,
    depends_on: locationDependsOn,
    ...(valueSources === undefined ? {} : { foreign_key_value_sources: valueSources }),
  })
}

function mountEntityFormDialog(
  props: Partial<InstanceType<typeof EntityFormDialog>['$props']> = {},
  stubs: Record<string, boolean | Component> = childStubs
) {
  return mount(EntityFormDialog, {
    props: {
      modelValue: true,
      projectName: 'arbodat',
      mode: 'create',
      ...props,
    },
    global: {
      plugins: [vuetify],
      stubs,
    },
  })
}

function findSelectByLabel(wrapper: ReturnType<typeof mountEntityFormDialog>, label: string) {
  return wrapper.findAllComponents({ name: 'VSelect' }).find((component) => component.props('label') === label)
}

function findTabByValue(wrapper: ReturnType<typeof mountEntityFormDialog>, value: string) {
  return wrapper.findAllComponents({ name: 'VTab' }).find((component) => component.props('value') === value)
}

function findAutocompleteByLabel(wrapper: ReturnType<typeof mountEntityFormDialog>, label: string) {
  return wrapper.findAllComponents({ name: 'VAutocomplete' }).find((component) => component.props('label') === label)
}

function findComboboxItemsByLabel(wrapper: ReturnType<typeof mountEntityFormDialog>, label: string) {
  return wrapper
    .findAllComponents({ name: 'VCombobox' })
    .find((component) => component.props('label') === label)
    ?.props('items')
}

function findTextFieldByLabel(wrapper: ReturnType<typeof mountEntityFormDialog>, label: string) {
  return wrapper.findAllComponents({ name: 'VTextField' }).find((component) => component.props('label') === label)
}

function createTargetModelEntityOption(overrides: Partial<TargetModelEntityOption> = {}): TargetModelEntityOption {
  return {
    name: 'target_fact',
    role: 'fact',
    required: true,
    description: 'Target fact',
    target_table: 'tbl_target_fact',
    public_id: 'target_fact_id',
    required_columns: [],
    required_links: [],
    ...overrides,
  }
}

async function setTextFieldValue(wrapper: ReturnType<typeof mountEntityFormDialog>, label: string, value: string) {
  const field = findTextFieldByLabel(wrapper, label)
  if (!field) throw new Error(`Missing text field: ${label}`)

  field.vm.$emit('update:modelValue', value)
  await flushPromises()
  await nextTick()
}

// None of these ID columns are produced by the `location` entity, which keeps the
// selector independent of the entity's declared columns.
const directFkRelationships = [
  { target_entity: 'location_type', public_id: 'location_type_id', target_table: 'tbl_location_type' },
  { target_entity: 'method', public_id: 'method_id', target_table: 'tbl_method' },
  { target_entity: 'weather_type', public_id: 'weather_type_id', target_table: 'tbl_weather_type' },
]

async function waitForDirectForeignKeys(wrapper: ReturnType<typeof mountEntityFormDialog>): Promise<void> {
  await vi.waitFor(() => expect(mockState.getTargetModelDirectForeignKeys).toHaveBeenCalled())
  // Prior dialog instances can leave a debounced call pending, so wait for this
  // wrapper's own request to settle instead of only for the shared mock.
  // The control is not rendered while loading, so read the state from the component.
  await vi.waitFor(() => expect((wrapper.vm as any).directTargetIdsUiState).not.toBe('loading'))
  await flushPromises()
  await nextTick()
}

describe('EntityFormDialog', () => {
  beforeEach(() => {
    mockState.entities = [...sourceEntities]
    mockState.referenceEntities = null
    mockState.currentProjectName = 'arbodat'
    mockState.getCompletedEntitiesFor.mockReset()
    mockState.getCompletedEntitiesFor.mockImplementation((projectName: string) =>
      mockState.currentProjectName === projectName ? mockState.referenceEntities : null
    )
    mockState.create.mockReset()
    mockState.create.mockResolvedValue(undefined)
    mockState.update.mockReset()
    mockState.update.mockResolvedValue(undefined)
    mockState.previewData = {
      entity_name: 'analysis_entity',
      rows: [
        {
          analysis_entity_branch: 'abundance',
          abundance_id: 1,
          relative_dating_id: null,
          sample_name: 'S1',
        },
      ],
      columns: [
        {
          name: 'analysis_entity_branch',
          data_type: 'string',
          nullable: false,
          is_key: false,
          is_derived: true,
          derived_from: null,
        },
        { name: 'abundance_id', data_type: 'int', nullable: true, is_key: false, is_derived: true, derived_from: null },
        {
          name: 'relative_dating_id',
          data_type: 'int',
          nullable: true,
          is_key: false,
          is_derived: true,
          derived_from: null,
        },
        {
          name: 'sample_name',
          data_type: 'string',
          nullable: false,
          is_key: true,
          is_derived: false,
          derived_from: null,
        },
      ],
      total_rows_in_preview: 1,
      estimated_total_rows: 1,
      execution_time_ms: 5,
      has_dependencies: true,
      dependencies_loaded: ['abundance_source', 'relative_dating_source'],
      cache_hit: false,
      validation_issues: [],
    }
    mockState.previewLoading = false
    mockState.previewError = null
    mockState.getTargetModelEntityOptions.mockReset()
    mockState.getTargetModelEntityOptions.mockResolvedValue({ configured: false, entities: [] })
    mockState.getTargetModelDirectForeignKeys.mockReset()
    mockState.getTargetModelDirectForeignKeys.mockResolvedValue({ state: 'resolved', relationships: [] })
    mockState.getEntityTypes.mockReset()
    mockState.getEntityTypes.mockResolvedValue([
      { value: 'entity', title: 'Entity', subtitle: 'Derived from another entity' },
      { value: 'fixed', title: 'Fixed values', subtitle: 'Static values' },
      { value: 'sql', title: 'SQL', subtitle: 'Query a data source' },
      { value: 'csv', title: 'CSV', subtitle: 'Read a CSV file' },
    ])
    mockState.previewEntity.mockClear()
    mockState.debouncedPreviewEntity.mockClear()
    mockState.getSuggestionsForEntity.mockReset()
    mockState.columnAvailability = null
    mockState.columnAvailabilityError = null
    mockState.refreshColumnAvailability.mockReset()
    mockState.showError.mockReset()
    mockState.showWarning.mockReset()
    mockState.getEntity.mockReset()
    mockState.getValues.mockReset()
    mockState.updateValues.mockReset()
    mockState.retryFixedEntityMapping.mockReset()
    mockState.setMappingSyncPending.mockReset()
    mockState.syncCachedEntity.mockReset()
    mockState.focusCombobox.mockReset()
  })

  it('shows column availability errors outside the entity tabs', async () => {
    mockState.columnAvailabilityError = {
      message: 'Invalid unnest configuration for entity child.',
      tips: ['Enter var_name and value_name.'],
    }

    const wrapper = mountEntityFormDialog()
    await flushPromises()

    const alert = wrapper.find('[data-testid="column-availability-error"]')
    expect(alert.exists()).toBe(true)
    expect(alert.element.closest('[data-window-value]')).toBeNull()
    expect(alert.text()).toContain('Invalid unnest configuration for entity child.')
    expect(alert.text()).toContain('Enter var_name and value_name.')
    wrapper.unmount()
  })

  it('loads target options when create mode opens but not in edit mode', async () => {
    mockState.getTargetModelEntityOptions.mockResolvedValue({
      configured: true,
      entities: [createTargetModelEntityOption()],
    })

    const createWrapper = mountEntityFormDialog({ modelValue: false })
    await flushPromises()
    expect(mockState.getTargetModelEntityOptions).not.toHaveBeenCalled()

    await createWrapper.setProps({ modelValue: true })
    await flushPromises()

    expect(mockState.getTargetModelEntityOptions).toHaveBeenCalledTimes(1)
    expect(mockState.getTargetModelEntityOptions).toHaveBeenCalledWith('arbodat')
    expect(findAutocompleteByLabel(createWrapper, 'Start from target model')).toBeTruthy()
    createWrapper.unmount()

    const editWrapper = mountEntityFormDialog({ mode: 'edit', entity: sourceEntities[0] })
    await flushPromises()
    expect(mockState.getTargetModelEntityOptions).toHaveBeenCalledTimes(1)
    expect(findAutocompleteByLabel(editWrapper, 'Start from target model')).toBeUndefined()
  })

  it('hides the target picker when the model is unconfigured or has no missing entities', async () => {
    const unconfiguredWrapper = mountEntityFormDialog()
    await flushPromises()
    expect(findAutocompleteByLabel(unconfiguredWrapper, 'Start from target model')).toBeUndefined()
    unconfiguredWrapper.unmount()

    mockState.getTargetModelEntityOptions.mockResolvedValue({ configured: true, entities: [] })
    const emptyWrapper = mountEntityFormDialog()
    await flushPromises()
    expect(findAutocompleteByLabel(emptyWrapper, 'Start from target model')).toBeUndefined()
  })

  it('keeps manual creation usable when no target model is configured', async () => {
    const wrapper = mountEntityFormDialog()
    await flushPromises()

    expect(findAutocompleteByLabel(wrapper, 'Start from target model')).toBeUndefined()
    await setTextFieldValue(wrapper, 'Entity Name *', 'manual_entity')
    await setTextFieldValue(wrapper, 'Public ID *', 'manual_entity_id')

    const saveButton = wrapper.findAll('button').find((button) => button.text().trim() === 'Save')
    expect(saveButton).toBeTruthy()
    expect(saveButton!.element.disabled).toBe(false)
    await saveButton!.trigger('click')
    await flushPromises()

    expect(mockState.create).toHaveBeenCalledTimes(1)
    expect(mockState.create).toHaveBeenCalledWith({
      name: 'manual_entity',
      entity_data: expect.objectContaining({
        type: 'entity',
        public_id: 'manual_entity_id',
      }),
    })
  })

  it('shows a safe picker error and keeps manual creation usable when options fail to load', async () => {
    mockState.getTargetModelEntityOptions.mockRejectedValue(new Error('Parser details must not be shown'))
    const consoleError = vi.spyOn(console, 'error').mockImplementation(() => undefined)
    const wrapper = mountEntityFormDialog()
    await flushPromises()

    expect(wrapper.text()).toContain('Target-model entities could not be loaded.')
    expect(wrapper.text()).toContain('You can still create an entity manually.')
    expect(wrapper.text()).not.toContain('Parser details must not be shown')
    expect(findAutocompleteByLabel(wrapper, 'Start from target model')).toBeUndefined()

    await setTextFieldValue(wrapper, 'Entity Name *', 'manual_entity')
    await setTextFieldValue(wrapper, 'Public ID *', 'manual_entity_id')
    const saveButton = wrapper.findAll('button').find((button) => button.text().trim() === 'Save')
    expect(saveButton?.element.disabled).toBe(false)
    await saveButton!.trigger('click')
    await flushPromises()

    expect(mockState.create).toHaveBeenCalledTimes(1)
    expect(mockState.create).toHaveBeenCalledWith({
      name: 'manual_entity',
      entity_data: expect.objectContaining({
        type: 'entity',
        public_id: 'manual_entity_id',
      }),
    })
    consoleError.mockRestore()
  })

  it('prefills target identity, locks the name, and preserves values when the picker is cleared', async () => {
    mockState.getTargetModelEntityOptions.mockResolvedValue({
      configured: true,
      entities: [createTargetModelEntityOption()],
    })
    const wrapper = mountEntityFormDialog()
    await flushPromises()

    const picker = findAutocompleteByLabel(wrapper, 'Start from target model')
    expect(picker).toBeTruthy()
    expect(picker?.props('clearable')).toBe('')
    picker!.vm.$emit('update:modelValue', 'target_fact')
    await flushPromises()

    const nameField = findTextFieldByLabel(wrapper, 'Entity Name *')
    const publicIdField = findTextFieldByLabel(wrapper, 'Public ID *')
    expect(nameField?.props('modelValue')).toBe('target_fact')
    expect(nameField?.props('readonly')).toBe(true)
    expect(publicIdField?.props('modelValue')).toBe('target_fact_id')
    expect(mockState.create).not.toHaveBeenCalled()
    expect(mockState.update).not.toHaveBeenCalled()

    picker!.vm.$emit('update:modelValue', null)
    await flushPromises()

    expect(picker?.props('modelValue')).toBeNull()
    expect(nameField?.props('readonly')).toBe(false)
    expect(nameField?.props('modelValue')).toBe('target_fact')
    expect(publicIdField?.props('modelValue')).toBe('target_fact_id')
  })

  it('leaves a missing target public ID for the user to enter', async () => {
    mockState.getTargetModelEntityOptions.mockResolvedValue({
      configured: true,
      entities: [createTargetModelEntityOption({ name: 'unidentified_target', public_id: null })],
    })
    const wrapper = mountEntityFormDialog()
    await flushPromises()

    const picker = findAutocompleteByLabel(wrapper, 'Start from target model')
    picker!.vm.$emit('update:modelValue', 'unidentified_target')
    await flushPromises()

    const nameField = findTextFieldByLabel(wrapper, 'Entity Name *')
    const publicIdField = findTextFieldByLabel(wrapper, 'Public ID *')
    expect(nameField?.props('modelValue')).toBe('unidentified_target')
    expect(nameField?.props('readonly')).toBe(true)
    expect(publicIdField?.props('modelValue')).toBe('')

    await setTextFieldValue(wrapper, 'Public ID *', 'unidentified_target_id')
    picker!.vm.$emit('update:modelValue', null)
    await flushPromises()

    expect(nameField?.props('readonly')).toBe(false)
    expect(publicIdField?.props('modelValue')).toBe('unidentified_target_id')
  })

  it('confirms replacement of edited identity and preserves the current selection on cancellation', async () => {
    mockState.getTargetModelEntityOptions.mockResolvedValue({
      configured: true,
      entities: [
        createTargetModelEntityOption(),
        createTargetModelEntityOption({
          name: 'second_target',
          public_id: 'second_target_id',
        }),
      ],
    })
    const confirmSpy = vi.spyOn(window, 'confirm').mockReturnValue(false)
    const wrapper = mountEntityFormDialog()
    await flushPromises()

    const picker = findAutocompleteByLabel(wrapper, 'Start from target model')
    picker!.vm.$emit('update:modelValue', 'target_fact')
    await flushPromises()
    await setTextFieldValue(wrapper, 'Entity Name *', 'edited_name')
    await setTextFieldValue(wrapper, 'Public ID *', 'edited_public_id')

    picker!.vm.$emit('update:modelValue', 'second_target')
    await flushPromises()

    expect(confirmSpy).toHaveBeenCalledTimes(1)
    expect(picker?.props('modelValue')).toBe('target_fact')
    expect(findTextFieldByLabel(wrapper, 'Entity Name *')?.props('modelValue')).toBe('edited_name')
    expect(findTextFieldByLabel(wrapper, 'Public ID *')?.props('modelValue')).toBe('edited_public_id')

    confirmSpy.mockReturnValue(true)
    picker!.vm.$emit('update:modelValue', 'second_target')
    await flushPromises()

    expect(picker?.props('modelValue')).toBe('second_target')
    expect(findTextFieldByLabel(wrapper, 'Entity Name *')?.props('modelValue')).toBe('second_target')
    expect(findTextFieldByLabel(wrapper, 'Public ID *')?.props('modelValue')).toBe('second_target_id')
    expect(mockState.create).not.toHaveBeenCalled()
    expect(mockState.update).not.toHaveBeenCalled()
    confirmSpy.mockRestore()
  })

  it('requires an explicit source type for selected targets and saves through the create action', async () => {
    mockState.getTargetModelEntityOptions.mockResolvedValue({
      configured: true,
      entities: [createTargetModelEntityOption()],
    })
    const wrapper = mountEntityFormDialog()
    await flushPromises()

    const picker = findAutocompleteByLabel(wrapper, 'Start from target model')
    picker!.vm.$emit('update:modelValue', 'target_fact')
    await flushPromises()

    const typeSelect = findSelectByLabel(wrapper, 'Type *')
    const saveButton = wrapper.findAll('button').find((button) => button.text().trim() === 'Save')
    expect(typeSelect?.props('modelValue')).toBeNull()
    expect(wrapper.text()).toContain('The default entity value does not count as a selection.')
    expect(saveButton?.element.disabled).toBe(true)
    expect(mockState.create).not.toHaveBeenCalled()

    typeSelect!.vm.$emit('update:modelValue', 'entity')
    await flushPromises()
    expect(typeSelect?.props('modelValue')).toBe('entity')
    expect(saveButton?.element.disabled).toBe(false)

    await saveButton!.trigger('click')
    await flushPromises()

    expect(mockState.create).toHaveBeenCalledTimes(1)
    expect(mockState.create).toHaveBeenCalledWith({
      name: 'target_fact',
      entity_data: expect.objectContaining({
        type: 'entity',
        public_id: 'target_fact_id',
      }),
    })
    expect(mockState.update).not.toHaveBeenCalled()
  })

  it('shows target requirements as reference data without adding them to the create payload', async () => {
    mockState.getTargetModelEntityOptions.mockResolvedValue({
      configured: true,
      entities: [
        createTargetModelEntityOption({
          description: 'Target fact description',
          target_table: 'tbl_target_fact',
          required_columns: ['target_name'],
          required_links: [
            { path: ['parent'], missing_entities: ['parent'], required_when_has_new_rows: null },
            { path: ['bridge', 'destination'], missing_entities: ['bridge'], required_when_has_new_rows: null },
            {
              path: ['conditional_target'],
              missing_entities: ['conditional_target'],
              required_when_has_new_rows: 'source_entity',
            },
          ],
        }),
      ],
    })
    const wrapper = mountEntityFormDialog()
    await flushPromises()

    const picker = findAutocompleteByLabel(wrapper, 'Start from target model')
    picker!.vm.$emit('update:modelValue', 'target_fact')
    await flushPromises()

    const requirements = wrapper.find('[data-testid="target-model-requirements"]')
    const requirementText = requirements.text().replace(/\s+/g, ' ')
    expect(requirementText).toContain('Role: fact')
    expect(requirementText).toContain('Target fact description')
    expect(requirementText).toContain('tbl_target_fact')
    expect(requirementText).toContain('Required columns')
    expect(requirementText).toContain('target_name')
    expect(requirementText).toContain('Required links')
    expect(requirementText).toContain('Target: parent (not in project)')
    expect(requirementText).toContain('Path: bridge (not in project) → destination')
    expect(requirementText).toContain('Conditional')
    expect(requirementText).toContain('source_entity')
    expect(requirementText).toContain('one or more rows from source_entity for insertion')
    expect(mockState.create).not.toHaveBeenCalled()
    expect(mockState.update).not.toHaveBeenCalled()

    const columnsCombobox = wrapper
      .findAllComponents({ name: 'VCombobox' })
      .find((component) => component.props('label') === 'Columns')
    const keysCombobox = wrapper
      .findAllComponents({ name: 'VCombobox' })
      .find((component) => component.props('label') === 'Business Keys *')
    columnsCombobox!.vm.$emit('update:modelValue', ['source_name', 'source_key'])
    keysCombobox!.vm.$emit('update:modelValue', ['source_key'])
    findSelectByLabel(wrapper, 'Type *')!.vm.$emit('update:modelValue', 'entity')
    await flushPromises()

    const saveButton = wrapper.findAll('button').find((button) => button.text().trim() === 'Save')
    expect(saveButton?.element.disabled).toBe(false)
    await saveButton!.trigger('click')
    await flushPromises()

    expect(mockState.create).toHaveBeenCalledWith({
      name: 'target_fact',
      entity_data: expect.objectContaining({
        type: 'entity',
        columns: ['source_name', 'source_key'],
        keys: ['source_key'],
      }),
    })
    expect(mockState.create.mock.calls[0]?.[0].entity_data).not.toHaveProperty('foreign_keys')
    expect(mockState.update).not.toHaveBeenCalled()
  })

  it('refreshes target options when create mode reopens after a save', async () => {
    mockState.getTargetModelEntityOptions
      .mockResolvedValueOnce({
        configured: true,
        entities: [createTargetModelEntityOption()],
      })
      .mockResolvedValueOnce({
        configured: true,
        entities: [createTargetModelEntityOption({ name: 'remaining_target' })],
      })
    const wrapper = mountEntityFormDialog()
    await flushPromises()

    findAutocompleteByLabel(wrapper, 'Start from target model')!.vm.$emit('update:modelValue', 'target_fact')
    await flushPromises()
    findSelectByLabel(wrapper, 'Type *')!.vm.$emit('update:modelValue', 'entity')
    await flushPromises()

    const saveButton = wrapper.findAll('button').find((button) => button.text().trim() === 'Save')
    expect(saveButton?.element.disabled).toBe(false)
    await saveButton!.trigger('click')
    await flushPromises()
    expect(mockState.getTargetModelEntityOptions).toHaveBeenCalledTimes(1)
    expect(wrapper.emitted('saved')?.at(-1)).toEqual(['target_fact'])

    const savedEntity = createEntity('target_fact', {
      type: 'entity',
      public_id: 'target_fact_id',
      keys: ['source_key'],
      columns: ['source_key'],
    })
    await wrapper.setProps({ modelValue: false, mode: 'edit', entity: savedEntity })
    await flushPromises()
    await wrapper.setProps({ modelValue: true, mode: 'create', entity: undefined })
    await flushPromises()

    expect(mockState.getTargetModelEntityOptions).toHaveBeenCalledTimes(2)
    expect(findAutocompleteByLabel(wrapper, 'Start from target model')?.props('items')).toEqual([
      createTargetModelEntityOption({ name: 'remaining_target' }),
    ])
    expect(wrapper.text()).not.toContain('target_fact')
  })

  it('limits selected classifiers to explicit fixed or sql types', async () => {
    mockState.getTargetModelEntityOptions.mockResolvedValue({
      configured: true,
      entities: [createTargetModelEntityOption({ name: 'target_classifier', role: 'classifier' })],
    })
    const wrapper = mountEntityFormDialog()
    await flushPromises()

    const picker = findAutocompleteByLabel(wrapper, 'Start from target model')
    picker!.vm.$emit('update:modelValue', 'target_classifier')
    await flushPromises()

    const typeSelect = findSelectByLabel(wrapper, 'Type *')
    const availableTypes = (typeSelect?.props('items') as Array<{ value: string }>).map(({ value }) => value)
    expect(availableTypes).toEqual(['fixed', 'sql'])
    expect(wrapper.text()).toContain('Classifiers must use fixed values or an sql query.')

    typeSelect!.vm.$emit('update:modelValue', 'entity')
    await flushPromises()
    expect(typeSelect?.props('modelValue')).toBeNull()
    expect(wrapper.findAll('button').find((button) => button.text().trim() === 'Save')?.element.disabled).toBe(true)

    typeSelect!.vm.$emit('update:modelValue', 'sql')
    await flushPromises()
    expect(typeSelect?.props('modelValue')).toBe('sql')

    typeSelect!.vm.$emit('update:modelValue', 'fixed')
    await flushPromises()
    expect(typeSelect?.props('modelValue')).toBe('fixed')
    const saveButton = wrapper.findAll('button').find((button) => button.text().trim() === 'Save')
    expect(saveButton?.element.disabled).toBe(false)
    await saveButton!.trigger('click')
    await flushPromises()

    expect(mockState.create).toHaveBeenCalledWith({
      name: 'target_classifier',
      entity_data: expect.objectContaining({
        type: 'fixed',
        public_id: 'target_fact_id',
      }),
    })
    expect(mockState.update).not.toHaveBeenCalled()
  })

  it('keeps the editor below the app bar and within a short viewport', async () => {
    const originalWidth = window.innerWidth
    const originalHeight = window.innerHeight
    Object.defineProperty(window, 'innerWidth', { configurable: true, value: 1440 })
    Object.defineProperty(window, 'innerHeight', { configurable: true, value: 650 })

    const wrapper = mountEntityFormDialog()

    try {
      await nextTick()

      const dialog = wrapper.find('.v-dialog-stub')
      expect(dialog.attributes('data-location')).toBe('top')
      expect(dialog.attributes('data-offset')).toBe('56')
      expect(dialog.attributes('data-height')).toBe('578px')
    } finally {
      wrapper.unmount()
      Object.defineProperty(window, 'innerWidth', { configurable: true, value: originalWidth })
      Object.defineProperty(window, 'innerHeight', { configurable: true, value: originalHeight })
    }
  })

  it('loads persisted replacements into the ReplacementsEditor when the edit dialog opens', async () => {
    const entityWithReplacements = createEntity('locations', {
      type: 'entity',
      public_id: 'location_id',
      keys: ['location_name'],
      columns: ['socken', 'landskap'],
      replacements: {
        landskap: [{ map: { Bo: 'Bohuslan', Vg: 'Vastergotland' } }],
      },
    })

    const wrapper = mountEntityFormDialog({ mode: 'edit', entity: entityWithReplacements })
    await flushPromises()
    await nextTick()

    const replacementsEditor = wrapper.findComponent({ name: 'ReplacementsEditor' })
    expect(replacementsEditor.props('modelValue')).toEqual({
      landskap: [{ map: { Bo: 'Bohuslan', Vg: 'Vastergotland' } }],
    })
  })

  it('shows the branches tab when type changes to merged, enables it in create mode, and hides append', async () => {
    const wrapper = mountEntityFormDialog()

    expect(findTabByValue(wrapper, 'branches')).toBeUndefined()
    expect(findTabByValue(wrapper, 'append')).toBeTruthy()

    const typeSelect = findSelectByLabel(wrapper, 'Type *')
    expect(typeSelect).toBeTruthy()

    typeSelect!.vm.$emit('update:modelValue', 'merged')
    await flushPromises()
    await nextTick()

    const branchesTab = findTabByValue(wrapper, 'branches')
    expect(branchesTab).toBeTruthy()
    expect(branchesTab?.props('disabled')).toBe(false)
    expect(findTabByValue(wrapper, 'append')).toBeUndefined()
    expect(wrapper.text()).toContain('Merged entity configuration')
    expect(wrapper.text()).toContain('Use the Branches tab as the primary configuration surface')
  })

  it('renders the branches tab enabled for an existing merged entity in edit mode', async () => {
    const wrapper = mountEntityFormDialog({
      mode: 'edit',
      entity: mergedEntity,
    })

    await flushPromises()
    await nextTick()

    const branchesTab = findTabByValue(wrapper, 'branches')
    expect(branchesTab).toBeTruthy()
    expect(branchesTab?.props('disabled')).toBe(false)
  })

  it('enables the source field when switching an existing merged entity to the derived entity type', async () => {
    const wrapper = mountEntityFormDialog({ mode: 'edit', entity: mergedEntity })
    await flushPromises()
    await nextTick()

    const findSourceField = () =>
      wrapper
        .findAllComponents({ name: 'VAutocomplete' })
        .find((component) => component.props('label') === 'Source Entity')

    // A merged entity has no top-level source field.
    expect(findSourceField()).toBeUndefined()

    const typeSelect = findSelectByLabel(wrapper, 'Type *')
    expect(typeSelect).toBeTruthy()
    typeSelect!.vm.$emit('update:modelValue', 'entity')
    await flushPromises()
    await nextTick()

    const sourceField = findSourceField()
    expect(sourceField).toBeTruthy()
    expect(sourceField?.props('disabled')).not.toBe(true)
  })

  it('keeps the source field locked for an already-derived entity in edit mode', async () => {
    const wrapper = mountEntityFormDialog({ mode: 'edit', entity: sourceEntities[0]! })
    await flushPromises()
    await nextTick()

    const sourceField = wrapper
      .findAllComponents({ name: 'VAutocomplete' })
      .find((component) => component.props('label') === 'Source Entity')

    expect(sourceField).toBeTruthy()
    expect(sourceField?.props('disabled')).toBe(true)
  })

  it('focuses the entity name field when the create dialog opens', async () => {
    const wrapper = mountEntityFormDialog({ modelValue: false, mode: 'create' })
    await flushPromises()

    const nameField = wrapper
      .findAllComponents({ name: 'VTextField' })
      .find((component) => component.props('label') === 'Entity Name *')
    expect(nameField).toBeTruthy()

    const focusSpy = vi.spyOn(nameField!.find('input').element as HTMLInputElement, 'focus')

    await wrapper.setProps({ modelValue: true })
    await flushPromises()
    await nextTick()

    expect(focusSpy).toHaveBeenCalled()
  })

  it('does not move focus to the entity name field when the edit dialog opens', async () => {
    const wrapper = mountEntityFormDialog({ modelValue: false, mode: 'edit', entity: sourceEntities[0]! })
    await flushPromises()

    const nameField = wrapper
      .findAllComponents({ name: 'VTextField' })
      .find((component) => component.props('label') === 'Entity Name *')
    expect(nameField).toBeTruthy()

    const focusSpy = vi.spyOn(nameField!.find('input').element as HTMLInputElement, 'focus')

    await wrapper.setProps({ modelValue: true })
    await flushPromises()
    await nextTick()

    expect(focusSpy).not.toHaveBeenCalled()
  })

  it('maps operation-specific candidates and saves values absent from suggestions', async () => {
    mockState.update.mockResolvedValue({ warnings: [] })
    mockState.columnAvailability = {
      columns: ['server_column'],
      business_keys: ['server_key'],
      replacements: ['replacement_column'],
      drop_duplicates: ['dedupe_column'],
      drop_empty_rows: ['empty_check_column'],
      extra_columns: { sources: ['extra_source_column'] },
      filters: { extract: ['filter_column'] },
      foreign_keys: [
        {
          index: 0,
          entity: 'abundance_source',
          local_keys_before_unnest: ['child_key'],
          local_keys_after_unnest: ['measurement_type'],
          remote_keys: ['sample_name', 'system_id'],
          extra_column_sources: ['source_value'],
        },
      ],
      unnest: { id_vars: ['id_candidate'], value_vars: ['value_candidate'] },
    }
    const wrapper = mountEntityFormDialog({
      mode: 'edit',
      entity: mergedEntity,
    })

    await flushPromises()
    await nextTick()

    const columnsCombobox = wrapper
      .findAllComponents({ name: 'VCombobox' })
      .find((component) => component.props('label') === 'Columns')
    const keysCombobox = wrapper
      .findAllComponents({ name: 'VCombobox' })
      .find((component) => component.props('label') === 'Business Keys *')
    const dedupeCombobox = wrapper
      .findAllComponents({ name: 'VCombobox' })
      .find((component) => component.props('label') === 'Deduplication Columns')
    const emptyRowsCombobox = wrapper
      .findAllComponents({ name: 'VCombobox' })
      .find((component) => component.props('label') === 'Columns to Check for Empty Values')
    const unnestEditor = wrapper.findComponent({ name: 'UnnestEditor' })
    const extraColumnsEditor = wrapper.findComponent({ name: 'ExtraColumnsEditor' })
    const replacementsEditor = wrapper.findComponent({ name: 'ReplacementsEditor' })

    expect(columnsCombobox).toBeTruthy()
    expect(columnsCombobox?.props('items')).toEqual(['server_column'])
    expect(keysCombobox?.props('items')).toEqual(['server_key'])
    expect(dedupeCombobox?.props('items')).toEqual(['dedupe_column'])
    expect(emptyRowsCombobox?.props('items')).toEqual(['empty_check_column'])
    expect(unnestEditor.props('idVarColumns')).toEqual(['id_candidate'])
    expect(unnestEditor.props('valueVarColumns')).toEqual(['value_candidate'])
    expect(extraColumnsEditor.props('availableColumns')).toEqual(['extra_source_column'])
    expect(replacementsEditor.props('availableColumns')).toEqual(['replacement_column'])
    expect(wrapper.text()).toContain('Available post-merge: columns')

    const foreignKeyEditor = wrapper.findComponent({ name: 'ForeignKeyEditor' })
    expect(foreignKeyEditor.props('columnCandidates')).toEqual(mockState.columnAvailability.foreign_keys)
    foreignKeyEditor.vm.$emit('update:modelValue', [
      { entity: 'abundance_source', local_keys: ['sample_name'], remote_keys: ['sample_name'] },
    ])
    columnsCombobox!.vm.$emit('update:modelValue', ['unlisted_column'])
    await flushPromises()
    await nextTick()

    const latestRequest = mockState.refreshColumnAvailability.mock.calls.at(-1)
    expect(latestRequest?.[2].entity_draft.foreign_keys).toEqual([
      expect.objectContaining({ entity: 'abundance_source' }),
    ])
    expect(latestRequest?.[2].entity_draft.columns).toEqual(['unlisted_column'])
    expect(columnsCombobox?.props('modelValue')).toEqual(['unlisted_column'])

    const saveButton = wrapper.findAll('button').find((button) => button.text().trim() === 'Save')
    expect(saveButton?.element.disabled).toBe(false)
    await saveButton!.trigger('click')
    await flushPromises()

    expect(mockState.update).toHaveBeenCalledWith(
      'analysis_entity',
      expect.objectContaining({
        entity_data: expect.objectContaining({ columns: ['unlisted_column'] }),
      })
    )
  })

  it('adds active completed-cache references after field-specific candidates and excludes fixed columns', async () => {
    const references = ['@value: entities.site.keys', '@value: entities.site.columns']
    mockState.referenceEntities = [
      createEntity('site', { keys: ['site_id'], columns: ['site_id', 'site_name'] }),
      createEntity('broken', { keys: ['broken_id', ['nested']] }),
    ]
    mockState.columnAvailability = {
      columns: ['ordinary_column'],
      business_keys: ['ordinary_key'],
      replacements: [],
      drop_duplicates: ['ordinary_deduplication'],
      drop_empty_rows: ['ordinary_empty_check'],
      extra_columns: { sources: [] },
      filters: { extract: [] },
      foreign_keys: [],
      unnest: { id_vars: ['ordinary_id'], value_vars: ['ordinary_value'] },
    }

    const entity = createEntity('sample', {
      type: 'entity',
      public_id: 'sample_id',
      keys: ['@value: entities.site.keys'],
      columns: ['@value: entities.site.columns'],
      foreign_keys: [{ entity: 'site', local_keys: [], remote_keys: [], how: 'left' }],
      unnest: { id_vars: [], value_vars: [], var_name: 'variable', value_name: 'value' },
      drop_duplicates: ['@value: entities.site.keys'],
      drop_empty_rows: ['@value: entities.site.columns'],
    })
    const wrapper = mountEntityFormDialog({ mode: 'edit', entity })
    await flushPromises()

    const comboboxItems = (label: string) =>
      wrapper
        .findAllComponents({ name: 'VCombobox' })
        .find((component) => component.props('label') === label)
        ?.props('items')
    expect(comboboxItems('Business Keys *')).toEqual(['ordinary_key', ...references])
    expect(comboboxItems('Columns')).toEqual(['ordinary_column', ...references])
    expect(comboboxItems('Deduplication Columns')).toEqual(['ordinary_deduplication', ...references])
    expect(comboboxItems('Columns to Check for Empty Values')).toEqual(['ordinary_empty_check', ...references])

    const foreignKeyEditor = wrapper.findComponent({ name: 'ForeignKeyEditor' })
    expect(foreignKeyEditor.props('referenceSuggestions')).toEqual(references)
    expect(foreignKeyEditor.props('referenceEntities')).toBe(mockState.referenceEntities)
    const unnestEditor = wrapper.findComponent({ name: 'UnnestEditor' })
    expect(unnestEditor.props('idVarColumns')).toEqual(['ordinary_id'])
    expect(unnestEditor.props('valueVarColumns')).toEqual(['ordinary_value'])
    expect(unnestEditor.props('referenceSuggestions')).toEqual(references)
    expect(unnestEditor.props('referenceEntities')).toBe(mockState.referenceEntities)
    expect(wrapper.findAllComponents({ name: 'ValueReferenceChip' })).toHaveLength(4)
    wrapper.unmount()

    mockState.referenceEntities = null
    const pendingWrapper = mountEntityFormDialog({ mode: 'edit', entity })
    await flushPromises()
    expect(findComboboxItemsByLabel(pendingWrapper, 'Business Keys *')).toEqual(['ordinary_key'])
    expect(pendingWrapper.findComponent({ name: 'ForeignKeyEditor' }).props('referenceSuggestions')).toEqual([])
    pendingWrapper.unmount()

    mockState.referenceEntities = [
      createEntity('site', { keys: ['site_id'], columns: ['site_id', 'site_name'] }),
      createEntity('broken', { keys: ['broken_id', ['nested']] }),
    ]
    mockState.currentProjectName = 'another-project'
    const mismatchedWrapper = mountEntityFormDialog({ mode: 'edit', entity })
    await flushPromises()
    expect(findComboboxItemsByLabel(mismatchedWrapper, 'Business Keys *')).toEqual(['ordinary_key'])
    expect(mismatchedWrapper.findComponent({ name: 'ForeignKeyEditor' }).props('referenceSuggestions')).toEqual([])
    mismatchedWrapper.unmount()

    mockState.currentProjectName = 'arbodat'
    mockState.referenceEntities = []
    const emptyWrapper = mountEntityFormDialog({ mode: 'edit', entity })
    await flushPromises()
    expect(findComboboxItemsByLabel(emptyWrapper, 'Business Keys *')).toEqual(['ordinary_key'])
    emptyWrapper.unmount()

    mockState.referenceEntities = [createEntity('site', { keys: ['site_id'], columns: ['site_name'] })]
    const fixedWrapper = mountEntityFormDialog({ mode: 'edit', entity: fixedEntity })
    await flushPromises()
    expect(findComboboxItemsByLabel(fixedWrapper, 'Columns')).toEqual(['ordinary_column'])
    expect(fixedWrapper.findAllComponents({ name: 'ValueReferenceChip' })).toHaveLength(0)
    fixedWrapper.unmount()
  })

  it('keeps an unavailable preview read-only and allows unrelated edits to save', async () => {
    mockState.update.mockResolvedValue({ warnings: [] })
    mockState.referenceEntities = [createEntity('site', { keys: ['site_id'] })]
    const entity = createEntity('preview_entity', {
      type: 'entity',
      public_id: 'preview_entity_id',
      keys: '@value: entities.missing.keys',
      columns: ['preview_entity_id'],
    })
    const previewChipStubs = {
      ...childStubs,
      ValueReferenceChip: false,
    }
    const wrapper = mountEntityFormDialog({ mode: 'edit', entity }, previewChipStubs)
    await flushPromises()
    await nextTick()

    await wrapper.get('button[aria-label="Preview value reference"]').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('Preview unavailable')
    expect(wrapper.text()).toContain('@value: entities.missing.keys')

    const columnsCombobox = wrapper
      .findAllComponents({ name: 'VCombobox' })
      .find((component) => component.props('label') === 'Columns')!
    columnsCombobox.vm.$emit('update:modelValue', ['preview_entity_id', 'unrelated_column'])
    await flushPromises()
    await nextTick()

    const yamlEditor = wrapper.findComponent({ name: 'YamlEditor' })
    expect((loadYaml(yamlEditor.props('modelValue') as string) as Record<string, any>).keys).toBe(
      '@value: entities.missing.keys'
    )
    expect(wrapper.findAll('button').find((button) => button.text().trim() === 'Save')?.element.disabled).toBe(false)
    expect(mockState.showError).not.toHaveBeenCalled()

    await wrapper
      .findAll('button')
      .find((button) => button.text().trim() === 'Save')!
      .trigger('click')
    await flushPromises()

    expect(mockState.update).toHaveBeenCalledWith(
      'preview_entity',
      expect.objectContaining({
        entity_data: expect.objectContaining({
          keys: '@value: entities.missing.keys',
          columns: ['preview_entity_id', 'unrelated_column'],
        }),
      })
    )
  })

  it('preserves unchanged reference field shapes through form edits and invalid YAML', async () => {
    mockState.update.mockResolvedValue({ warnings: [] })
    const rawDropEmptyRows = ['@value: entities.site.columns', "@value: entities.site.keys + ['other']"]
    const rawUnnest = {
      id_vars: '@value: entities.site.keys',
      value_vars: ['sample_id', '@value: entities.site.columns'],
      var_name: 'variable',
      value_name: 'value',
    }
    const entity = createEntity('round_trip_entity', {
      type: 'entity',
      public_id: 'round_trip_id',
      keys: '@value: entities.site.keys',
      columns: ['@value: entities.site.columns'],
      foreign_keys: [
        {
          entity: 'site',
          local_keys: '@value: entities.site.keys',
          remote_keys: ['@value: entities.site.keys'],
          how: 'left',
        },
        {
          entity: 'other',
          local_keys: ['local_id'],
          remote_keys: "@value: entities.other.keys + ['other_id']",
          how: 'inner',
        },
      ],
      unnest: rawUnnest,
      drop_duplicates: '@value: entities.site.keys',
      drop_empty_rows: rawDropEmptyRows,
    })
    const wrapper = mountEntityFormDialog({ mode: 'edit', entity })

    await flushPromises()
    await nextTick()

    const initialYaml = loadYaml(wrapper.findComponent({ name: 'YamlEditor' }).props('modelValue') as string) as Record<
      string,
      any
    >
    expect(initialYaml.keys).toBe('@value: entities.site.keys')
    expect(initialYaml.columns).toEqual(['@value: entities.site.columns'])
    expect(initialYaml.foreign_keys[0].local_keys).toBe('@value: entities.site.keys')
    expect(initialYaml.foreign_keys[1].remote_keys).toBe("@value: entities.other.keys + ['other_id']")
    expect(initialYaml.unnest).toEqual(rawUnnest)
    expect(initialYaml.drop_duplicates).toBe('@value: entities.site.keys')
    expect(initialYaml.drop_empty_rows).toEqual(rawDropEmptyRows)

    const foreignKeyEditor = wrapper.findComponent({ name: 'ForeignKeyEditor' })
    const foreignKeys = foreignKeyEditor.props('modelValue') as Array<Record<string, unknown>>
    expect(foreignKeys[0]?.local_keys).toEqual(['@value: entities.site.keys'])
    expect(foreignKeys[0]?.remote_keys).toEqual(['@value: entities.site.keys'])
    expect(foreignKeys[1]?.local_keys).toEqual(['local_id'])
    expect(foreignKeys[1]?.remote_keys).toEqual(["@value: entities.other.keys + ['other_id']"])

    const unnestEditor = wrapper.findComponent({ name: 'UnnestEditor' })
    expect(unnestEditor.props('modelValue')).toEqual({
      ...rawUnnest,
      id_vars: ['@value: entities.site.keys'],
    })
    foreignKeyEditor.vm.$emit('update:modelValue', foreignKeys)
    unnestEditor.vm.$emit('update:modelValue', unnestEditor.props('modelValue'))

    const yamlEditor = wrapper.findComponent({ name: 'YamlEditor' })
    yamlEditor.vm.$emit('update:modelValue', 'name: [broken')
    yamlEditor.vm.$emit('change', 'name: [broken')
    yamlEditor.vm.$emit('validate', false, 'Invalid YAML')
    await flushPromises()

    await setTextFieldValue(wrapper, 'Public ID *', 'round_trip_public_id')
    const saveButton = wrapper.findAll('button').find((button) => button.text().trim() === 'Save')
    expect(saveButton?.element.disabled).toBe(false)
    await saveButton!.trigger('click')
    await flushPromises()

    expect(mockState.update).toHaveBeenCalledWith(
      'round_trip_entity',
      expect.objectContaining({
        entity_data: expect.objectContaining({
          public_id: 'round_trip_public_id',
          keys: '@value: entities.site.keys',
          columns: ['@value: entities.site.columns'],
          foreign_keys: [
            expect.objectContaining({
              local_keys: '@value: entities.site.keys',
              remote_keys: ['@value: entities.site.keys'],
            }),
            expect.objectContaining({
              local_keys: ['local_id'],
              remote_keys: "@value: entities.other.keys + ['other_id']",
            }),
          ],
          unnest: rawUnnest,
          drop_duplicates: '@value: entities.site.keys',
          drop_empty_rows: rawDropEmptyRows,
        }),
      })
    )
  })

  it('round-trips a mixed foreign_key_value_sources map through YAML output, save, and reload', async () => {
    mockState.update.mockResolvedValue({ warnings: [] })
    const wrapper = mountEntityFormDialog({ mode: 'edit', entity: createLocationEntity(mixedValueSources) })

    await flushPromises()
    await nextTick()

    const initialYaml = loadYaml(wrapper.findComponent({ name: 'YamlEditor' }).props('modelValue') as string) as Record<
      string,
      any
    >
    expect(initialYaml.foreign_key_value_sources).toEqual(mixedValueSources)

    await setTextFieldValue(wrapper, 'Public ID *', 'location_alt_id')
    const saveButton = wrapper.findAll('button').find((button) => button.text().trim() === 'Save')
    expect(saveButton?.element.disabled).toBe(false)
    await saveButton!.trigger('click')
    await flushPromises()

    expect(mockState.update).toHaveBeenCalledWith(
      'location',
      expect.objectContaining({
        entity_data: expect.objectContaining({ foreign_key_value_sources: mixedValueSources }),
      })
    )

    const savedPayload = mockState.update.mock.calls.at(-1)?.[1] as { entity_data: Record<string, unknown> }
    expect(savedPayload.entity_data.foreign_keys).toEqual(locationForeignKeys)
    expect(savedPayload.entity_data.depends_on).toEqual(locationDependsOn)

    const reloadedWrapper = mountEntityFormDialog({
      mode: 'edit',
      entity: createEntity('location', savedPayload.entity_data),
    })
    await flushPromises()
    await nextTick()

    const reloadedYaml = loadYaml(
      reloadedWrapper.findComponent({ name: 'YamlEditor' }).props('modelValue') as string
    ) as Record<string, any>
    expect(reloadedYaml.foreign_key_value_sources).toEqual(mixedValueSources)
  })

  it.each([
    { label: 'false', trimStrings: false },
    { label: 'true', trimStrings: true },
    { label: 'omitted', trimStrings: undefined },
  ])('preserves trim_strings when it is $label through a YAML tab switch, save and reload', async ({ trimStrings }) => {
    mockState.update.mockResolvedValue({ warnings: [] })
    const entityData = {
      type: 'entity',
      public_id: 'location_id',
      keys: ['location_name'],
      columns: ['location_name'],
      ...(trimStrings === undefined ? {} : { trim_strings: trimStrings }),
    }
    const wrapper = mountEntityFormDialog({ mode: 'edit', entity: createEntity('location', entityData) })

    await flushPromises()
    await nextTick()
    await setTextFieldValue(wrapper, 'Public ID *', 'location_alt_id')
    await wrapper.get('button[data-tab-value="yaml"]').trigger('click')
    await flushPromises()
    await wrapper.get('button[data-tab-value="basic"]').trigger('click')
    await flushPromises()

    const saveButton = wrapper.findAll('button').find((button) => button.text().trim() === 'Save')
    expect(saveButton?.element.disabled).toBe(false)
    await saveButton!.trigger('click')
    await flushPromises()

    const savedPayload = mockState.update.mock.calls.at(-1)?.[1] as { entity_data: Record<string, unknown> }
    if (trimStrings === undefined) {
      expect(savedPayload.entity_data).not.toHaveProperty('trim_strings')
    } else {
      expect(savedPayload.entity_data.trim_strings).toBe(trimStrings)
    }

    const reloadedWrapper = mountEntityFormDialog({
      mode: 'edit',
      entity: createEntity('location', savedPayload.entity_data),
    })
    await flushPromises()
    await nextTick()
    const reloadedYaml = loadYaml(
      reloadedWrapper.findComponent({ name: 'YamlEditor' }).props('modelValue') as string
    ) as Record<string, unknown>
    if (trimStrings === undefined) {
      expect(reloadedYaml).not.toHaveProperty('trim_strings')
    } else {
      expect(reloadedYaml.trim_strings).toBe(trimStrings)
    }
  })

  it('keeps a YAML-authored value-source map when the YAML tab is invalid', async () => {
    mockState.update.mockResolvedValue({ warnings: [] })
    const wrapper = mountEntityFormDialog({
      mode: 'edit',
      entity: createLocationEntity({ location_type: 'public_id', method: 'system_id' }),
      initialTab: 'yaml',
    })

    await flushPromises()
    await nextTick()

    const yamlEditor = wrapper.findComponent({ name: 'YamlEditor' })
    const editedYaml = [
      'name: location',
      'type: entity',
      'system_id: system_id',
      'public_id: location_id',
      'keys:',
      '  - location_name',
      'columns:',
      '  - location_name',
      'foreign_keys:',
      '  - entity: method',
      '    local_keys:',
      '      - method_id',
      '    remote_keys:',
      '      - method_id',
      'depends_on:',
      '  - method',
      'foreign_key_value_sources:',
      '  location_type: public_id',
      '  method: system_id',
      '  stale_target: public_id',
    ].join('\n')
    yamlEditor.vm.$emit('update:modelValue', editedYaml)
    yamlEditor.vm.$emit('change', editedYaml)
    yamlEditor.vm.$emit('validate', true)
    await flushPromises()

    const saveButtonAfterMapEdit = wrapper.findAll('button').find((button) => button.text().trim() === 'Save')
    expect(saveButtonAfterMapEdit?.element.disabled).toBe(false)

    yamlEditor.vm.$emit('update:modelValue', 'name: [broken')
    yamlEditor.vm.$emit('change', 'name: [broken')
    yamlEditor.vm.$emit('validate', false, 'Invalid YAML')
    await flushPromises()

    await setTextFieldValue(wrapper, 'Public ID *', 'location_alt_id')
    const saveButton = wrapper.findAll('button').find((button) => button.text().trim() === 'Save')
    expect(saveButton?.element.disabled).toBe(false)
    await saveButton!.trigger('click')
    await flushPromises()

    const updatePayload = mockState.update.mock.calls.at(-1)?.[1] as { entity_data: Record<string, unknown> }
    expect(updatePayload.entity_data.foreign_key_value_sources).toEqual(mixedValueSources)
  })

  it('omits foreign_key_value_sources from payloads when the entity has none', async () => {
    const createWrapper = mountEntityFormDialog()
    await flushPromises()

    await setTextFieldValue(createWrapper, 'Entity Name *', 'manual_entity')
    await setTextFieldValue(createWrapper, 'Public ID *', 'manual_entity_id')
    const createSaveButton = createWrapper.findAll('button').find((button) => button.text().trim() === 'Save')
    expect(createSaveButton?.element.disabled).toBe(false)
    await createSaveButton!.trigger('click')
    await flushPromises()

    expect(mockState.create).toHaveBeenCalledTimes(1)
    const createPayload = mockState.create.mock.calls.at(-1)?.[0] as { entity_data: Record<string, unknown> }
    expect(createPayload.entity_data).not.toHaveProperty('foreign_key_value_sources')

    mockState.update.mockResolvedValue({ warnings: [] })
    const editWrapper = mountEntityFormDialog({ mode: 'edit', entity: sourceEntities[0] })
    await flushPromises()
    await nextTick()

    await setTextFieldValue(editWrapper, 'Public ID *', 'abundance_alt_id')
    const editSaveButton = editWrapper.findAll('button').find((button) => button.text().trim() === 'Save')
    expect(editSaveButton?.element.disabled).toBe(false)
    await editSaveButton!.trigger('click')
    await flushPromises()

    const updatePayload = mockState.update.mock.calls.at(-1)?.[1] as { entity_data: Record<string, unknown> }
    expect(updatePayload.entity_data).not.toHaveProperty('foreign_key_value_sources')
    expect(updatePayload.entity_data).not.toHaveProperty('foreign_keys')
  })

  it('renders direct target IDs for a resolved target model and labels each relationship', async () => {
    mockState.getTargetModelDirectForeignKeys.mockResolvedValue({
      state: 'resolved',
      relationships: directFkRelationships,
    })

    const wrapper = mountEntityFormDialog({ mode: 'edit', entity: createLocationEntity(mixedValueSources) })
    await flushPromises()
    await waitForDirectForeignKeys(wrapper)

    const select = findSelectByLabel(wrapper, 'Direct target IDs')
    expect(select).toBeTruthy()

    const items = select!.props('items') as Array<{ title: string; value: string; props: Record<string, unknown> }>
    expect(items.map((item) => item.title)).toEqual([
      'location_type (location_type_id)',
      'method (method_id)',
      'weather_type (weather_type_id)',
    ])

    const methodItem = items.find((item) => item.value === 'method')
    expect(methodItem?.props.disabled).toBe(true)
    expect(String(methodItem?.props.subtitle)).toContain('project Foreign Key')

    expect(items.find((item) => item.value === 'location_type')?.props.disabled).toBeUndefined()
    expect(items.find((item) => item.value === 'weather_type')?.props.disabled).toBeUndefined()
  })

  it.each([
    ['the project has no target model', { state: 'not_configured', relationships: [] }],
    ['the target model declares no direct foreign key', { state: 'resolved', relationships: [] }],
  ])('hides direct target IDs when %s', async (_reason, response) => {
    mockState.getTargetModelDirectForeignKeys.mockResolvedValue(response)

    const wrapper = mountEntityFormDialog({ mode: 'edit', entity: createLocationEntity() })
    await flushPromises()
    await waitForDirectForeignKeys(wrapper)

    expect(Boolean(findSelectByLabel(wrapper, 'Direct target IDs'))).toBe(false)
    expect(wrapper.find('[data-testid="direct-target-ids"]').exists()).toBe(false)
  })

  it('still lists stored value sources when there is no direct foreign key to choose', async () => {
    mockState.getTargetModelDirectForeignKeys.mockResolvedValue({ state: 'not_configured', relationships: [] })

    const wrapper = mountEntityFormDialog({ mode: 'edit', entity: createLocationEntity(mixedValueSources) })
    await flushPromises()
    await waitForDirectForeignKeys(wrapper)

    expect(Boolean(findSelectByLabel(wrapper, 'Direct target IDs'))).toBe(false)
    const preserved = wrapper.find('[data-testid="direct-target-ids-preserved"]')
    expect(preserved.exists()).toBe(true)
    expect(preserved.text()).toContain('location_type')
    expect(preserved.text()).toContain('stale_target')
  })

  it('shows an error when the target model cannot be resolved or the request fails', async () => {
    mockState.getTargetModelDirectForeignKeys.mockResolvedValue({ state: 'unresolvable', relationships: [] })

    const unresolvableWrapper = mountEntityFormDialog({ mode: 'edit', entity: createLocationEntity() })
    await flushPromises()
    await waitForDirectForeignKeys(unresolvableWrapper)

    expect(unresolvableWrapper.text()).toContain('The project target model could not be resolved.')
    expect(findSelectByLabel(unresolvableWrapper, 'Direct target IDs')).toBeUndefined()
    unresolvableWrapper.unmount()

    mockState.getTargetModelDirectForeignKeys.mockReset()
    mockState.getTargetModelDirectForeignKeys.mockRejectedValue(new Error('boom'))

    const failingWrapper = mountEntityFormDialog({ mode: 'edit', entity: createLocationEntity() })
    await flushPromises()
    await waitForDirectForeignKeys(failingWrapper)

    expect(failingWrapper.text()).toContain('Direct target IDs could not be loaded.')
  })

  it('selects and clears only the requested public_id entry', async () => {
    mockState.update.mockResolvedValue({ warnings: [] })
    mockState.getTargetModelDirectForeignKeys.mockResolvedValue({
      state: 'resolved',
      relationships: directFkRelationships,
    })

    const wrapper = mountEntityFormDialog({ mode: 'edit', entity: createLocationEntity(mixedValueSources) })
    await flushPromises()
    await waitForDirectForeignKeys(wrapper)

    const select = findSelectByLabel(wrapper, 'Direct target IDs')
    expect(select).toBeTruthy()

    select!.vm.$emit('update:modelValue', ['location_type', 'weather_type'])
    await nextTick()
    expect(select!.props('modelValue')).toEqual(['location_type', 'weather_type'])

    select!.vm.$emit('update:modelValue', ['weather_type'])
    await nextTick()
    expect(select!.props('modelValue')).toEqual(['weather_type'])

    await setTextFieldValue(wrapper, 'Public ID *', 'location_alt_id')
    const saveButton = wrapper.findAll('button').find((button) => button.text().trim() === 'Save')
    expect(saveButton?.element.disabled).toBe(false)
    await saveButton!.trigger('click')
    await flushPromises()

    const savedPayload = mockState.update.mock.calls.at(-1)?.[1] as { entity_data: Record<string, unknown> }
    expect(savedPayload.entity_data.foreign_key_value_sources).toEqual({
      method: 'system_id',
      stale_target: 'public_id',
      weather_type: 'public_id',
    })
    expect(savedPayload.entity_data.foreign_keys).toEqual(locationForeignKeys)
    expect(savedPayload.entity_data.depends_on).toEqual(locationDependsOn)
  })

  it('keeps only eligible public_id entries selected and preserves the rest', async () => {
    mockState.update.mockResolvedValue({ warnings: [] })
    mockState.getTargetModelDirectForeignKeys.mockResolvedValue({
      state: 'resolved',
      relationships: directFkRelationships,
    })

    const wrapper = mountEntityFormDialog({
      mode: 'edit',
      entity: createLocationEntity({ method: 'system_id', stale_target: 'public_id' }),
    })
    await flushPromises()
    await waitForDirectForeignKeys(wrapper)

    const select = findSelectByLabel(wrapper, 'Direct target IDs')
    expect(select!.props('modelValue')).toEqual([])

    const text = wrapper.text()
    expect(text).toContain('method')
    expect(text).toContain('stale_target')
    expect(text).toContain('Uses system_id.')
    expect(text).toContain('Not declared by the target model.')

    await setTextFieldValue(wrapper, 'Public ID *', 'location_alt_id')
    const saveButton = wrapper.findAll('button').find((button) => button.text().trim() === 'Save')
    expect(saveButton?.element.disabled).toBe(false)
    await saveButton!.trigger('click')
    await flushPromises()

    const savedPayload = mockState.update.mock.calls.at(-1)?.[1] as { entity_data: Record<string, unknown> }
    expect(savedPayload.entity_data.foreign_key_value_sources).toEqual({
      method: 'system_id',
      stale_target: 'public_id',
    })
  })

  it('selects a stored public_id entry and preserves the rest after reload', async () => {
    mockState.update.mockResolvedValue({ warnings: [] })
    mockState.getTargetModelDirectForeignKeys.mockResolvedValue({
      state: 'resolved',
      relationships: directFkRelationships,
    })

    const wrapper = mountEntityFormDialog({
      mode: 'edit',
      entity: createLocationEntity({ location_type: 'public_id', method: 'system_id' }),
    })
    await flushPromises()
    await waitForDirectForeignKeys(wrapper)

    const select = findSelectByLabel(wrapper, 'Direct target IDs')
    expect(select!.props('modelValue')).toEqual(['location_type'])

    const text = wrapper.text()
    expect(text).toContain('method')
    expect(text).toContain('Uses system_id.')

    await setTextFieldValue(wrapper, 'Public ID *', 'location_alt_id')
    const saveButton = wrapper.findAll('button').find((button) => button.text().trim() === 'Save')
    expect(saveButton?.element.disabled).toBe(false)
    await saveButton!.trigger('click')
    await flushPromises()

    const savedPayload = mockState.update.mock.calls.at(-1)?.[1] as { entity_data: Record<string, unknown> }
    expect(savedPayload.entity_data.foreign_key_value_sources).toEqual({
      location_type: 'public_id',
      method: 'system_id',
    })
    expect(savedPayload.entity_data.foreign_keys).toEqual(locationForeignKeys)
    expect(savedPayload.entity_data.depends_on).toEqual(locationDependsOn)
  })

  it('hides direct target IDs until the metadata request returns', async () => {
    let resolveDirectForeignKeys: ((value: TargetModelDirectForeignKeysResponse) => void) | undefined
    mockState.getTargetModelDirectForeignKeys.mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveDirectForeignKeys = resolve
        })
    )

    const wrapper = mountEntityFormDialog({ mode: 'edit', entity: createLocationEntity(mixedValueSources) })
    await flushPromises()
    await vi.waitFor(() => expect((wrapper.vm as any).directForeignKeysLoading).toBe(true))
    await nextTick()

    expect(Boolean(findSelectByLabel(wrapper, 'Direct target IDs'))).toBe(false)
    expect(wrapper.find('[data-testid="direct-target-ids"]').exists()).toBe(false)

    resolveDirectForeignKeys?.({ state: 'resolved', relationships: directFkRelationships })
    await flushPromises()
    await nextTick()

    expect(findSelectByLabel(wrapper, 'Direct target IDs')).toBeTruthy()
  })

  it('uses the shape of a valid YAML edit for subsequent saves', async () => {
    mockState.update.mockResolvedValue({ warnings: [] })
    const entity = createEntity('yaml_shape_entity', {
      type: 'entity',
      public_id: 'yaml_shape_id',
      keys: ['@value: entities.site.keys'],
      columns: ['sample_id'],
    })
    const wrapper = mountEntityFormDialog({ mode: 'edit', entity, initialTab: 'yaml' })

    await flushPromises()
    await nextTick()

    const yamlEditor = wrapper.findComponent({ name: 'YamlEditor' })
    const editedYaml = [
      'name: yaml_shape_entity',
      'type: entity',
      'system_id: system_id',
      'public_id: yaml_shape_id',
      'keys: "@value: entities.site.keys"',
      'columns:',
      '  - sample_id',
    ].join('\n')
    yamlEditor.vm.$emit('update:modelValue', editedYaml)
    yamlEditor.vm.$emit('change', editedYaml)
    yamlEditor.vm.$emit('validate', true)
    await flushPromises()

    const saveButton = wrapper.findAll('button').find((button) => button.text().trim() === 'Save')
    expect(saveButton?.element.disabled).toBe(false)
    await saveButton!.trigger('click')
    await flushPromises()

    expect(mockState.update).toHaveBeenCalledWith(
      'yaml_shape_entity',
      expect.objectContaining({
        entity_data: expect.objectContaining({
          keys: '@value: entities.site.keys',
          columns: ['sample_id'],
        }),
      })
    )
  })

  it('does not treat a business key as a reserved extra-column name', async () => {
    // Regression for #506: an extra column may also be used as a business key.
    const entity = createEntity('sample', {
      type: 'entity',
      public_id: 'sample_id',
      columns: ['sample_name'],
      keys: ['sample_name', 'derived_key'],
      extra_columns: { derived_key: 'sample_name' },
      unnest: {
        id_vars: ['sample_name'],
        value_vars: ['reading'],
        var_name: 'measurement_type',
        value_name: 'measurement_value',
      },
    })

    const wrapper = mountEntityFormDialog({
      mode: 'edit',
      entity,
    })

    await flushPromises()
    await nextTick()

    const reservedNames = wrapper.findComponent({ name: 'ExtraColumnsEditor' }).props('reservedNames') as string[]

    // Real result columns stay reserved. So does the public ID, because unnest would drop it here.
    expect(reservedNames).toEqual(
      expect.arrayContaining(['system_id', 'sample_id', 'sample_name', 'measurement_type', 'measurement_value'])
    )
    // The business key must not be reserved, because keys add no result column.
    expect(reservedNames).not.toContain('derived_key')

    const diagnostics = getExtraColumnDiagnostics([{ column: 'derived_key', source: 'sample_name' }], 0, {
      reservedNames,
      availableColumns: ['sample_name'],
    })
    expect(diagnostics.some((diagnostic) => diagnostic.severity === 'error')).toBe(false)
  })

  it.each([
    ['a plain entity', {}, true],
    ['an unnest that keeps the public ID', { unnest: { id_vars: ['genus_id'], value_vars: ['reading'] } }, true],
    ['an unnest that drops the public ID', { unnest: { id_vars: ['genus_name'], value_vars: ['reading'] } }, false],
    ['a public ID listed in columns', { columns: ['genus_id', 'sead_genus_id'] }, false],
    ['a fixed entity', { type: 'fixed', values: [] }, false],
    ['appended rows', { append: [{ source: 'other' }] }, false],
  ])('decides whether an extra column may fill the public ID for %s', async (_label, overrides, allowed) => {
    const entity = createEntity('genus', {
      type: 'entity',
      public_id: 'genus_id',
      columns: ['sead_genus_id', 'genus_name'],
      keys: ['genus_name'],
      extra_columns: { genus_id: 'sead_genus_id' },
      ...overrides,
    })

    const wrapper = mountEntityFormDialog({ mode: 'edit', entity })
    await flushPromises()
    await nextTick()

    const editor = wrapper.findComponent({ name: 'ExtraColumnsEditor' })
    expect(editor.props('publicIdName')).toBe(allowed ? 'genus_id' : undefined)
    expect((editor.props('reservedNames') as string[]).includes('genus_id')).toBe(!allowed)
  })

  it('supports toggling preview between merged rows and branch source rows', async () => {
    const wrapper = mountEntityFormDialog({
      mode: 'edit',
      entity: mergedEntity,
    })

    await flushPromises()
    await nextTick()

    const previewTargetSelect = findSelectByLabel(wrapper, 'Preview')
    expect(previewTargetSelect).toBeTruthy()

    previewTargetSelect!.vm.$emit('update:modelValue', 'source')
    await flushPromises()
    await nextTick()

    expect(mockState.previewEntity).toHaveBeenCalledWith('arbodat', 'abundance_source', 100)
    expect(wrapper.text()).toContain('Previewing source rows for abundance')
    expect(wrapper.text()).toContain('abundance_source')
  })

  it('loads fixed entity column_types into the grid and persists updates on save', async () => {
    const wrapper = mountEntityFormDialog({
      mode: 'edit',
      entity: fixedEntity,
    })

    await flushPromises()
    await nextTick()

    const fixedValuesGrid = wrapper.findComponent({ name: 'FixedValuesGrid' })
    expect(fixedValuesGrid.exists()).toBe(true)
    expect(fixedValuesGrid.props('columnTypes')).toEqual({
      label: 'string',
      created_at: 'date',
    })

    fixedValuesGrid.vm.$emit('update:columnTypes', {
      label: 'int',
      created_at: 'date',
    })

    await flushPromises()
    await nextTick()

    const saveButton = wrapper.findAll('button').find((button) => button.text().trim() === 'Save')
    expect(saveButton).toBeTruthy()

    await saveButton!.trigger('click')
    await flushPromises()

    expect(mockState.update).toHaveBeenCalledWith('method', {
      entity_data: expect.objectContaining({
        column_types: {
          label: 'int',
          created_at: 'date',
        },
      }),
    })
  })

  it('enables Save when the grid converts stored values while the form is loading', async () => {
    // The grid is loaded once per page. From the second entity on it converts values during the first
    // render, before the form records which values are unchanged.
    const ConvertingGrid = {
      name: 'FixedValuesGrid',
      props: ['modelValue', 'columns', 'publicId', 'columnTypes'],
      emits: ['update:modelValue', 'values-converted'],
      mounted(this: { $emit: (event: string, ...args: unknown[]) => void }) {
        this.$emit('update:modelValue', [[1, 53, 'Sampling', '2026-05-19']])
        this.$emit('values-converted')
      },
      template: '<div data-testid="fixed-values-grid" />',
    }
    const wrapper = mountEntityFormDialog(
      {
        mode: 'edit',
        entity: {
          ...fixedEntity,
          entity_data: { ...fixedEntity.entity_data, values: [[1, '53', 'Sampling', '2026-05-19']] },
        },
      },
      { ...childStubs, FixedValuesGrid: ConvertingGrid }
    )
    await flushPromises()
    await nextTick()
    const saveButton = () => wrapper.findAll('button').find((button) => button.text().trim() === 'Save')!

    expect(saveButton().attributes('disabled')).toBeUndefined()
    expect(wrapper.text()).toContain('Some stored values have been converted')
    expect(wrapper.find('[data-testid="fixed-values-grid"]').exists()).toBe(true)

    mockState.update.mockResolvedValue(fixedEntity)
    await saveButton().trigger('click')
    await flushPromises()

    expect(mockState.update).toHaveBeenCalledWith('method', {
      entity_data: expect.objectContaining({ values: [[1, 53, 'Sampling', '2026-05-19']] }),
    })
    expect(saveButton().attributes('disabled')).toBeDefined()
    expect(wrapper.text()).not.toContain('Some stored values have been converted')
  })

  it('hydrates the fixed grid with backend metadata order, not business-key order', async () => {
    const wrapper = mountEntityFormDialog({
      mode: 'edit',
      entity: orderedFixedEntity,
    })

    await flushPromises()
    await nextTick()

    const fixedValuesGrid = wrapper.findComponent({ name: 'FixedValuesGrid' })
    expect(fixedValuesGrid.props('columns')).toEqual(['system_id', 'method_id', 'created_at', 'label'])
    expect(fixedValuesGrid.props('modelValue')).toEqual([[1, 53, '2026-05-19', 'Sampling']])
  })

  it('does not create a fixed grid column when a business key has no produced field', async () => {
    const wrapper = mountEntityFormDialog({
      mode: 'edit',
      entity: orderedFixedEntity,
    })

    await flushPromises()
    await nextTick()

    const keysCombobox = wrapper
      .findAllComponents({ name: 'VCombobox' })
      .find((component) => component.props('label') === 'Business Keys *')
    expect(keysCombobox).toBeTruthy()
    keysCombobox!.vm.$emit('update:modelValue', ['label', 'ghost_key'])
    await flushPromises()
    await nextTick()

    const fixedValuesGrid = wrapper.findComponent({ name: 'FixedValuesGrid' })
    expect(fixedValuesGrid.props('columns')).toEqual(['system_id', 'method_id', 'created_at', 'label'])
    expect(fixedValuesGrid.props('modelValue')).toEqual([[1, 53, '2026-05-19', 'Sampling']])
  })

  it('derives fixed grid columns from stored columns, not keys, when metadata is absent', async () => {
    const legacyFixedEntity = createEntity('legacy_fixed', {
      type: 'fixed',
      public_id: 'legacy_id',
      keys: ['ghost_key'],
      columns: ['sample_name', 'abundance_value'],
      values: [['S1', 12]],
    })

    const wrapper = mountEntityFormDialog({
      mode: 'edit',
      entity: legacyFixedEntity,
    })

    await flushPromises()
    await nextTick()

    const fixedValuesGrid = wrapper.findComponent({ name: 'FixedValuesGrid' })
    expect(fixedValuesGrid.props('columns')).toEqual(['system_id', 'legacy_id', 'sample_name', 'abundance_value'])
    expect(fixedValuesGrid.props('columns')).not.toContain('ghost_key')
    expect(fixedValuesGrid.props('modelValue')).toEqual([[1, null, 'S1', 12]])
  })

  it('saves fixed config as produced data columns and external values in full order', async () => {
    mockState.getValues.mockResolvedValue({
      columns: ['system_id', 'method_id', 'created_at', 'label'],
      values: [[1, 53, '2026-05-19', 'Sampling']],
      format: 'parquet',
      row_count: 1,
      etag: 'values-etag',
    })
    mockState.updateValues.mockResolvedValue({ etag: 'new-values-etag' })
    mockState.update.mockResolvedValue(createEntity('method', externalFixedEntity.entity_data))

    const wrapper = mountEntityFormDialog({
      mode: 'edit',
      entity: externalFixedEntity,
    })

    await flushPromises()
    await nextTick()

    const fixedValuesGrid = wrapper.findComponent({ name: 'FixedValuesGrid' })
    fixedValuesGrid.vm.$emit('update:modelValue', [[1, 53, '2026-05-20', 'Sampling']])
    await flushPromises()
    await nextTick()

    const saveButton = wrapper.findAll('button').find((button) => button.text().trim() === 'Save')
    expect(saveButton?.element.disabled).toBe(false)
    await saveButton!.trigger('click')
    await flushPromises()

    expect(mockState.update).toHaveBeenCalledWith('method', {
      entity_data: expect.objectContaining({
        columns: ['created_at', 'label'],
      }),
    })
    expect(mockState.updateValues).toHaveBeenCalledWith(
      'arbodat',
      'method',
      {
        columns: ['system_id', 'method_id', 'created_at', 'label'],
        values: [[1, 53, '2026-05-20', 'Sampling']],
      },
      'values-etag'
    )
  })

  it('saves external values in full order through Save & Close', async () => {
    mockState.getValues.mockResolvedValue({
      columns: ['system_id', 'method_id', 'created_at', 'label'],
      values: [[1, 53, '2026-05-19', 'Sampling']],
      format: 'parquet',
      row_count: 1,
      etag: 'values-etag',
    })
    mockState.updateValues.mockResolvedValue({ etag: 'new-values-etag' })
    mockState.update.mockResolvedValue(createEntity('method', externalFixedEntity.entity_data))

    const wrapper = mountEntityFormDialog({
      mode: 'edit',
      entity: externalFixedEntity,
    })

    await flushPromises()
    await nextTick()

    const fixedValuesGrid = wrapper.findComponent({ name: 'FixedValuesGrid' })
    fixedValuesGrid.vm.$emit('update:modelValue', [[1, 53, '2026-05-20', 'Sampling']])
    await flushPromises()
    await nextTick()

    const saveAndCloseButton = wrapper.findAll('button').find((button) => button.text().trim() === 'Save & Close')
    expect(saveAndCloseButton?.element.disabled).toBe(false)
    await saveAndCloseButton!.trigger('click')
    await flushPromises()

    expect(mockState.update).toHaveBeenCalledWith('method', {
      entity_data: expect.objectContaining({
        columns: ['created_at', 'label'],
      }),
    })
    expect(mockState.updateValues).toHaveBeenCalledWith(
      'arbodat',
      'method',
      {
        columns: ['system_id', 'method_id', 'created_at', 'label'],
        values: [[1, 53, '2026-05-20', 'Sampling']],
      },
      'values-etag'
    )
  })

  it('round-trips a materialized fixed entity through open, edit, save, and reopen', async () => {
    const fullOrder = ['system_id', 'method_id', 'created_at', 'label']
    const savedEntity: EntityResponse = {
      name: 'method',
      etag: 'etag-method-saved',
      fixed_schema: externalFixedEntity.fixed_schema,
      entity_data: { ...externalFixedEntity.entity_data },
    }

    mockState.getValues.mockResolvedValueOnce({
      columns: fullOrder,
      values: [[1, 53, '2026-05-19', 'Sampling']],
      format: 'parquet',
      row_count: 1,
      etag: 'values-etag',
    })
    mockState.updateValues.mockResolvedValue({ etag: 'new-values-etag' })
    mockState.update.mockResolvedValue(savedEntity)

    const wrapper = mountEntityFormDialog({
      mode: 'edit',
      entity: externalFixedEntity,
    })

    await flushPromises()
    await nextTick()

    // Open: the grid hydrates from backend metadata in the authoritative order.
    const fixedValuesGrid = wrapper.findComponent({ name: 'FixedValuesGrid' })
    expect(fixedValuesGrid.props('columns')).toEqual(fullOrder)
    expect(fixedValuesGrid.props('modelValue')).toEqual([[1, 53, '2026-05-19', 'Sampling']])

    // Edit one named field: created_at changes, the label value stays with its own column.
    fixedValuesGrid.vm.$emit('update:modelValue', [[1, 53, '2026-05-20', 'Sampling']])
    await flushPromises()
    await nextTick()

    const keysCombobox = wrapper
      .findAllComponents({ name: 'VCombobox' })
      .find((component) => component.props('label') === 'Business Keys *')
    expect(keysCombobox).toBeTruthy()
    keysCombobox!.vm.$emit('update:modelValue', ['label', 'ghost_key'])
    await flushPromises()
    await nextTick()

    // Selecting a key that no producer creates must not add a grid position.
    expect(fixedValuesGrid.props('columns')).toEqual(fullOrder)

    const saveButton = wrapper.findAll('button').find((button) => button.text().trim() === 'Save')
    expect(saveButton?.element.disabled).toBe(false)
    await saveButton!.trigger('click')
    await flushPromises()

    // The saved config keeps produced columns only; the request uses full order and the GET ETag.
    expect(mockState.update).toHaveBeenCalledWith('method', {
      entity_data: expect.objectContaining({
        columns: ['created_at', 'label'],
      }),
    })
    expect(mockState.updateValues).toHaveBeenCalledWith(
      'arbodat',
      'method',
      {
        columns: fullOrder,
        values: [[1, 53, '2026-05-20', 'Sampling']],
      },
      'values-etag'
    )

    // Reopen from the returned entity and the values the backend would return next.
    mockState.getValues.mockResolvedValueOnce({
      columns: fullOrder,
      values: [[1, 53, '2026-05-20', 'Sampling']],
      format: 'parquet',
      row_count: 1,
      etag: 'new-values-etag',
    })
    const reopened = mountEntityFormDialog({
      mode: 'edit',
      entity: savedEntity,
    })

    await flushPromises()
    await nextTick()

    const reopenedGrid = reopened.findComponent({ name: 'FixedValuesGrid' })
    expect(reopenedGrid.props('columns')).toEqual(fullOrder)
    expect(reopenedGrid.props('modelValue')).toEqual([[1, 53, '2026-05-20', 'Sampling']])
  })

  it('remaps inline fixed values by name when a produced column is reordered', async () => {
    mockState.update.mockResolvedValue(createEntity('method', orderedFixedEntity.entity_data))

    const wrapper = mountEntityFormDialog({
      mode: 'edit',
      entity: orderedFixedEntity,
    })

    await flushPromises()
    await nextTick()

    const columnsCombobox = wrapper
      .findAllComponents({ name: 'VCombobox' })
      .find((component) => component.props('label') === 'Columns')
    expect(columnsCombobox).toBeTruthy()
    columnsCombobox!.vm.$emit('update:modelValue', ['label', 'created_at'])
    await flushPromises()
    await nextTick()

    // Values follow their column names, not their old positions.
    const fixedValuesGrid = wrapper.findComponent({ name: 'FixedValuesGrid' })
    expect(fixedValuesGrid.props('columns')).toEqual(['system_id', 'method_id', 'label', 'created_at'])
    expect(fixedValuesGrid.props('modelValue')).toEqual([[1, 53, 'Sampling', '2026-05-19']])

    const saveButton = wrapper.findAll('button').find((button) => button.text().trim() === 'Save')
    expect(saveButton?.element.disabled).toBe(false)
    await saveButton!.trigger('click')
    await flushPromises()

    expect(mockState.update).toHaveBeenCalledWith('method', {
      entity_data: expect.objectContaining({
        columns: ['label', 'created_at'],
        values: [[1, 53, 'Sampling', '2026-05-19']],
      }),
    })
  })

  it('rejects external fixed values whose columns do not match the active full order', async () => {
    const updateCallsBefore = mockState.update.mock.calls.length
    const valuesUpdateCallsBefore = mockState.updateValues.mock.calls.length

    mockState.getValues.mockResolvedValue({
      columns: ['system_id', 'method_id', 'label', 'created_at'],
      values: [[1, 53, 'Sampling', '2026-05-19']],
      format: 'parquet',
      row_count: 1,
      etag: 'bad-etag',
    })

    const wrapper = mountEntityFormDialog({
      mode: 'edit',
      entity: externalFixedEntity,
    })

    await flushPromises()
    await nextTick()

    expect(wrapper.text()).toContain('do not match the entity schema')
    const saveButton = wrapper.findAll('button').find((button) => button.text().trim() === 'Save')
    // Save is disabled while the fetched order is unsafe, so no write can be sent.
    expect(saveButton?.element.disabled).toBe(true)
    expect(mockState.update.mock.calls.length).toBe(updateCallsBefore)
    expect(mockState.updateValues.mock.calls.length).toBe(valuesUpdateCallsBefore)
  })

  it('submits an edited entity name as a guarded rename', async () => {
    const sourceEntity = sourceEntities[0]!
    const renamedEntity = createEntity('renamed_source', sourceEntity.entity_data)
    const warning =
      "Entity 'renamed_source' was saved, but its note could not be moved from 'abundance_source'. The note remains under the old name."
    mockState.update.mockResolvedValue({ ...renamedEntity, warnings: [warning] })
    const wrapper = mountEntityFormDialog({ mode: 'edit', entity: sourceEntity })

    await flushPromises()
    const nameField = wrapper
      .findAllComponents({ name: 'VTextField' })
      .find((component) => component.props('label') === 'Entity Name *')
    expect(nameField).toBeTruthy()
    expect(nameField?.props('disabled')).not.toBe(true)
    nameField!.vm.$emit('update:modelValue', 'renamed_source')
    await flushPromises()

    const saveButton = wrapper.findAll('button').find((button) => button.text().trim() === 'Save')
    expect(saveButton?.element.disabled).toBe(false)
    await saveButton!.trigger('click')
    await flushPromises()

    expect(mockState.update).toHaveBeenCalledWith('abundance_source', {
      entity_data: expect.any(Object),
      new_name: 'renamed_source',
    })
    expect(mockState.showWarning).toHaveBeenCalledWith(warning)
    expect(wrapper.emitted('saved')?.at(-1)).toEqual(['renamed_source'])
  })

  it('shows dependent entities and manual rename guidance on a rename conflict', async () => {
    mockState.update.mockRejectedValue({
      response: {
        data: {
          detail: {
            message: "Cannot rename entity 'abundance_source' because other entities refer to it.",
            context: { conflict_type: 'entity_has_dependents', dependent_entities: ['analysis_entity'] },
          },
        },
      },
    })
    const wrapper = mountEntityFormDialog({ mode: 'edit', entity: sourceEntities[0]! })

    await flushPromises()
    const nameField = wrapper
      .findAllComponents({ name: 'VTextField' })
      .find((component) => component.props('label') === 'Entity Name *')
    nameField!.vm.$emit('update:modelValue', 'renamed_source')
    await flushPromises()
    await wrapper
      .findAll('button')
      .find((button) => button.text().trim() === 'Save')!
      .trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('analysis_entity')
    expect(wrapper.text()).toContain('update the matching task sidecar keys')
  })

  it('syncs corrected YAML before saving when the previous YAML was invalid', async () => {
    const wrapper = mountEntityFormDialog({
      mode: 'edit',
      entity: sourceEntities[0],
      initialTab: 'yaml',
    })

    await flushPromises()
    await nextTick()

    const columnsCombobox = wrapper
      .findAllComponents({ name: 'VCombobox' })
      .find((component) => component.props('label') === 'Columns')
    columnsCombobox!.vm.$emit('update:modelValue', ['sample_name', 'form_only_edit'])
    await flushPromises()

    const yamlEditor = wrapper.findComponent({ name: 'YamlEditor' })
    yamlEditor.vm.$emit('update:modelValue', 'name: [broken')
    yamlEditor.vm.$emit('change', 'name: [broken')
    yamlEditor.vm.$emit('validate', false, 'Invalid YAML')
    await flushPromises()

    const correctedYaml = [
      'name: abundance_source',
      'type: entity',
      'public_id: abundance_id',
      'keys:',
      '  - sample_name',
      'columns:',
      '  - sample_name',
      '  - yaml_corrected',
    ].join('\n')
    yamlEditor.vm.$emit('update:modelValue', correctedYaml)
    yamlEditor.vm.$emit('change', correctedYaml)
    yamlEditor.vm.$emit('validate', true)
    await flushPromises()

    const saveButton = wrapper.findAll('button').find((button) => button.text().trim() === 'Save')
    expect(saveButton).toBeTruthy()
    expect(saveButton!.element.disabled).toBe(false)

    await saveButton!.trigger('click')
    await flushPromises()

    expect(mockState.update).toHaveBeenCalledWith('abundance_source', {
      entity_data: expect.objectContaining({
        columns: ['sample_name', 'yaml_corrected'],
      }),
    })
  })

  it('syncs the entity store cache after materialization reload', async () => {
    const freshEntity = createEntity('abundance_source', {
      type: 'fixed',
      public_id: 'abundance_id',
      columns: ['sample_name', 'abundance_value'],
      keys: ['sample_name'],
      values: [[1, 2]],
      materialized: { enabled: true },
    })
    freshEntity.etag = 'fresh-materialized-etag'
    mockState.getEntity.mockResolvedValue(freshEntity)

    const wrapper = mountEntityFormDialog({
      mode: 'edit',
      entity: sourceEntities[0],
    })

    await flushPromises()

    wrapper.findComponent({ name: 'MaterializeDialog' }).vm.$emit('materialized')
    await flushPromises()

    expect(mockState.getEntity).toHaveBeenCalledWith('arbodat', 'abundance_source')
    expect(mockState.syncCachedEntity).toHaveBeenCalledWith(freshEntity, 'arbodat')
  })

  it('syncs the entity store cache after unmaterialization reload', async () => {
    const materializedEntity = createEntity('abundance_source', {
      type: 'fixed',
      public_id: 'abundance_id',
      columns: ['sample_name', 'abundance_value'],
      keys: ['sample_name'],
      values: [[1, 2]],
      materialized: { enabled: true },
    })

    const freshEntity = createEntity('abundance_source', {
      type: 'sql',
      public_id: 'abundance_id',
      columns: ['sample_name', 'abundance_value'],
      keys: ['sample_name'],
      query: 'select * from abundance',
    })
    freshEntity.etag = 'fresh-unmaterialized-etag'
    mockState.getEntity.mockResolvedValue(freshEntity)

    const wrapper = mountEntityFormDialog({
      mode: 'edit',
      entity: materializedEntity,
    })

    await flushPromises()

    wrapper.findComponent({ name: 'UnmaterializeDialog' }).vm.$emit('unmaterialized', ['abundance_source'])
    await flushPromises()

    expect(mockState.getEntity).toHaveBeenCalledWith('arbodat', 'abundance_source')
    expect(mockState.syncCachedEntity).toHaveBeenCalledWith(freshEntity, 'arbodat')
  })

  it('reports a partial save and offers retry when the inline save returns pending mapping', async () => {
    const pending = makeMappingPending()
    mockState.update.mockResolvedValue({
      ...createEntity('method', orderedFixedEntity.entity_data),
      mapping_sync: pending,
    })

    const wrapper = mountEntityFormDialog({ mode: 'edit', entity: orderedFixedEntity })
    await flushPromises()
    await nextTick()

    const columnsCombobox = wrapper
      .findAllComponents({ name: 'VCombobox' })
      .find((component) => component.props('label') === 'Columns')
    columnsCombobox!.vm.$emit('update:modelValue', ['label', 'created_at'])
    await flushPromises()
    await nextTick()

    const saveButton = wrapper.findAll('button').find((button) => button.text().trim() === 'Save')
    await saveButton!.trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('Rows saved; mapping changes pending')
    expect(wrapper.text()).not.toContain('Saved successfully')
    expect(wrapper.emitted('saved')?.at(-1)).toEqual(['method', true])
    expect(wrapper.findAll('button').some((button) => button.text().trim() === 'Retry mapping')).toBe(true)
    expect(mockState.setMappingSyncPending).toHaveBeenCalledWith(pending)
  })

  it('retries only the pending mapping changes without resubmitting rows', async () => {
    const pending = makeMappingPending()
    mockState.update.mockResolvedValue({
      ...createEntity('method', orderedFixedEntity.entity_data),
      mapping_sync: pending,
    })
    mockState.retryFixedEntityMapping.mockResolvedValue({
      status: 'applied',
      rows_saved: true,
      changed: true,
      sidecar_version: 'sidecar-v2',
      changed_keys: [],
    })

    const wrapper = mountEntityFormDialog({ mode: 'edit', entity: orderedFixedEntity })
    await flushPromises()
    await nextTick()

    const columnsCombobox = wrapper
      .findAllComponents({ name: 'VCombobox' })
      .find((component) => component.props('label') === 'Columns')
    columnsCombobox!.vm.$emit('update:modelValue', ['label', 'created_at'])
    await flushPromises()
    await nextTick()

    const saveButton = wrapper.findAll('button').find((button) => button.text().trim() === 'Save')
    await saveButton!.trigger('click')
    await flushPromises()

    const updateCallsAfterSave = mockState.update.mock.calls.length
    const valuesCallsAfterSave = mockState.updateValues.mock.calls.length

    const retryButton = wrapper.findAll('button').find((button) => button.text().trim() === 'Retry mapping')
    await retryButton!.trigger('click')
    await flushPromises()

    expect(mockState.retryFixedEntityMapping).toHaveBeenCalledTimes(1)
    expect(mockState.retryFixedEntityMapping).toHaveBeenCalledWith('arbodat', 'method', pending)
    expect(mockState.update.mock.calls.length).toBe(updateCallsAfterSave)
    expect(mockState.updateValues.mock.calls.length).toBe(valuesCallsAfterSave)
    expect(wrapper.text()).not.toContain('Rows saved; mapping changes pending')
    expect(wrapper.text()).toContain('Saved successfully')
  })

  it('shows the changed keys when a retry reports a conflict', async () => {
    const pending = makeMappingPending()
    mockState.update.mockResolvedValue({
      ...createEntity('method', orderedFixedEntity.entity_data),
      mapping_sync: pending,
    })
    mockState.retryFixedEntityMapping.mockRejectedValue({
      response: { status: 409, data: { detail: { context: { changed_keys: ['Sampling'] } } } },
    })

    const wrapper = mountEntityFormDialog({ mode: 'edit', entity: orderedFixedEntity })
    await flushPromises()
    await nextTick()

    const columnsCombobox = wrapper
      .findAllComponents({ name: 'VCombobox' })
      .find((component) => component.props('label') === 'Columns')
    columnsCombobox!.vm.$emit('update:modelValue', ['label', 'created_at'])
    await flushPromises()
    await nextTick()

    const saveButton = wrapper.findAll('button').find((button) => button.text().trim() === 'Save')
    await saveButton!.trigger('click')
    await flushPromises()

    const retryButton = wrapper.findAll('button').find((button) => button.text().trim() === 'Retry mapping')
    await retryButton!.trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('Sampling')
    expect(wrapper.text()).toContain('Rows saved; mapping changes pending')
  })

  it('keeps the dialog open when Save & Close leaves mapping changes pending', async () => {
    const pending = makeMappingPending()
    mockState.update.mockResolvedValue({
      ...createEntity('method', orderedFixedEntity.entity_data),
      mapping_sync: pending,
    })

    const wrapper = mountEntityFormDialog({ mode: 'edit', entity: orderedFixedEntity })
    await flushPromises()
    await nextTick()

    const columnsCombobox = wrapper
      .findAllComponents({ name: 'VCombobox' })
      .find((component) => component.props('label') === 'Columns')
    columnsCombobox!.vm.$emit('update:modelValue', ['label', 'created_at'])
    await flushPromises()
    await nextTick()

    const saveAndCloseButton = wrapper.findAll('button').find((button) => button.text().trim() === 'Save & Close')
    await saveAndCloseButton!.trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('Rows saved; mapping changes pending')
    expect(wrapper.emitted('saved')?.at(-1)).toEqual(['method', true])
    const closeEmits = (wrapper.emitted('update:modelValue') ?? []).map((args) => args[0])
    expect(closeEmits).not.toContain(false)
  })

  it('opens column settings with guidance when focused on a missing column', async () => {
    const wrapper = mountEntityFormDialog({
      mode: 'edit',
      entity: createLocationEntity(),
      modelValue: true,
      initialFocus: { field: 'columns', column: 'dataset_id' },
    })

    await nextTick()
    await flushPromises()

    const guidance = wrapper.find(
      '.v-window-item-stub[data-window-value="basic"] [data-testid="direct-target-id-column-guidance"]'
    )
    expect(guidance.exists()).toBe(true)
    expect(guidance.text()).toContain('dataset_id')
    expect(guidance.text()).toContain('Direct target IDs')
    expect(mockState.focusCombobox).toHaveBeenCalled()
  })

  it('shows no column guidance without a focus request', async () => {
    const wrapper = mountEntityFormDialog({
      mode: 'edit',
      entity: createLocationEntity(),
      modelValue: true,
    })

    await nextTick()
    await flushPromises()

    expect(wrapper.find('[data-testid="direct-target-id-column-guidance"]').exists()).toBe(false)
  })

  it('clears column guidance after the dialog closes and reopens', async () => {
    const wrapper = mountEntityFormDialog({
      mode: 'edit',
      entity: createLocationEntity(),
      modelValue: true,
      initialFocus: { field: 'columns', column: 'dataset_id' },
    })

    await nextTick()
    await flushPromises()
    expect(wrapper.find('[data-testid="direct-target-id-column-guidance"]').exists()).toBe(true)

    await wrapper.setProps({ modelValue: false })
    await nextTick()
    await wrapper.setProps({ modelValue: true })
    await nextTick()
    await flushPromises()

    expect(wrapper.find('[data-testid="direct-target-id-column-guidance"]').exists()).toBe(false)
  })

  it('keeps the stored column selection and a disabled Save button when an Excel entity opens', async () => {
    vi.mocked(api.excelMetadata.fetch).mockImplementation(async (_filename, _location, sheet) =>
      sheet
        ? { sheets: ['Site', 'Features'], columns: ['site_name', 'altitude', 'latitude', 'longitude', 'raa_numberid'] }
        : { sheets: ['Site', 'Features'], columns: [] }
    )
    const excelEntity = {
      name: 'site',
      entity_data: {
        type: 'openpyxl',
        keys: [],
        columns: ['altitude', 'latitude', 'longitude', 'raa_numberid'],
        public_id: 'site_id',
        options: { filename: 'metadata.xlsx', location: 'local', sheet_name: 'Site' },
      },
    } as unknown as EntityResponse

    const wrapper = mountEntityFormDialog({ mode: 'edit', entity: excelEntity })
    await vi.waitFor(() =>
      expect(api.excelMetadata.fetch).toHaveBeenCalledWith('metadata.xlsx', 'local', 'Site', '', 'arbodat')
    )
    await flushPromises()
    await nextTick()

    const columnsField = wrapper
      .findAllComponents({ name: 'VCombobox' })
      .find((component) => component.props('label') === 'Columns')
    expect(columnsField?.props('modelValue')).toEqual(['altitude', 'latitude', 'longitude', 'raa_numberid'])
    const saveButton = wrapper.findAll('button').find((button) => button.text().trim() === 'Save')
    expect(saveButton?.element.disabled).toBe(true)
    vi.mocked(api.excelMetadata.fetch).mockReset()
    vi.mocked(api.excelMetadata.fetch).mockResolvedValue({ sheets: [], columns: [] })
  })

  it('shows the validation message for an invalid entity name', async () => {
    const wrapper = mountEntityFormDialog()
    await flushPromises()

    const nameField = findTextFieldByLabel(wrapper, 'Entity Name *')!
    await nameField.find('input').setValue('My Site')
    await flushPromises()
    await nextTick()

    expect(nameField.text()).toContain('Name must be lowercase snake_case')
  })

  it('shows the validation message for a missing data source', async () => {
    const { VAutocomplete: _stubbed, ...stubs } = childStubs
    const query = createEntity('query_result', {
      type: 'sql',
      query: 'select 1',
      public_id: 'query_result_id',
      keys: [],
    })
    const wrapper = mountEntityFormDialog({ mode: 'edit', entity: query }, stubs)
    await flushPromises()

    await wrapper.findComponent(components.VForm).vm.validate()
    await flushPromises()

    const dataSourceField = wrapper
      .findAllComponents(components.VAutocomplete)
      .find((component) => component.props('label') === 'Data Source *')!
    expect(dataSourceField.text()).toContain('This field is required')
  })

  it.each([
    ['fixed', fixedEntity, 'Business keys select produced fields but do not add grid columns'],
    ['merged', mergedEntity, 'Leave empty to keep the full union returned by all branches'],
  ])('explains the Columns field of a %s entity in a tooltip', async (_type, entity, help) => {
    const wrapper = mountEntityFormDialog({ mode: 'edit', entity })
    await flushPromises()

    expect(wrapper.find('[data-testid="columns-help"]').exists()).toBe(true)
    expect(wrapper.text()).toContain(help)
  })

  it('explains the parent reference column in a tooltip on Source Entity', async () => {
    const child = createEntity('child', {
      type: 'entity',
      source: 'abundance_source',
      public_id: 'child_id',
      keys: ['sample_name'],
      columns: ['sample_name'],
    })
    const wrapper = mountEntityFormDialog({ mode: 'edit', entity: child })
    await flushPromises()

    expect(wrapper.find('[data-testid="source-entity-help"]').exists()).toBe(true)
    expect(wrapper.text().replace(/\s+/g, ' ')).toContain('Selecting abundance_id in Columns adds a parent reference')
    expect(wrapper.find('[data-testid="columns-help"]').exists()).toBe(false)
  })

  it.each([
    ['Deduplication Columns', 'drop_duplicates', 'Drop Duplicates'],
    ['Columns to Check for Empty Values', 'drop_empty_rows', 'Drop Empty Rows'],
  ])('shows "All columns" in an empty %s field only while its option is on', async (label, option, checkboxLabel) => {
    const { VCombobox: _stubbed, ...stubs } = childStubs
    const child = createEntity('child', {
      type: 'entity',
      source: 'abundance_source',
      public_id: 'child_id',
      keys: [],
      columns: ['sample_name'],
      [option]: true,
    })
    const wrapper = mountEntityFormDialog({ mode: 'edit', entity: child }, stubs)
    await flushPromises()

    const field = wrapper
      .findAllComponents(components.VCombobox)
      .find((component) => component.props('label') === label)!
    expect(field.find('input').attributes('placeholder')).toBe('All columns')

    const checkbox = wrapper
      .findAllComponents(components.VCheckbox)
      .find((component) => component.props('label') === checkboxLabel)!
    checkbox.vm.$emit('update:modelValue', false)
    await flushPromises()
    await nextTick()

    expect(field.find('input').attributes('placeholder')).toBeUndefined()
  })

  function findSaveButton(wrapper: ReturnType<typeof mountEntityFormDialog>) {
    return wrapper.findAll('button').find((button) => button.text().trim() === 'Save')!
  }

  async function openTab(wrapper: ReturnType<typeof mountEntityFormDialog>, value: string) {
    await wrapper.get(`[data-tab-value="${value}"]`).trigger('click')
    await flushPromises()
  }

  /** Returns what the YAML tab shows, without the name and the system ID that are always added. */
  async function readYaml(wrapper: ReturnType<typeof mountEntityFormDialog>): Promise<Record<string, any>> {
    await openTab(wrapper, 'yaml')
    const text = wrapper.findComponent({ name: 'YamlEditor' }).props('modelValue') as string
    const { name: _name, system_id: _systemId, ...settings } = loadYaml(text) as Record<string, any>
    return settings
  }

  async function editYaml(wrapper: ReturnType<typeof mountEntityFormDialog>, edit: (text: string) => string) {
    const yamlEditor = wrapper.findComponent({ name: 'YamlEditor' })
    const text = edit(yamlEditor.props('modelValue') as string)
    yamlEditor.vm.$emit('update:modelValue', text)
    yamlEditor.vm.$emit('change', text)
    yamlEditor.vm.$emit('validate', true)
    await flushPromises()
  }

  async function saveAndRead(wrapper: ReturnType<typeof mountEntityFormDialog>): Promise<Record<string, unknown>> {
    mockState.update.mockResolvedValue({ warnings: [] })
    expect(findSaveButton(wrapper).element.disabled).toBe(false)
    await findSaveButton(wrapper).trigger('click')
    await flushPromises()
    expect(mockState.update).toHaveBeenCalledTimes(1)
    return mockState.update.mock.calls[0]![1].entity_data
  }

  describe('settings that the form does not show', () => {
    const fileSettings = {
      type: 'csv',
      public_id: 'site_id',
      keys: ['site_name'],
      columns: ['site_name', 'country_name'],
      options: { filename: 'sites.csv', location: 'global', sep: ';', encoding: 'utf-8', skiprows: 2 },
      foreign_keys: [
        {
          entity: 'country',
          local_keys: ['country_name'],
          remote_keys: ['country_name'],
          how: 'left',
          defer_dependency: true,
        },
      ],
      nullable_keys: ['site_name'],
      type_names: { site_name: 'text' },
      survey_codes: ['a', 'b'],
    }

    it.each([false, true])(
      'are saved after an edit in the form, with a visit to the YAML tab: %s',
      async (visitsYaml) => {
        const wrapper = mountEntityFormDialog({ mode: 'edit', entity: createEntity('site', fileSettings) })
        await flushPromises()
        if (visitsYaml) {
          expect(await readYaml(wrapper)).toEqual(fileSettings)
          await openTab(wrapper, 'basic')
        }

        await setTextFieldValue(wrapper, 'Public ID *', 'place_id')

        expect(await saveAndRead(wrapper)).toEqual({ ...fileSettings, public_id: 'place_id' })
      }
    )

    it('are gone when the user removes them in the YAML tab', async () => {
      const wrapper = mountEntityFormDialog({ mode: 'edit', entity: createEntity('site', fileSettings) })
      await flushPromises()
      await openTab(wrapper, 'yaml')

      await editYaml(wrapper, (text) =>
        text.replace(/nullable_keys:\n +- site_name\n/, '').replace(/ +skiprows: 2\n/, '')
      )

      const { nullable_keys: _removed, ...rest } = fileSettings
      const { skiprows: _removedOption, ...options } = fileSettings.options
      expect(await saveAndRead(wrapper)).toEqual({ ...rest, options })
    })

    it('do not include the options of the former type after the user selects another one', async () => {
      const wrapper = mountEntityFormDialog({ mode: 'edit', entity: createEntity('site', fileSettings) })
      await flushPromises()

      findSelectByLabel(wrapper, 'Type *')!.vm.$emit('update:modelValue', 'openpyxl')
      await flushPromises()
      expect((await readYaml(wrapper)).options).toEqual({ filename: 'sites.csv', location: 'global' })
      await openTab(wrapper, 'basic')

      findSelectByLabel(wrapper, 'Type *')!.vm.$emit('update:modelValue', 'csv')
      await flushPromises()
      const settings = await readYaml(wrapper)
      expect(settings.options).not.toHaveProperty('skiprows')
      expect(settings.nullable_keys).toEqual(['site_name'])
    })

    it('keeps the options of a type without an options form', async () => {
      const settings = { ...fileSettings, type: 'tsv', options: { filename: 'sites.tsv', skiprows: 2 } }
      const wrapper = mountEntityFormDialog({ mode: 'edit', entity: createEntity('site', settings) })
      await flushPromises()

      await setTextFieldValue(wrapper, 'Public ID *', 'place_id')

      expect((await saveAndRead(wrapper)).options).toEqual(settings.options)
    })

    it('keeps the branches of a merged entity after an edit in the YAML tab', async () => {
      const wrapper = mountEntityFormDialog({ mode: 'edit', entity: mergedEntity })
      await flushPromises()
      await openTab(wrapper, 'yaml')

      await editYaml(wrapper, (text) => text.replace('analysis_entity_id', 'analysis_id'))

      expect(await saveAndRead(wrapper)).toEqual({ ...mergedEntity.entity_data, public_id: 'analysis_id' })
    })

    it.each([
      ['append', { type: 'entity', source: 'abundance_source', columns: ['sample_name'], keys: ['sample_name'] }],
      ['branches', { type: 'merged', columns: ['sample_name'], keys: ['sample_name'] }],
    ])('keeps one item of %s that is written without a list', async (setting, other) => {
      const settings = { ...other, public_id: 'sample_id', [setting]: { name: 'first', source: 'abundance_source' } }
      const wrapper = mountEntityFormDialog({ mode: 'edit', entity: createEntity('sample', settings) })
      await flushPromises()
      expect(await readYaml(wrapper)).toEqual(settings)
      await openTab(wrapper, 'basic')

      await setTextFieldValue(wrapper, 'Public ID *', 'specimen_id')

      expect(await saveAndRead(wrapper)).toEqual({ ...settings, public_id: 'specimen_id' })
    })

    describe('items that are written as a directive', () => {
      const sourceEntity = { type: 'entity', source: 'abundance_source', public_id: 'sample_id' }
      const columns = { keys: ['sample_name'], columns: ['sample_name'] }

      it.each([
        ['append', '@value: entities.other.append', sourceEntity, false],
        ['append', '@include: append.yml', sourceEntity, true],
        ['branches', '@include: branches.yml', { type: 'merged', public_id: 'sample_id' }, false],
        ['branches', '@value: entities.other.branches', { type: 'merged', public_id: 'sample_id' }, true],
      ])('keep %s as %s after another edit', async (setting, directive, other, visitsYaml) => {
        const settings = { ...other, ...columns, [setting]: directive }
        const wrapper = mountEntityFormDialog({ mode: 'edit', entity: createEntity('sample', settings) })
        await flushPromises()
        if (visitsYaml) {
          expect(await readYaml(wrapper)).toEqual(settings)
          await openTab(wrapper, 'basic')
        }

        await setTextFieldValue(wrapper, 'Public ID *', 'specimen_id')

        expect(await saveAndRead(wrapper)).toEqual({ ...settings, public_id: 'specimen_id' })
      })

      it('are gone when the user removes the directive in the YAML tab', async () => {
        const settings = { ...sourceEntity, ...columns, append: '@include: append.yml' }
        const wrapper = mountEntityFormDialog({ mode: 'edit', entity: createEntity('sample', settings) })
        await flushPromises()
        await openTab(wrapper, 'yaml')
        expect(wrapper.findComponent({ name: 'YamlEditor' }).props('modelValue')).toContain('append.yml')

        await editYaml(wrapper, (text) => text.replace(/append: .*\n/, ''))

        expect(await saveAndRead(wrapper)).toEqual({ ...sourceEntity, ...columns })
      })

      it('are replaced by the items that the user adds in the form', async () => {
        const settings = { ...sourceEntity, ...columns, append: '@include: append.yml' }
        const wrapper = mountEntityFormDialog(
          { mode: 'edit', entity: createEntity('sample', settings) },
          { ...childStubs, AppendEditor: { name: 'AppendEditor', emits: ['update:modelValue'], template: '<div />' } }
        )
        await flushPromises()
        await openTab(wrapper, 'append')

        const items = [{ source: 'relative_dating_source' }]
        wrapper.findComponent({ name: 'AppendEditor' }).vm.$emit('update:modelValue', items)
        await flushPromises()

        expect(await saveAndRead(wrapper)).toEqual({ ...settings, append: items })
      })
    })
  })

  describe('with a draft', () => {
    const savedPlace = {
      type: 'entity',
      public_id: 'place_id',
      source: 'abundance_source',
      keys: ['sample_name'],
      columns: ['sample_name', 'abundance_value'],
      foreign_keys: [{ entity: 'method', local_keys: ['method_name'], remote_keys: ['method_name'], how: 'inner' }],
      extra_columns: { label: 'sample_name', note: null },
      nullable_keys: ['sample_name'],
    }
    const placeDraft = {
      ...savedPlace,
      source: 'relative_dating_source',
      columns: ['sample_name', 'dating_value'],
      foreign_keys: [
        {
          entity: 'method',
          local_keys: ['method_name'],
          remote_keys: ['method_name'],
          how: 'left',
          constraints: { allow_unmatched_left: true },
        },
      ],
      extra_columns: { label: 'sample_name' },
    }

    function openDraft(entity: EntityResponse, configuration: Record<string, unknown>, changedSettings = ['columns']) {
      return mountEntityFormDialog({ mode: 'edit', entity, draft: { configuration, changedSettings } })
    }

    it.each<[string, EntityResponse, Record<string, unknown>]>([
      ['an entity with another source', createEntity('place', savedPlace), placeDraft],
      [
        'an SQL query',
        createEntity('place', {
          type: 'sql',
          public_id: 'place_id',
          data_source: 'survey',
          query: 'select a from t',
          keys: ['a'],
          columns: ['a'],
          check_column_names: false,
        }),
        {
          type: 'sql',
          public_id: 'place_id',
          data_source: 'survey',
          query: 'select a, b\nfrom t',
          keys: ['a'],
          columns: ['a', 'b'],
          check_column_names: false,
          filters: [{ type: 'query', query: 'b > 1' }],
        },
      ],
      [
        'fixed values',
        createEntity('method', { ...fixedEntity.entity_data, columns: ['label', 'created_at'] }),
        {
          ...fixedEntity.entity_data,
          columns: ['label', 'created_at'],
          column_types: { label: 'string', created_at: 'string' },
          extra_columns: { origin: 'survey' },
        },
      ],
      [
        'merged branches',
        mergedEntity,
        {
          ...mergedEntity.entity_data,
          branches: [{ name: 'abundance', source: 'abundance_source', keys: ['sample_name'] }],
          drop_duplicates: ['sample_name'],
          check_functional_dependency: false,
        },
      ],
    ])('saves exactly the draft of %s, and only after a click on Save', async (_label, entity, draft) => {
      const wrapper = openDraft(entity, draft)
      await flushPromises()
      await nextTick()

      expect(findSaveButton(wrapper).element.disabled).toBe(false)
      expect(mockState.update).not.toHaveBeenCalled()

      expect(await saveAndRead(wrapper)).toEqual(draft)
      expect(mockState.update.mock.calls[0]![0]).toBe(entity.name)
      expect(findSaveButton(wrapper).element.disabled).toBe(true)
    })

    it('shows the draft in the YAML tab and keeps it after the visit', async () => {
      const wrapper = openDraft(createEntity('place', savedPlace), placeDraft)
      await flushPromises()

      expect(await readYaml(wrapper)).toEqual(placeDraft)
      await openTab(wrapper, 'basic')

      expect(await saveAndRead(wrapper)).toEqual(placeDraft)
    })

    it('says that the change is not saved and which settings it has', async () => {
      const wrapper = openDraft(createEntity('place', savedPlace), placeDraft, ['source', 'extra_columns'])
      await flushPromises()

      expect(wrapper.get('[data-testid="draft-notice"]').text().replace(/\s+/g, ' ')).toBe(
        'Suggested by the Advisor and not saved yet. Changed: source, extra_columns. Review the change before you save it.'
      )
      await wrapper.setProps({ draft: null })
      expect(wrapper.find('[data-testid="draft-notice"]').exists()).toBe(false)
    })

    it('asks before closing, and shows the saved entity when it is opened again', async () => {
      const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false)
      const wrapper = openDraft(createEntity('place', savedPlace), placeDraft)
      await flushPromises()
      const closeButton = wrapper.findAll('button').find((button) => button.text().trim() === 'Close')!

      await closeButton.trigger('click')
      expect(confirm).toHaveBeenCalledTimes(1)
      expect(wrapper.emitted('update:modelValue')).toBeUndefined()

      confirm.mockReturnValue(true)
      await closeButton.trigger('click')
      expect(wrapper.emitted('update:modelValue')).toEqual([[false]])
      confirm.mockRestore()
      wrapper.unmount()

      const reopened = mountEntityFormDialog({ mode: 'edit', entity: createEntity('place', savedPlace), draft: null })
      await flushPromises()
      expect(await readYaml(reopened)).toEqual(savedPlace)
      expect(findSaveButton(reopened).element.disabled).toBe(true)
      expect(reopened.find('[data-testid="draft-notice"]').exists()).toBe(false)
      expect(mockState.update).not.toHaveBeenCalled()
    })
  })
})
