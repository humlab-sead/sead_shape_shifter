import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { nextTick, ref } from 'vue'
import { createPinia } from 'pinia'
import { createVuetify } from 'vuetify'
import * as components from 'vuetify/components'
import * as directives from 'vuetify/directives'

import ProjectDetailView from '../ProjectDetailView.vue'
import { useAdvisorStore } from '@/stores/advisor'
import type { ValidationResult } from '@/types'

const mockGraphState = vi.hoisted(() => {
  const removeNodeClass = vi.fn()
  const removeEdgeClass = vi.fn()
  const addRelatedBranchNodeClass = vi.fn()
  const addRelatedBranchEdgeClass = vi.fn()

  return {
    capturedOptions: null as any,
    removeNodeClass,
    removeEdgeClass,
    addRelatedBranchNodeClass,
    addRelatedBranchEdgeClass,
    render: vi.fn(),
    fit: vi.fn(),
    zoomIn: vi.fn(),
    zoomOut: vi.fn(),
    reset: vi.fn(),
    exportPNG: vi.fn(),
    getCurrentPositions: vi.fn(() => ({})),
    fetchDependencies: vi.fn(async () => undefined),
    fetchEntities: vi.fn(async () => undefined),
    validate: vi.fn(
      async (_name: string): Promise<ValidationResult> => ({
        is_valid: true,
        errors: [],
        warnings: [],
        info: [],
        error_count: 0,
        warning_count: 0,
      })
    ),
    validateEntity: vi.fn(async () => undefined),
    previewEntity: vi.fn(async () => null),
    selectProject: vi.fn(async () => undefined),
    clearProjectError: vi.fn(),
    fetchBackups: vi.fn(async () => undefined),
    restore: vi.fn(async () => undefined),
    createEntity: vi.fn(async () => undefined),
    updateEntity: vi.fn(async () => undefined),
    startSession: vi.fn(async () => undefined),
    getLayout: vi.fn(async () => ({ layout: {}, has_custom_layout: false })),
    getNote: vi.fn(async () => ({ note: '', has_note: false })),
    removeNote: vi.fn(async () => ({ has_note: false })),
    setNote: vi.fn(async () => ({ has_note: false })),
  }
})

const mockProjectState = vi.hoisted(() => ({
  selectedProjectRef: null as any,
  refreshProject: vi.fn(async () => undefined),
  getRawYaml: vi.fn(async () => ({ yaml_content: 'metadata: {}\nentities: {}\n' })),
  getTargetModelYaml: vi.fn(async () => ({ yaml_content: 'model: {}\nentities: {}\n' })),
  updateRawYaml: vi.fn(),
  updateTargetModelYaml: vi.fn(),
}))

const mockTaskStatusState = vi.hoisted(() => ({
  error: null as string | null,
  initialize: vi.fn(async () => undefined),
}))

const mockAdvisorState = vi.hoisted(() => ({
  getStatus: vi.fn(async () => ({ enabled: false })),
}))

vi.mock('@/api/advisor', () => ({ advisorApi: mockAdvisorState }))

const mockRouter = vi.hoisted(() => ({
  push: vi.fn(),
  replace: vi.fn(),
  currentRoute: { value: { name: 'project-detail' } },
}))

vi.mock('vue-router', () => ({
  useRoute: () => ({ params: { name: 'arbodat' }, query: {} }),
  useRouter: () => mockRouter,
}))

vi.mock('@/composables', async () => {
  const vue = await import('vue')

  const selectedProject = vue.ref({ metadata: {}, options: {} })
  mockProjectState.selectedProjectRef = selectedProject

  return {
    useProjects: () => ({
      selectedProject,
      loading: vue.ref(false),
      error: vue.ref(null),
      backups: vue.ref([]),
      select: mockGraphState.selectProject,
      refresh: mockProjectState.refreshProject,
      clearError: mockGraphState.clearProjectError,
      fetchBackups: mockGraphState.fetchBackups,
      restore: mockGraphState.restore,
    }),
    useEntities: () => ({
      entityCount: vue.ref(2),
      entities: vue.ref([
        { name: 'analysis_entity', entity_data: { type: 'merged', public_id: 'analysis_entity_id' }, etag: '1' },
        { name: 'abundance_source', entity_data: { type: 'entity', public_id: 'abundance_id' }, etag: '2' },
      ]),
      fetch: mockGraphState.fetchEntities,
    }),
    useDependencies: () => ({
      dependencyGraph: vue.ref({
        nodes: [
          { name: 'analysis_entity', depends_on: ['abundance_source'], depth: 1, type: 'merged' },
          { name: 'abundance_source', depends_on: [], depth: 0, type: 'entity' },
        ],
        edges: [
          {
            source: 'abundance_source',
            target: 'analysis_entity',
            type: 'provides',
            label: 'abundance',
            branch_name: 'abundance',
            is_branch_dependency: true,
          },
        ],
        has_cycles: false,
        cycles: [],
        topological_order: ['abundance_source', 'analysis_entity'],
        source_nodes: [{ name: 'survey_db', type: 'datasource' }],
        source_edges: [],
      }),
      loading: vue.ref(false),
      error: vue.ref(null),
      hasCircularDependencies: vue.ref(false),
      cycles: vue.ref([]),
      statistics: vue.ref({ nodeCount: 2, edgeCount: 1, sourceNodeCount: 0, sourceEdgeCount: 0 }),
      fetch: mockGraphState.fetchDependencies,
      isInCycle: vi.fn(() => false),
      clearError: vi.fn(),
    }),
    useValidation: () => ({
      validationResult: vue.ref(null),
      loading: vue.ref(false),
      hasErrors: vue.ref(false),
      hasWarnings: vue.ref(false),
      errorCount: vue.ref(0),
      warningCount: vue.ref(0),
      validate: mockGraphState.validate,
      validateEntity: mockGraphState.validateEntity,
    }),
    useCytoscape: (options: any) => {
      mockGraphState.capturedOptions = options

      const fakeNodeCollection = Object.assign(
        [
          {
            id: () => 'analysis_entity',
            addClass: vi.fn(),
            removeClass: vi.fn(),
          },
        ],
        {
          removeClass: mockGraphState.removeNodeClass,
        }
      )

      const fakeBranchEdges = {
        addClass: mockGraphState.addRelatedBranchEdgeClass,
        sources: () => ({ addClass: mockGraphState.addRelatedBranchNodeClass }),
      }

      const fakeCy = {
        nodes: () => fakeNodeCollection,
        edges: () => ({
          removeClass: mockGraphState.removeEdgeClass,
          filter: () => fakeBranchEdges,
        }),
        getElementById: () => ({
          length: 1,
          data: (key: string) => (key === 'type' ? 'merged' : null),
        }),
      }

      return {
        cy: vue.ref(fakeCy),
        fit: mockGraphState.fit,
        zoomIn: mockGraphState.zoomIn,
        zoomOut: mockGraphState.zoomOut,
        reset: mockGraphState.reset,
        render: mockGraphState.render,
        exportPNG: mockGraphState.exportPNG,
        getCurrentPositions: mockGraphState.getCurrentPositions,
      }
    },
  }
})

vi.mock('@/composables/useDataValidation', () => ({
  useDataValidation: () => ({
    loading: ref(false),
    result: ref(null),
    validateData: vi.fn(async () => undefined),
    previewFixes: vi.fn(async () => undefined),
    applyFixes: vi.fn(async () => undefined),
    autoFixableIssues: ref([]),
  }),
}))

vi.mock('@/composables/useConformanceValidation', () => ({
  useConformanceValidation: () => ({
    loading: ref(false),
    result: ref(null),
    validateConformance: vi.fn(async () => undefined),
  }),
}))

vi.mock('@/composables/useEntityPreview', () => ({
  useEntityPreview: () => ({
    previewEntity: mockGraphState.previewEntity,
  }),
}))

vi.mock('@/composables/useSession', () => ({
  useSession: () => ({
    startSession: mockGraphState.startSession,
  }),
}))

vi.mock('@/stores', () => ({
  useProjectStore: () => ({}),
}))

const mockEntityState = vi.hoisted(() => ({ store: null as any }))

vi.mock('@/stores/entity', async () => {
  const vue = await import('vue')

  return {
    useEntityStore: () => {
      mockEntityState.store = vue.reactive({
        entities: [
          { name: 'analysis_entity', entity_data: { type: 'merged' }, etag: 'etag-1' },
          { name: 'abundance_source', entity_data: { type: 'entity' }, etag: 'etag-2' },
        ],
        entityByName: (name: string) => mockEntityState.store.entities.find((entity: any) => entity.name === name),
        showEditorOverlay: false,
        overlayEntityName: null,
        overlayInitialTab: 'form',
        overlayDraft: null,
        openEditorOverlay: vi.fn(),
        closeEditorOverlay: vi.fn(),
        createEntity: mockGraphState.createEntity,
        updateEntity: mockGraphState.updateEntity,
        deleteEntity: vi.fn(async () => undefined),
      })
      return mockEntityState.store
    },
  }
})

vi.mock('@/stores/taskStatus', () => ({
  useTaskStatusStore: () => ({
    taskStatus: {
      completion_stats: {
        total: 0,
        done: 0,
        ignored: 0,
        todo: 0,
        required_total: 0,
        required_done: 0,
        required_todo: 0,
        completion_percentage: 0,
      },
    },
    getEntityStatus: vi.fn(() => null),
    refresh: vi.fn(async () => undefined),
    initialize: mockTaskStatusState.initialize,
    setEntityHasNote: vi.fn(),
    markComplete: vi.fn(async () => true),
    markIgnored: vi.fn(async () => true),
    markOngoing: vi.fn(async () => true),
    resetStatus: vi.fn(async () => true),
    markTodo: vi.fn(async () => true),
    error: mockTaskStatusState.error,
  }),
}))

vi.mock('@/api', () => ({
  api: {
    projects: {
      getLayout: mockGraphState.getLayout,
      saveLayout: vi.fn(async () => undefined),
      clearLayout: vi.fn(async () => undefined),
      getRawYaml: mockProjectState.getRawYaml,
      updateRawYaml: mockProjectState.updateRawYaml,
      getTargetModelYaml: mockProjectState.getTargetModelYaml,
      updateTargetModelYaml: mockProjectState.updateTargetModelYaml,
      downloadTargetModelDocs: vi.fn(async () => new Blob()),
    },
    tasks: {
      initialize: vi.fn(async () => ({ created: 0 })),
      getNote: mockGraphState.getNote,
      removeNote: mockGraphState.removeNote,
      setNote: mockGraphState.setNote,
    },
  },
}))

const vuetify = createVuetify({ components, directives })

function mountProjectDetailView() {
  return mount(ProjectDetailView, {
    global: {
      plugins: [vuetify, createPinia()],
      stubs: {
        VTabs: { template: '<div><slot /></div>' },
        VTab: { template: '<button type="button"><slot /></button>' },
        VWindow: { template: '<div><slot /></div>' },
        VWindowItem: { template: '<div><slot /></div>' },
        VNavigationDrawer: { template: '<aside data-testid="navigation-drawer"><slot /></aside>' },
        VProgressCircular: { template: '<div data-testid="progress-circular" />' },
        AdvisorDrawer: {
          name: 'AdvisorDrawer',
          props: ['modelValue', 'hasUnsavedChanges'],
          emits: ['open-suggestion'],
          template: '<div data-testid="advisor-drawer" />',
        },
        EntityListCard: {
          name: 'EntityListCard',
          props: ['projectName', 'entityToEdit', 'entityEditFocus', 'advisorEnabled'],
          emits: ['ask-advisor'],
          template: '<div data-testid="entity-list-card" />',
        },
        EntityFormDialog: {
          name: 'EntityFormDialog',
          props: ['entity', 'draft'],
          emits: ['saved'],
          template: '<div data-testid="entity-form-dialog" />',
        },
        ValidationPanel: {
          name: 'ValidationPanel',
          props: ['advisorEnabled'],
          emits: ['open-entity', 'ask-advisor'],
          template:
            "<button data-testid=\"validation-panel\" @click=\"$emit('open-entity', 'sample', { field: 'columns', column: 'dataset_id' })\" />",
        },
        PreviewFixesModal: { template: '<div data-testid="preview-fixes-modal" />' },
        ProjectDataSources: { template: '<div data-testid="project-data-sources" />' },
        SessionIndicator: { template: '<div data-testid="session-indicator" />' },
        CircularDependencyAlert: { template: '<div data-testid="circular-dependency-alert" />' },
        GraphNodeContextMenu: { template: '<div data-testid="graph-context-menu" />' },
        TaskFilterDropdown: { template: '<div data-testid="task-filter-dropdown" />' },
        GraphDisplayOptionsDropdown: { template: '<div data-testid="graph-display-options" />' },
        GraphLayoutDropdown: { template: '<div data-testid="graph-layout-dropdown" />' },
        ReconciliationView: { template: '<div data-testid="reconciliation-view" />' },
        MetadataEditor: { template: '<div data-testid="metadata-editor" />' },
        YamlEditor: {
          props: { readonly: Boolean },
          template: '<div data-testid="yaml-editor" :data-readonly="readonly ? \'true\' : \'false\'" />',
        },
        MonacoTextEditor: { template: '<div data-testid="monaco-text-editor" />' },
        ExecuteDialog: { template: '<div data-testid="execute-dialog" />' },
        IngesterForm: { template: '<div data-testid="ingester-form" />' },
        ProjectFileUploadCard: { template: '<div data-testid="project-file-upload" />' },
      },
    },
  })
}

describe('ProjectDetailView', () => {
  beforeEach(() => {
    const values = new Map<string, string>()
    const localStorageMock: Storage = {
      get length() {
        return values.size
      },
      clear: () => values.clear(),
      getItem: (key) => values.get(key) ?? null,
      key: (index) => Array.from(values.keys())[index] ?? null,
      removeItem: (key) => {
        values.delete(key)
      },
      setItem: (key, value) => {
        values.set(key, String(value))
      },
    }
    Object.defineProperty(window, 'localStorage', { configurable: true, value: localStorageMock })
    window.localStorage.clear()
    window.localStorage.setItem('shapeshifter.graph.colorBy.arbodat', 'type')
    mockProjectState.selectedProjectRef.value = { metadata: {}, options: {} }
    mockTaskStatusState.error = null
    mockTaskStatusState.initialize.mockClear()
    mockRouter.push.mockClear()
    mockGraphState.startSession.mockReset()
    mockGraphState.createEntity.mockClear()
    mockGraphState.updateEntity.mockClear()
    mockAdvisorState.getStatus.mockReset()
    mockAdvisorState.getStatus.mockResolvedValue({ enabled: false })
    mockGraphState.validate.mockReset()
    mockProjectState.refreshProject.mockReset()
    mockProjectState.getRawYaml.mockReset()
    mockProjectState.getRawYaml.mockResolvedValue({ yaml_content: 'metadata: {}\nentities: {}\n' })
    mockProjectState.updateRawYaml.mockReset()
    mockProjectState.updateTargetModelYaml.mockReset()
    mockProjectState.getTargetModelYaml.mockReset()
    mockProjectState.getTargetModelYaml.mockResolvedValue({ yaml_content: 'model: {}\nentities: {}\n' })
    mockGraphState.capturedOptions = null
    mockGraphState.removeNodeClass.mockReset()
    mockGraphState.removeEdgeClass.mockReset()
    mockGraphState.addRelatedBranchNodeClass.mockReset()
    mockGraphState.addRelatedBranchEdgeClass.mockReset()
    mockGraphState.render.mockReset()
    mockGraphState.getNote.mockClear()
    mockGraphState.removeNote.mockReset()
    mockGraphState.setNote.mockReset()
  })

  it('places the entity count beside the project name', async () => {
    const wrapper = mountProjectDetailView()
    await flushPromises()

    const titleRow = wrapper.get('h1').element.parentElement
    expect(titleRow?.classList.contains('d-flex')).toBe(true)
    expect(titleRow?.textContent).toContain('2 entities')
  })

  it('captures graph options and opens the details drawer on node click', async () => {
    const wrapper = mountProjectDetailView()

    await flushPromises()
    ;(wrapper.vm as any).colorByMode = 'type'
    await flushPromises()

    expect(mockGraphState.capturedOptions).toBeTruthy()

    await mockGraphState.capturedOptions.onNodeClick('analysis_entity')
    await flushPromises()

    expect((wrapper.vm as any).selectedNode).toBe('analysis_entity')
    expect((wrapper.vm as any).showDetailsDrawer).toBe(true)
  })

  it('reloads raw project yaml when the selected project changes after yaml was loaded', async () => {
    const wrapper = mountProjectDetailView()

    await flushPromises()
    mockProjectState.getRawYaml.mockClear()
    ;(wrapper.vm as any).rawYamlContent = 'stale yaml'
    ;(wrapper.vm as any).originalYamlContent = 'stale yaml'
    ;(wrapper.vm as any).yamlHasChanges = false

    mockProjectState.selectedProjectRef.value = { metadata: { name: 'arbodat' }, options: {}, entities: {} }
    await nextTick()
    await flushPromises()

    expect(mockProjectState.getRawYaml).toHaveBeenCalledWith('arbodat')
  })

  describe.each([
    {
      file: 'project file',
      fields: {
        text: 'rawYamlContent',
        original: 'originalYamlContent',
        changed: 'yamlHasChanges',
        error: 'yamlError',
      },
      save: 'handleSaveYaml',
      update: mockProjectState.updateRawYaml,
    },
    {
      file: 'target model file',
      fields: {
        text: 'targetModelYamlContent',
        original: 'originalTargetModelYamlContent',
        changed: 'targetModelYamlHasChanges',
        error: 'targetModelYamlError',
      },
      save: 'handleSaveTargetModelYaml',
      update: mockProjectState.updateTargetModelYaml,
    },
  ])('saving the $file', ({ fields, save, update }) => {
    async function mountWithEdit() {
      const wrapper = mountProjectDetailView()
      await flushPromises()
      const vm = wrapper.vm as any
      vm[fields.original] = 'loaded'
      vm[fields.text] = 'edited'
      vm[fields.changed] = true
      return vm
    }

    it('sends the loaded text together with the edited text', async () => {
      const vm = await mountWithEdit()

      await vm[save]()

      expect(update).toHaveBeenCalledWith('arbodat', 'edited', 'loaded')
      expect(vm[fields.original]).toBe('edited')
      expect(vm[fields.changed]).toBe(false)
    })

    it('keeps the edited text and shows the reason when the save is refused', async () => {
      const vm = await mountWithEdit()
      update.mockRejectedValue(
        Object.assign(new Error('Request failed with status code 409'), {
          isAxiosError: true,
          response: {
            status: 409,
            data: {
              detail: {
                error_type: 'ResourceConflictError',
                message: 'The file has changed.',
                tips: [],
                recoverable: true,
              },
            },
          },
        })
      )

      await vm[save]()

      expect(vm[fields.error]).toBe('The file has changed.')
      expect(vm[fields.text]).toBe('edited')
      expect(vm[fields.original]).toBe('loaded')
      expect(vm[fields.changed]).toBe(true)
    })

    it('keeps text typed during the save as an unsaved change', async () => {
      const vm = await mountWithEdit()
      update.mockImplementation(async () => {
        vm[fields.text] = 'edited more'
      })

      await vm[save]()

      expect(vm[fields.original]).toBe('edited')
      expect(vm[fields.text]).toBe('edited more')
      expect(vm[fields.changed]).toBe(true)
    })
  })

  it('opens the entity with the column focus from a validation issue', async () => {
    const wrapper = mountProjectDetailView()

    await flushPromises()
    await wrapper.get('[data-testid="validation-panel"]').trigger('click')

    const card = wrapper.findComponent({ name: 'EntityListCard' })
    expect(card.props('entityToEdit')).toBe('sample')
    expect(card.props('entityEditFocus')).toEqual({ field: 'columns', column: 'dataset_id' })
  })

  it('mounts tabs that load data only after they are first opened', async () => {
    const wrapper = mountProjectDetailView()
    await flushPromises()

    const gatedTabs = [
      ['reconciliation', 'reconciliation-view'],
      ['data-sources', 'project-data-sources'],
      ['metadata', 'metadata-editor'],
      ['files', 'project-file-upload'],
      ['dispatch', 'ingester-form'],
    ] as const

    for (const [, testId] of gatedTabs) {
      expect(wrapper.find(`[data-testid="${testId}"]`).exists()).toBe(false)
    }

    for (const [tab, testId] of gatedTabs) {
      ;(wrapper.vm as any).activeTab = tab
      await nextTick()
      expect(wrapper.find(`[data-testid="${testId}"]`).exists()).toBe(true)
    }
  })

  it('renders load-time normalization warnings from the selected project', async () => {
    mockProjectState.selectedProjectRef.value = {
      metadata: { name: 'arbodat' },
      options: {},
      entities: {},
      load_warnings: ["Entity 'method', row 1, column 'method_id': normalized '53' to 53 (int)"],
    }

    const wrapper = mountProjectDetailView()

    await flushPromises()

    expect(wrapper.text()).toContain('Load-Time Normalizations Detected')
    expect(wrapper.text()).toContain('They are replaced the next time you open and save the entity named below.')
    expect(wrapper.text()).not.toContain('Save the project')
    expect(wrapper.text()).toContain("Entity 'method', row 1, column 'method_id': normalized '53' to 53 (int)")
  })

  // The editors save their own changes. A project-wide save could only write this page's older copy of the options.
  it('has no project-wide save button in the header', async () => {
    const wrapper = mountProjectDetailView()
    await flushPromises()

    expect(wrapper.text()).toContain('Backups')
    expect(wrapper.text()).not.toContain('Save Changes')
  })

  it('saves a graph quick edit without a project save', async () => {
    const wrapper = mountProjectDetailView()
    await flushPromises()
    const view = wrapper.vm as any
    view.selectedNode = 'analysis_entity'
    view.drawerYamlContent = 'type: entity\n'

    await view.handleSaveQuickEdit()

    expect(mockGraphState.updateEntity).toHaveBeenCalledWith('arbodat', 'analysis_entity', {
      entity_data: { type: 'entity' },
    })
    expect(view.successMessage).toBe("Entity 'analysis_entity' saved successfully")
  })

  it('saves a duplicated entity without a project save', async () => {
    const wrapper = mountProjectDetailView()
    await flushPromises()
    const view = wrapper.vm as any

    await view.handleContextMenuDuplicate('analysis_entity')

    expect(mockGraphState.createEntity).toHaveBeenCalledWith(
      'arbodat',
      expect.objectContaining({ name: 'analysis_entity_copy' })
    )
    expect(view.successMessage).toBe('Entity "analysis_entity_copy" created from "analysis_entity"')
  })

  it('renders project load errors with their suggested fixes', async () => {
    mockProjectState.selectedProjectRef.value = {
      metadata: { name: 'arbodat' },
      options: {},
      entities: {},
      load_errors: [
        {
          severity: 'error',
          code: 'FIXED_ENTITY_VALUE_INVALID',
          message: "Entity 'method' has invalid fixed-entity values.",
          suggestion: 'Correct the invalid value or change the declared column type.',
        },
      ],
    }

    const wrapper = mountProjectDetailView()
    await flushPromises()

    expect(wrapper.text()).toContain('Project Load Errors')
    expect(wrapper.text()).toContain("Entity 'method' has invalid fixed-entity values.")
    expect(wrapper.text()).toContain('Correct the invalid value or change the declared column type.')
  })

  it('renders task status errors', async () => {
    mockTaskStatusState.error = 'Could not load task status. Check the project configuration.'

    const wrapper = mountProjectDetailView()
    await flushPromises()

    expect(wrapper.text()).toContain('Task Status Unavailable')
    expect(wrapper.text()).toContain('Could not load task status. Check the project configuration.')
  })

  it('shows validation errors instead of a success notification', async () => {
    mockGraphState.validate.mockResolvedValue({
      is_valid: false,
      errors: [
        {
          severity: 'error',
          message: 'Target model could not be loaded.',
          suggestion: 'Check the configured target-model path.',
        },
      ],
      warnings: [],
      info: [],
      error_count: 1,
      warning_count: 0,
    })

    const wrapper = mountProjectDetailView()
    await flushPromises()
    await (wrapper.vm as any).handleValidate()
    await flushPromises()

    expect((wrapper.vm as any).showErrorSnackbar).toBe(true)
    expect((wrapper.vm as any).errorMessage).toBe(
      'Target model could not be loaded. — Check the configured target-model path.'
    )
    expect((wrapper.vm as any).showSuccessSnackbar).toBe(false)
  })

  it('shows the target-model yaml tab for project-local target models', async () => {
    mockProjectState.selectedProjectRef.value = {
      metadata: { name: 'arbodat', target_model: '@load: target-model.yml' },
      options: {},
      entities: {},
    }

    const wrapper = mountProjectDetailView()

    await flushPromises()

    expect(wrapper.text()).toContain('Target Model')
  })

  it('shows shared target-model YAML as read-only and keeps documentation downloads available', async () => {
    mockProjectState.selectedProjectRef.value = {
      metadata: { name: 'arbodat', target_model: '@load: ${GLOBAL_TARGET_MODEL_DIR}/sead_standard_model.yml' },
      options: {},
      entities: {},
    }

    const wrapper = mountProjectDetailView()
    const vm = wrapper.vm as any
    vm.activeYamlSubTab = 'target-model-yaml'

    await nextTick()
    await flushPromises()

    expect(wrapper.text()).toContain('Target Model')
    expect(wrapper.text()).toContain('Download Docs')
    expect(wrapper.text()).toContain('This shared target model is read-only.')
    expect(mockProjectState.getTargetModelYaml).toHaveBeenCalledWith('arbodat')
    expect(wrapper.find('[data-testid="yaml-editor"][data-readonly="true"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="save-target-model-yaml"]').exists()).toBe(false)
  })

  it('hides the target-model yaml tab for unsupported path references', async () => {
    mockProjectState.selectedProjectRef.value = {
      metadata: { name: 'arbodat', target_model: '@load: resources/target_models/sead_standard_model.yml' },
      options: {},
      entities: {},
    }

    const wrapper = mountProjectDetailView()

    await flushPromises()

    expect(wrapper.text()).not.toContain('Target Model')
  })

  it('removes a note when saving content that is blank after trimming', async () => {
    const wrapper = mountProjectDetailView()
    await flushPromises()
    const vm = wrapper.vm as any
    vm.selectedNode = 'analysis_entity'
    vm.drawerNoteContent = ' \n\t '
    vm.drawerOriginalNoteContent = 'Existing note'
    vm.drawerNoteHasChanges = true

    await vm.handleSaveDrawerNote()

    expect(mockGraphState.removeNote).toHaveBeenCalledWith('arbodat', 'analysis_entity')
    expect(mockGraphState.setNote).not.toHaveBeenCalled()
    expect(vm.drawerNoteContent).toBe('')
    expect(vm.drawerOriginalNoteContent).toBe('')
    expect(vm.drawerNoteHasChanges).toBe(false)
  })

  it('hides the Advisor when it is not enabled', async () => {
    const wrapper = mountProjectDetailView()
    await flushPromises()

    expect(mockAdvisorState.getStatus).toHaveBeenCalledWith('arbodat')
    expect(wrapper.find('[data-testid="advisor-button"]').exists()).toBe(false)
    expect(wrapper.find('[data-testid="advisor-drawer"]').exists()).toBe(false)
    expect(wrapper.getComponent({ name: 'ValidationPanel' }).props('advisorEnabled')).toBe(false)
    expect(wrapper.getComponent({ name: 'EntityListCard' }).props('advisorEnabled')).toBe(false)

    await mockGraphState.capturedOptions.onNodeClick('analysis_entity')
    await flushPromises()
    expect(wrapper.find('[data-testid="details-ask-advisor"]').exists()).toBe(false)
  })

  it('opens either the Advisor or the entity details, not both', async () => {
    mockAdvisorState.getStatus.mockResolvedValue({ enabled: true })
    const wrapper = mountProjectDetailView()
    await flushPromises()
    const advisor = wrapper.getComponent({ name: 'AdvisorDrawer' })
    expect(advisor.props('modelValue')).toBe(false)

    await wrapper.get('[data-testid="advisor-button"]').trigger('click')
    expect(advisor.props('modelValue')).toBe(true)

    await mockGraphState.capturedOptions.onNodeClick('analysis_entity')
    await flushPromises()
    expect((wrapper.vm as any).showDetailsDrawer).toBe(true)
    expect(advisor.props('modelValue')).toBe(false)

    await wrapper.get('[data-testid="advisor-button"]').trigger('click')
    expect((wrapper.vm as any).showDetailsDrawer).toBe(false)
    expect(advisor.props('modelValue')).toBe(true)
  })

  it('opens the Advisor with the validation message or entity that the user asks about', async () => {
    mockAdvisorState.getStatus.mockResolvedValue({ enabled: true })
    const wrapper = mountProjectDetailView()
    await flushPromises()
    const store = useAdvisorStore()
    const advisor = wrapper.getComponent({ name: 'AdvisorDrawer' })
    const panel = wrapper.getComponent({ name: 'ValidationPanel' })
    const list = wrapper.getComponent({ name: 'EntityListCard' })
    expect([panel.props('advisorEnabled'), list.props('advisorEnabled')]).toEqual([true, true])
    const message = { severity: 'error', entity: 'sample', message: 'No keys' }

    await panel.vm.$emit('ask-advisor', message)
    await nextTick()
    expect(advisor.props('modelValue')).toBe(true)
    expect(store.selection).toEqual({ kind: 'message', message })

    // The chat is already open, so only the selected item changes.
    await list.vm.$emit('ask-advisor', 'analysis_entity')
    await nextTick()
    expect(advisor.props('modelValue')).toBe(true)
    expect(store.selection).toEqual({ kind: 'entity', entityName: 'analysis_entity' })
    expect(list.props('entityToEdit')).toBeNull()
  })

  describe('a suggested change', () => {
    const suggestion = {
      entity_name: 'analysis_entity',
      base_etag: 'etag-1',
      configuration: { type: 'merged', keys: ['sample_name'] },
      changed_settings: ['keys'],
    }

    async function openSuggestion() {
      mockAdvisorState.getStatus.mockResolvedValue({ enabled: true })
      const wrapper = mountProjectDetailView()
      await flushPromises()
      mockGraphState.fetchEntities.mockClear()

      await wrapper.getComponent({ name: 'AdvisorDrawer' }).vm.$emit('open-suggestion', suggestion)
      await flushPromises()
      return wrapper
    }

    afterEach(() => {
      mockGraphState.fetchEntities.mockReset()
      mockGraphState.fetchEntities.mockResolvedValue(undefined)
    })

    it('opens in the editor when the entity has not changed', async () => {
      const wrapper = await openSuggestion()

      expect(mockGraphState.fetchEntities).toHaveBeenCalledTimes(1)
      const open = mockEntityState.store.openEditorOverlay
      const draft = { configuration: suggestion.configuration, changedSettings: ['keys'] }
      expect(open.mock.calls).toEqual([['analysis_entity', 'form', draft]])
      expect((wrapper.vm as any).showErrorSnackbar).toBe(false)

      // An edit in the editor must not change what the chat offers.
      open.mock.calls[0][2].configuration.keys.push('edited')
      expect(suggestion.configuration.keys).toEqual(['sample_name'])
    })

    it('is given to the editor until the entity is saved', async () => {
      const wrapper = await openSuggestion()
      const draft = { configuration: suggestion.configuration, changedSettings: ['keys'] }
      Object.assign(mockEntityState.store, { overlayEntityName: 'analysis_entity', overlayDraft: draft })
      await nextTick()
      const editor = wrapper.getComponent({ name: 'EntityFormDialog' })
      expect([editor.props('entity').name, editor.props('draft')]).toEqual(['analysis_entity', draft])

      await editor.vm.$emit('saved', 'analysis_entity')
      await flushPromises()

      expect(editor.props('draft')).toBeNull()
    })

    it.each([
      ['was changed', (entities: any[]) => entities.map((entity) => ({ ...entity, etag: 'new' }))],
      ['was deleted', (entities: any[]) => entities.slice(1)],
    ])('is not opened when the entity %s', async (_label, change) => {
      const changeEntities = async () => {
        if (mockEntityState.store) mockEntityState.store.entities = change(mockEntityState.store.entities)
        return undefined
      }
      mockGraphState.fetchEntities.mockImplementation(changeEntities)

      const wrapper = await openSuggestion()

      expect(mockEntityState.store.openEditorOverlay).not.toHaveBeenCalled()
      expect((wrapper.vm as any).showErrorSnackbar).toBe(true)
      expect((wrapper.vm as any).errorMessage).toBe(
        'The entity has changed since this suggestion. Ask the Advisor again.'
      )
    })

    it('is not opened when the entities cannot be loaded', async () => {
      mockAdvisorState.getStatus.mockResolvedValue({ enabled: true })
      const wrapper = mountProjectDetailView()
      await flushPromises()
      mockGraphState.fetchEntities.mockRejectedValue(new Error('The server does not answer'))

      await wrapper.getComponent({ name: 'AdvisorDrawer' }).vm.$emit('open-suggestion', suggestion)
      await flushPromises()

      expect(mockEntityState.store.openEditorOverlay).not.toHaveBeenCalled()
      expect((wrapper.vm as any).showErrorSnackbar).toBe(true)
      expect((wrapper.vm as any).errorMessage).toBe('The server does not answer')
    })
  })

  it('opens the Advisor from the entity details, but not for a data source', async () => {
    mockAdvisorState.getStatus.mockResolvedValue({ enabled: true })
    const wrapper = mountProjectDetailView()
    await flushPromises()

    await mockGraphState.capturedOptions.onNodeClick('survey_db')
    await flushPromises()
    expect(wrapper.find('[data-testid="details-ask-advisor"]').exists()).toBe(false)

    await mockGraphState.capturedOptions.onNodeClick('analysis_entity')
    await flushPromises()
    const button = wrapper.get('[data-testid="details-ask-advisor"]')
    expect(button.attributes('aria-label')).toBe('Ask the Advisor about analysis_entity')
    await button.trigger('click')

    expect(useAdvisorStore().selection).toEqual({ kind: 'entity', entityName: 'analysis_entity' })
    expect(wrapper.getComponent({ name: 'AdvisorDrawer' }).props('modelValue')).toBe(true)
    expect((wrapper.vm as any).showDetailsDrawer).toBe(false)
  })

  it.each([
    ['nothing', false],
    ['the YAML tab', true],
  ])('tells the Advisor about unsaved changes in %s', async (_name, inYaml) => {
    mockAdvisorState.getStatus.mockResolvedValue({ enabled: true })
    const wrapper = mountProjectDetailView()
    await flushPromises()
    ;(wrapper.vm as any).yamlHasChanges = inYaml
    await nextTick()

    expect(wrapper.getComponent({ name: 'AdvisorDrawer' }).props('hasUnsavedChanges')).toBe(inYaml)
  })

  it.each([403, 404])('stays open for a user who cannot edit the project (%s)', async (status) => {
    mockGraphState.startSession.mockRejectedValue(
      Object.assign(new Error('Refused'), { isAxiosError: true, response: { status } })
    )

    const wrapper = mountProjectDetailView()
    await flushPromises()

    expect(mockGraphState.startSession).toHaveBeenCalledWith('arbodat')
    expect(mockRouter.push).not.toHaveBeenCalled()
    expect(mockTaskStatusState.initialize).toHaveBeenCalledWith('arbodat')
    expect(wrapper.get('h1').text()).toBe('arbodat')
  })

  it('returns to the project list when the edit session fails for another reason', async () => {
    mockGraphState.startSession.mockRejectedValue(
      Object.assign(new Error('Server error'), { isAxiosError: true, response: { status: 500 } })
    )

    mountProjectDetailView()
    await flushPromises()

    expect(mockRouter.push).toHaveBeenCalledWith({ name: 'projects' })
  })
})
