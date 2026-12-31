import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createVuetify } from 'vuetify'
import * as components from 'vuetify/components'
import * as directives from 'vuetify/directives'
import { computed, nextTick, reactive, ref, toRefs } from 'vue'
import type { ExportToMappingOutcome } from '@/types'
import type { MappingEntityResponse } from '@/types/reconciliation'

import ReconciliationView from '../ReconciliationView.vue'
import SpecificationsList from '../SpecificationsList.vue'

vi.mock('pinia', async () => {
  const actual = await vi.importActual<typeof import('pinia')>('pinia')

  return {
    ...actual,
    storeToRefs: (store: object) => toRefs(store),
  }
})

const serviceManifest = {
  defaultTypes: [
    { id: 'site', name: 'Site' },
    { id: 'taxon', name: 'Taxon' },
    { id: 'feature_type', name: 'Feature type' },
  ],
  reconciliation: { supportedTypes: ['site', 'feature_type'] },
  extend: { property_settings: [{ name: 'place_name', entity_types: ['site'] }] },
}

const reconciliationStore = reactive({
  reconciliationConfig: {
    version: '3.0',
    service_url: 'http://localhost:8000',
    entities: {
      site: {
        site_code: {
          source: null,
          property_mappings: {},
          remote: { service_type: 'site', columns: [] },
          auto_accept_threshold: 0.95,
          review_threshold: 0.7,
          mapping: [],
        },
      },
    },
  },
  loading: false,
  reconcilableEntities: ['site'],
  previewData: { test_project: { site: { site_code: [] as any[] } } },
  previewErrors: {},
  mappingData: { test_project: { site: null as MappingEntityResponse | null } },
  mappingErrors: {},
  mappingLoading: {},
  specifications: [
    {
      entity_name: 'site',
      has_business_keys: true,
      target_field: 'site_code',
      source: null,
      property_mappings: {},
      remote: { service_type: 'site', columns: [] },
      auto_accept_threshold: 0.95,
      review_threshold: 0.7,
      mapping_count: 2,
      property_mapping_count: 0,
    },
  ],
  getEntityTargets: vi.fn((entityName: string) => {
    if (entityName === 'site') {
      return ['site_code']
    }
    return []
  }),
  autoReconcile: vi.fn(),
  updateMapping: vi.fn(),
  saveEntityResolutionCatalog: vi.fn(),
  checkServiceHealth: vi.fn(async () => ({ status: 'online', service_name: 'reconciliation' })),
  getServiceManifest: vi.fn(async () => serviceManifest),
  loadEntityResolutionCatalog: vi.fn(async () => {}),
  loadSpecifications: vi.fn(async () => {}),
  loadPreviewData: vi.fn(async () => {}),
  getCurationOptions: vi.fn(() => null),
  loadCurationOptions: vi.fn(async () => ({ available: false, columns: [] })),
  loadSelectionCapabilities: vi.fn(),
  browseSelection: vi.fn(),
  searchSelection: vi.fn(),
  loadMappingData: vi.fn(async () => {}),
  deleteReviewDecision: vi.fn(async () => {}),
  deleteMappingEntry: vi.fn(async () => ({ deleted_link: true, deleted_local_only_approval: false })),
  putManualMapping: vi.fn(async () => ({})),
  saveEntityResolutionCatalogRaw: vi.fn(async () => {}),
  exportToMapping: vi.fn(async () => ({
    exported: 2,
    removed: 1,
    exported_local_only_approvals: 1,
    removed_local_only_approvals: 2,
    skipped_manual: 1,
    entity: 'site',
    field: 'site_code',
    outcomes: [] as ExportToMappingOutcome[],
  })),
})

vi.mock('@/stores/reconciliation', () => ({
  useReconciliationStore: () => reconciliationStore,
}))

/** The staged decisions of the stubbed single view. */
const stagedCount = ref(0)
const reviewSaving = ref(false)
const reviewMocks = {
  save: vi.fn(async () => true),
  discardAll: vi.fn(),
  decisionCleared: vi.fn(),
}

vi.mock('js-yaml', () => ({
  default: {
    dump: vi.fn(() => 'version: 2.0'),
  },
}))

const vuetify = createVuetify({ components, directives })

class ResizeObserverMock {
  observe() {}
  unobserve() {}
  disconnect() {}
}

vi.stubGlobal('ResizeObserver', ResizeObserverMock)

async function mountView() {
  const wrapper = mount(ReconciliationView, {
    global: {
      plugins: [vuetify],
      stubs: {
        ReconciliationReview: {
          name: 'ReconciliationReview',
          props: [
            'previewRows',
            'selectionDescriptor',
            'matchEligibility',
            'checkName',
            'toolbarTarget',
            'paneToggleTarget',
          ],
          emits: ['remove-saved-entry', 'manual-link', 'find-candidates'],
          setup(_props: unknown, { expose }: { expose: (value: Record<string, unknown>) => void }) {
            expose({
              unsavedCount: computed(() => stagedCount.value),
              saving: computed(() => reviewSaving.value),
              ...reviewMocks,
            })
          },
          template:
            '<div data-testid="review-stub">' +
            '<button data-testid="open-remove-saved-entry" @click="$emit(\'remove-saved-entry\', previewRows[0])">Remove saved row data</button>' +
            '<button data-testid="review-stub-manual-link" @click="$emit(\'manual-link\', previewRows[0])">Manual link</button>' +
            '<button data-testid="review-stub-find" @click="$emit(\'find-candidates\')">Find</button>' +
            '</div>',
        },
        SpecificationsList: {
          template:
            "<div><button data-testid=\"open-reconcile\" @click=\"$emit('reconcile', 'site', 'site_code')\">Open</button></div>",
        },
        YamlEditor: {
          props: ['mode'],
          template: '<div data-testid="yaml-editor" :data-mode="mode" />',
        },
        VTabs: { template: '<div data-testid="tabs"><slot /></div>' },
        VTab: { template: '<button type="button"><slot /></button>' },
        VWindow: { template: '<div data-testid="window"><slot /></div>' },
        VWindowItem: { template: '<div><slot /></div>' },
        VDialog: {
          props: ['modelValue'],
          template: '<div v-if="modelValue" data-testid="dialog-content"><slot /></div>',
        },
        VSnackbar: {
          props: ['modelValue'],
          template: '<div v-if="modelValue" data-testid="snackbar"><slot /><slot name="actions" /></div>',
        },
      },
    },
    props: {
      projectName: 'test_project',
    },
  })

  await nextTick()
  await nextTick()
  await flushPromises()
  return wrapper
}

describe('ReconciliationView', () => {
  beforeEach(() => {
    reconciliationStore.loading = false
    reconciliationStore.previewData = { test_project: { site: { site_code: [] } } }
    reconciliationStore.previewErrors = {}
    reconciliationStore.specifications = [
      {
        entity_name: 'site',
        has_business_keys: true,
        target_field: 'site_code',
        source: null,
        property_mappings: {},
        remote: { service_type: 'site', columns: [] },
        auto_accept_threshold: 0.95,
        review_threshold: 0.7,
        mapping_count: 2,
        property_mapping_count: 0,
      },
    ]
    reconciliationStore.autoReconcile = vi.fn()
    reconciliationStore.getServiceManifest = vi.fn(async () => serviceManifest)
    reconciliationStore.reconciliationConfig.entities.site.site_code.remote.service_type = 'site'
    reconciliationStore.reconciliationConfig.entities.site.site_code.property_mappings = {}
    reconciliationStore.mappingData = { test_project: { site: null } }
    reconciliationStore.mappingErrors = {}
    reconciliationStore.mappingLoading = {}
    reconciliationStore.loadMappingData = vi.fn(async () => {})
    reconciliationStore.loadPreviewData = vi.fn(async () => {})
    reconciliationStore.getCurationOptions = vi.fn(() => null)
    reconciliationStore.loadCurationOptions = vi.fn(async () => ({ available: false, columns: [] }))
    reconciliationStore.loadSelectionCapabilities = vi.fn()
    reconciliationStore.browseSelection = vi.fn()
    reconciliationStore.searchSelection = vi.fn()
    reconciliationStore.loadEntityResolutionCatalog = vi.fn(async () => {})
    reconciliationStore.deleteReviewDecision = vi.fn(async () => {})
    reconciliationStore.deleteMappingEntry = vi.fn(async () => ({
      deleted_link: true,
      deleted_local_only_approval: false,
    }))
    reconciliationStore.exportToMapping = vi.fn(async () => ({
      exported: 2,
      removed: 1,
      exported_local_only_approvals: 1,
      removed_local_only_approvals: 2,
      skipped_manual: 1,
      entity: 'site',
      field: 'site_code',
      outcomes: [] as ExportToMappingOutcome[],
    }))
    reconciliationStore.putManualMapping = vi.fn(async () => ({}))
    stagedCount.value = 0
    reviewSaving.value = false
    reviewMocks.save.mockReset().mockResolvedValue(true)
    reviewMocks.discardAll.mockReset()
    reviewMocks.decisionCleared.mockReset()
  })

  it('uses reconciliation YAML intelligence for the catalog editor', async () => {
    const wrapper = await mountView()

    expect(wrapper.get('[data-testid="yaml-editor"]').attributes('data-mode')).toBe('reconciliation')
  })

  it('places the service status alongside the tabs, without a specification count', async () => {
    const wrapper = await mountView()
    const tabsRow = wrapper.get('[data-testid="reconciliation-tabs-row"]')

    expect(tabsRow.find('[data-testid="tabs"]').exists()).toBe(true)
    expect(tabsRow.text()).toContain('Online (2 types)')
    expect(wrapper.text()).not.toContain('1 specification')
    expect(wrapper.text()).not.toContain('Entity Reconciliation')
  })

  it('loads the specification list once without waiting for the service health check', async () => {
    const originalHealthCheck = reconciliationStore.checkServiceHealth
    let finishHealthCheck: (value: { status: string; service_name: string }) => void = () => {}
    reconciliationStore.checkServiceHealth = vi.fn(
      () => new Promise<{ status: string; service_name: string }>((resolve) => (finishHealthCheck = resolve))
    )
    reconciliationStore.loadSpecifications = vi.fn(async () => {})

    try {
      await mountView()

      expect(reconciliationStore.loadSpecifications).toHaveBeenCalledTimes(1)
      expect(reconciliationStore.loadSpecifications).toHaveBeenCalledWith('test_project')

      finishHealthCheck({ status: 'online', service_name: 'reconciliation' })
      await flushPromises()
      expect(reconciliationStore.loadSpecifications).toHaveBeenCalledTimes(1)
    } finally {
      reconciliationStore.checkServiceHealth = originalHealthCheck
    }
  })

  it('heads the review tab with the selected entity name', async () => {
    const wrapper = await mountView()
    const specifications = wrapper.get('[data-testid="open-reconcile"]')

    await specifications.trigger('click')
    await nextTick()
    const heading = () => wrapper.get('[data-testid="reconcile-entity-heading"]').text()
    expect(heading()).toBe('SITE')

    const list = wrapper.findComponent(SpecificationsList)
    list.vm.$emit('reconcile', 'sample_feature_type', 'name')
    await nextTick()
    expect(heading()).toBe('SAMPLE FEATURE TYPE')
  })

  it('puts the entity name, actions and save controls in one toolbar', async () => {
    reconciliationStore.previewData = { test_project: { site: { site_code: [{ local_key_value: 'A' }] } } }
    const wrapper = await mountView()

    await wrapper.get('[data-testid="open-reconcile"]').trigger('click')
    await flushPromises()

    const toolbar = wrapper.get('[data-testid="reconcile-toolbar"]')
    for (const id of [
      'reconcile-entity-heading',
      'find-candidates-button',
      'manual-link-open',
      'export-to-mapping-button',
    ]) {
      expect(toolbar.find(`[data-testid="${id}"]`).exists()).toBe(true)
    }
    const target = toolbar.get('[data-testid="reconcile-toolbar-save"]').element
    const toggle = toolbar.get('[data-testid="reconcile-toolbar-pane-toggle"]').element
    const review = wrapper.findComponent({ name: 'ReconciliationReview' })
    expect(review.props('toolbarTarget')).toBe(target)
    expect(review.props('paneToggleTarget')).toBe(toggle)

    // The toolbar follows the order of work: the save controls, then the export of what was saved.
    const exportButton = toolbar.get('[data-testid="export-to-mapping-button"]').element
    const follows = (first: Element, second: Element) =>
      Boolean(first.compareDocumentPosition(second) & Node.DOCUMENT_POSITION_FOLLOWING)
    expect(follows(toolbar.get('[data-testid="manual-link-open"]').element, target)).toBe(true)
    expect(follows(target, exportButton)).toBe(true)
    expect(follows(exportButton, toggle)).toBe(true)
  })

  it('shows the thresholds of the specification in the matching settings', async () => {
    const wrapper = await mountView()
    await wrapper.get('[data-testid="open-reconcile"]').trigger('click')
    await flushPromises()
    expect(document.body.querySelector('[data-testid="matching-settings"]')).toBeNull()

    await wrapper.get('[data-testid="reconcile-toolbar"] [data-testid="matching-settings-open"]').trigger('click')
    await flushPromises()

    const settings = document.body.querySelector('[data-testid="matching-settings"]')!
    expect(settings.textContent).toContain('Review threshold: 70%')
    expect(settings.textContent).toContain('High score: 95%')
    wrapper.unmount()
    document.body.innerHTML = ''
  })

  it('opens the reconciliation help dialog from the review tab', async () => {
    const wrapper = await mountView()

    await wrapper.get('[data-testid="open-reconcile"]').trigger('click')
    await nextTick()
    const helpButton = wrapper.get('[data-testid="reconciliation-help-button"]')
    expect(helpButton.find('.mdi-help-circle-outline').exists()).toBe(true)
    await helpButton.trigger('click')
    await nextTick()

    expect(wrapper.get('[data-testid="reconciliation-help-dialog"]').text()).toContain('Quick workflow')
    expect(wrapper.get('[data-testid="reconciliation-help-dialog"]').text()).toContain(
      'Accepting a candidate does not change the active ID until you use Export to Mapping.'
    )
  })

  it('allows dismissing the candidate search summary', async () => {
    reconciliationStore.autoReconcile = vi.fn().mockResolvedValue({
      proposed: 3,
      unmatched: 1,
      total: 4,
      candidates: {},
      errors: [],
    })
    const wrapper = await mountView()

    await wrapper.get('[data-testid="open-reconcile"]').trigger('click')
    await nextTick()

    await wrapper.get('[data-testid="find-candidates-button"]').trigger('click')
    await flushPromises()
    const searchSummary = wrapper.get('[data-testid="matching-result"]')
    await searchSummary.get('button').trigger('click')
    expect(wrapper.find('[data-testid="matching-result"]').exists()).toBe(false)

    await wrapper.get('[data-testid="find-candidates-button"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-testid="matching-result"]').exists()).toBe(true)
  })

  it('exports accepted links and new-row approvals with separate counts', async () => {
    const wrapper = await mountView()

    await wrapper.get('[data-testid="open-reconcile"]').trigger('click')
    await nextTick()

    const exportButton = wrapper.get('[data-testid="export-to-mapping-button"]')

    await exportButton.trigger('click')
    await flushPromises()

    expect(exportButton.attributes('disabled')).toBeUndefined()
    expect(reconciliationStore.exportToMapping).toHaveBeenCalledWith('test_project', 'site', 'site_code')
    expect(reconciliationStore.loadMappingData).toHaveBeenCalledWith('test_project', 'site', 'site_code')
    expect(wrapper.text()).toContain(
      '2 link(s) exported; 1 stale link(s) removed; 1 New-row approval recorded; ' +
        '2 stale New-row approvals removed; 1 protected link(s) skipped.'
    )
  })

  it('reports per-key rejected and unverified export outcomes', async () => {
    reconciliationStore.exportToMapping = vi.fn(async () => ({
      exported: 1,
      removed: 1,
      exported_local_only_approvals: 0,
      removed_local_only_approvals: 0,
      skipped_manual: 0,
      entity: 'site',
      field: 'site_code',
      outcomes: [
        { local_key_value: 'A', outcome: 'not_found' as const, reason: 'Candidate is absent.' },
        { local_key_value: 'B', outcome: 'unverified' as const, reason: 'Authority Service is offline.' },
      ],
    }))
    const wrapper = await mountView()

    await wrapper.get('[data-testid="open-reconcile"]').trigger('click')
    await wrapper.get('[data-testid="export-to-mapping-button"]').trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('Not exported: A: Candidate is absent.')
    expect(wrapper.text()).toContain('Unverified: B: Authority Service is offline.')
  })

  it('reports successful export when refreshing mapping status fails', async () => {
    reconciliationStore.loadMappingData = vi.fn().mockRejectedValue(new Error('Mapping refresh unavailable'))
    const wrapper = await mountView()

    await wrapper.get('[data-testid="open-reconcile"]').trigger('click')
    await wrapper.get('[data-testid="export-to-mapping-button"]').trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('Export succeeded, but mapping status could not be refreshed')
    expect(wrapper.text()).toContain('Mapping refresh unavailable')
  })

  it('reports an export conflict without showing a successful result', async () => {
    reconciliationStore.exportToMapping = vi.fn().mockRejectedValue({
      response: { data: { detail: { message: 'Another specification owns this key' } } },
    })
    const wrapper = await mountView()

    await wrapper.get('[data-testid="open-reconcile"]').trigger('click')
    await wrapper.get('[data-testid="export-to-mapping-button"]').trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('Reconciliation export failed: Another specification owns this key')
    expect(wrapper.text()).not.toContain('link(s) exported')
  })

  it.each(['', '-1', '007'])('rejects invalid manual target ID "%s"', async (targetId) => {
    const wrapper = await mountView()

    await wrapper.get('[data-testid="open-reconcile"]').trigger('click')
    await nextTick()
    await wrapper.get('[data-testid="manual-link-open"]').trigger('click')
    await nextTick()

    await wrapper.get('[data-testid="manual-link-key"] input').setValue('A/B')
    await wrapper.get('[data-testid="manual-link-target-id"] input').setValue(targetId)
    await wrapper.get('[data-testid="manual-link-submit"]').trigger('click')
    await nextTick()

    expect(reconciliationStore.putManualMapping).not.toHaveBeenCalled()
    expect(wrapper.get('[data-testid="manual-link-error"]').text()).toContain('whole-number target ID, 0 or higher')
  })

  it.each(['0', '12'])('saves a manual sidecar link for an explicit encoded key and target ID %s', async (targetId) => {
    const wrapper = await mountView()

    await wrapper.get('[data-testid="open-reconcile"]').trigger('click')
    await nextTick()
    await wrapper.get('[data-testid="manual-link-open"]').trigger('click')
    await nextTick()

    await wrapper.get('[data-testid="manual-link-key"] input').setValue('A/B')
    await wrapper.get('[data-testid="manual-link-target-id"] input').setValue(targetId)
    await wrapper.get('[data-testid="manual-link-submit"]').trigger('click')
    await flushPromises()

    expect(reconciliationStore.putManualMapping).toHaveBeenCalledWith(
      'test_project',
      'site',
      'A/B',
      Number(targetId),
      undefined,
      'site_code'
    )
    expect(wrapper.text()).toContain('Manual link saved')
  })

  it('cannot clear the decision of a row with grouped rows', async () => {
    reconciliationStore.previewData = {
      test_project: {
        site: {
          site_code: [{ local_key_value: 'A', site_code: 'Same', status: 'rejected', group_child_keys: ['B'] }],
        },
      },
    }
    const wrapper = await mountView()

    await wrapper.get('[data-testid="open-reconcile"]').trigger('click')
    await wrapper.get('[data-testid="open-remove-saved-entry"]').trigger('click')
    await nextTick()

    expect(wrapper.get('[data-testid="remove-decision-grouped"]').text()).toContain('Ungroup them and save')
    expect(wrapper.get('[data-testid="clear-review-decision"]').attributes('disabled')).toBeDefined()
    expect(wrapper.get('[data-testid="clear-both-entries"]').attributes('disabled')).toBeDefined()
  })

  it('shows a sidecar alias and asks for confirmation before deleting a protected one', async () => {
    reconciliationStore.previewData = {
      test_project: {
        site: { site_code: [{ local_key_value: 'A', site_code: 'Same', status: null, parent_key: 'P' }] },
      },
    }
    reconciliationStore.mappingData = {
      test_project: {
        site: {
          entity_name: 'site',
          local_key: 'site_code',
          public_id: 'site_id',
          entity_type: 'primary',
          protection_target_field: 'site_code',
          links: {},
          local_only_approvals: {},
          aliases: {
            A: { parent_key: 'P', owner: { entity_name: 'site', target_field: 'site_code' }, protected: true },
          },
        },
      },
    }
    reconciliationStore.deleteMappingEntry.mockResolvedValueOnce({
      deleted_link: false,
      deleted_local_only_approval: false,
      deleted_alias: true,
    } as any)
    const wrapper = await mountView()

    await wrapper.get('[data-testid="open-reconcile"]').trigger('click')
    await wrapper.get('[data-testid="open-remove-saved-entry"]').trigger('click')
    await nextTick()

    expect(wrapper.get('[data-testid="remove-sidecar-details"]').text()).toContain('grouped under New row P')
    expect(wrapper.get('[data-testid="delete-sidecar-entry"]').attributes('disabled')).toBeDefined()

    await wrapper.get('[data-testid="confirm-protected-sidecar"] input').setValue(true)
    await wrapper.get('[data-testid="delete-sidecar-entry"]').trigger('click')
    await flushPromises()

    expect(reconciliationStore.deleteMappingEntry).toHaveBeenCalledWith('test_project', 'site', 'A', 'site_code', true)
    expect(wrapper.text()).toContain('sidecar mapping deleted')
  })

  it('shows target ID 0 of a saved decision that is being removed', async () => {
    reconciliationStore.previewData = {
      test_project: {
        site: { site_code: [{ local_key_value: 'A', site_code: 'Same', status: 'accepted', target_id: 0 }] },
      },
    }
    const wrapper = await mountView()

    await wrapper.get('[data-testid="open-reconcile"]').trigger('click')
    await wrapper.get('[data-testid="open-remove-saved-entry"]').trigger('click')
    await nextTick()

    expect(wrapper.get('[data-testid="remove-decision-details"]').text()).toContain('Target ID 0')
  })

  it('shows the saved records and clears only the selected review decision', async () => {
    reconciliationStore.previewData = {
      test_project: {
        site: {
          site_code: [
            {
              local_key_value: 'A',
              site_code: 'Same',
              status: 'accepted',
              target_id: 101,
              candidate_id: 'https://w3id.org/sead/id/site/101',
            },
          ],
        },
      },
    }
    reconciliationStore.mappingData = {
      test_project: {
        site: {
          entity_name: 'site',
          local_key: 'site_code',
          public_id: 'site_id',
          entity_type: 'primary',
          protection_target_field: 'site_code',
          links: {
            A: {
              target_id: 101,
              source: 'reconciliation',
              created_at: '2026-10-30T00:00:00Z',
              committed_at: '2026-10-30T00:00:00Z',
              owner: { entity_name: 'site', target_field: 'site_code' },
              created_by: 'reconciliation',
              protected: false,
            },
          },
          local_only_approvals: {},
        },
      },
    }
    const wrapper = await mountView()

    await wrapper.get('[data-testid="open-reconcile"]').trigger('click')
    await wrapper.get('[data-testid="open-remove-saved-entry"]').trigger('click')
    await nextTick()

    expect(wrapper.get('[data-testid="remove-decision-details"]').text()).toContain('accepted')
    expect(wrapper.get('[data-testid="remove-decision-details"]').text()).toContain('Target ID 101')
    expect(wrapper.get('[data-testid="remove-sidecar-details"]').text()).toContain('source reconciliation')
    expect(wrapper.get('[data-testid="remove-sidecar-details"]').text()).toContain('site.site_code')
    expect(wrapper.get('[data-testid="delete-sidecar-entry"]').attributes('disabled')).toBeUndefined()

    await wrapper.get('[data-testid="clear-review-decision"]').trigger('click')
    await flushPromises()

    expect(reconciliationStore.deleteReviewDecision).toHaveBeenCalledWith('test_project', 'site', 'site_code', 'A')
    expect(reconciliationStore.deleteMappingEntry).not.toHaveBeenCalled()
    expect(reconciliationStore.loadPreviewData).toHaveBeenCalledWith('test_project', 'site', 'site_code')
    expect(reviewMocks.decisionCleared).toHaveBeenCalledWith('A')
    expect(wrapper.text()).toContain('Review decision cleared; sidecar mapping unchanged.')
  })

  it('reports no saved decision for a proposed row without notes that has a sidecar entry', async () => {
    reconciliationStore.previewData = {
      test_project: {
        site: { site_code: [{ local_key_value: 'A', site_code: 'Same', status: 'proposed', notes: '' }] },
      },
    }
    reconciliationStore.mappingData = {
      test_project: {
        site: {
          entity_name: 'site',
          local_key: 'site_code',
          public_id: 'site_id',
          entity_type: 'primary',
          protection_target_field: 'site_code',
          links: {
            A: {
              target_id: 101,
              source: 'reconciliation',
              created_at: '2026-10-30T00:00:00Z',
              committed_at: '2026-10-30T00:00:00Z',
              owner: { entity_name: 'site', target_field: 'site_code' },
              created_by: 'reconciliation',
              protected: false,
            },
          },
          local_only_approvals: {},
        },
      },
    }
    const wrapper = await mountView()

    await wrapper.get('[data-testid="open-reconcile"]').trigger('click')
    await wrapper.get('[data-testid="open-remove-saved-entry"]').trigger('click')
    await nextTick()

    expect(wrapper.get('[data-testid="remove-decision-details"]').text()).toContain(
      'No decision is saved for this key.'
    )
    expect(wrapper.get('[data-testid="clear-review-decision"]').attributes('disabled')).toBeDefined()
  })

  it('requires explicit confirmation before deleting a protected sidecar entry', async () => {
    reconciliationStore.previewData = {
      test_project: {
        site: { site_code: [{ local_key_value: 'A', site_code: 'Same', status: 'accepted', target_id: 101 }] },
      },
    }
    reconciliationStore.mappingData = {
      test_project: {
        site: {
          entity_name: 'site',
          local_key: 'site_code',
          public_id: 'site_id',
          entity_type: 'primary',
          protection_target_field: 'site_code',
          links: {
            A: {
              target_id: 99,
              source: 'manual',
              created_at: '2026-10-30T00:00:00Z',
              committed_at: '2026-10-30T00:00:00Z',
              created_by: 'user',
              protected: true,
            },
          },
          local_only_approvals: {},
        },
      },
    }
    const wrapper = await mountView()

    await wrapper.get('[data-testid="open-reconcile"]').trigger('click')
    await wrapper.get('[data-testid="open-remove-saved-entry"]').trigger('click')
    await nextTick()

    expect(wrapper.get('[data-testid="delete-sidecar-entry"]').attributes('disabled')).toBeDefined()
    await wrapper.get('[data-testid="confirm-protected-sidecar"] input[type="checkbox"]').setValue(true)
    await nextTick()
    expect(wrapper.get('[data-testid="delete-sidecar-entry"]').attributes('disabled')).toBeUndefined()

    await wrapper.get('[data-testid="delete-sidecar-entry"]').trigger('click')
    await flushPromises()

    expect(reconciliationStore.deleteMappingEntry).toHaveBeenCalledWith('test_project', 'site', 'A', 'site_code', true)
    expect(reconciliationStore.deleteReviewDecision).not.toHaveBeenCalled()
    expect(reconciliationStore.loadMappingData).toHaveBeenCalledWith('test_project', 'site', 'site_code')
  })

  it('reports partial failure when Clear both removes only the decision', async () => {
    reconciliationStore.previewData = {
      test_project: {
        site: { site_code: [{ local_key_value: 'A', site_code: 'Same', status: 'accepted', target_id: 101 }] },
      },
    }
    reconciliationStore.mappingData = {
      test_project: {
        site: {
          entity_name: 'site',
          local_key: 'site_code',
          public_id: 'site_id',
          entity_type: 'primary',
          protection_target_field: 'site_code',
          links: {
            A: {
              target_id: 101,
              source: 'reconciliation',
              created_at: '2026-10-30T00:00:00Z',
              committed_at: '2026-10-30T00:00:00Z',
              owner: { entity_name: 'site', target_field: 'site_code' },
              created_by: 'reconciliation',
              protected: false,
            },
          },
          local_only_approvals: {},
        },
      },
    }
    reconciliationStore.deleteMappingEntry = vi.fn().mockRejectedValue(new Error('Sidecar changed'))
    const wrapper = await mountView()

    await wrapper.get('[data-testid="open-reconcile"]').trigger('click')
    await wrapper.get('[data-testid="open-remove-saved-entry"]').trigger('click')
    await nextTick()
    await wrapper.get('[data-testid="clear-both-entries"]').trigger('click')
    await flushPromises()

    expect(reconciliationStore.deleteReviewDecision).toHaveBeenCalledWith('test_project', 'site', 'site_code', 'A')
    expect(reconciliationStore.deleteMappingEntry).toHaveBeenCalledWith('test_project', 'site', 'A', 'site_code', false)
    expect(wrapper.text()).toContain('Review decision cleared; sidecar mapping remains.')
    expect(wrapper.text()).toContain('Sidecar mapping remains: Sidecar changed')
  })

  it('shows a preview load failure instead of treating it as an empty result', async () => {
    reconciliationStore.previewErrors = { test_project: { site: { site_code: 'Preview service unavailable' } } }
    const wrapper = await mountView()

    await wrapper.get('[data-testid="open-reconcile"]').trigger('click')
    await nextTick()

    expect(wrapper.get('[data-testid="preview-error"]').text()).toContain('Preview service unavailable')
    expect(wrapper.text()).not.toContain('No Preview Rows')
  })

  it('shows candidate-search failures without a success result', async () => {
    reconciliationStore.autoReconcile = vi.fn().mockRejectedValue(new Error('Matching service unavailable'))
    const wrapper = await mountView()

    await wrapper.get('[data-testid="open-reconcile"]').trigger('click')
    await wrapper.get('[data-testid="find-candidates-button"]').trigger('click')
    await flushPromises()

    expect(wrapper.get('[data-testid="matching-error"]').text()).toContain('Matching service unavailable')
    expect(wrapper.find('[data-testid="matching-result"]').exists()).toBe(false)
  })

  it('summarizes candidate-search counts in one line and reveals row errors on demand', async () => {
    reconciliationStore.autoReconcile = vi.fn().mockResolvedValue({
      proposed: 1,
      unmatched: 2,
      total: 4,
      candidates: {},
      errors: [{ row_index: 2, local_key_value: 'A', message: 'Missing required key' }],
    })
    const wrapper = await mountView()

    await wrapper.get('[data-testid="open-reconcile"]').trigger('click')
    await wrapper.get('[data-testid="find-candidates-button"]').trigger('click')
    await flushPromises()

    const summary = wrapper.get('[data-testid="matching-result-summary"]').text()
    expect(summary).toContain('4 rows considered')
    expect(summary).toContain('1 proposal updated')
    expect(summary).toContain('2 with no candidates')
    expect(summary).toContain('1 row needs attention')
    expect(wrapper.find('[data-testid="matching-result-details"]').exists()).toBe(false)

    await wrapper.get('[data-testid="matching-result-details-toggle"]').trigger('click')
    expect(wrapper.get('[data-testid="matching-result-details"]').text()).toContain('Row 3 (A): Missing required key')
  })

  it('hides the details toggle when no row needs attention', async () => {
    reconciliationStore.autoReconcile = vi.fn().mockResolvedValue({
      proposed: 4,
      unmatched: 0,
      total: 4,
      candidates: {},
      errors: [],
    })
    const wrapper = await mountView()

    await wrapper.get('[data-testid="open-reconcile"]').trigger('click')
    await wrapper.get('[data-testid="find-candidates-button"]').trigger('click')
    await flushPromises()

    expect(wrapper.get('[data-testid="matching-result-summary"]').text()).toContain(
      'Candidate search: 4 rows considered'
    )
    expect(wrapper.find('[data-testid="matching-result-details-toggle"]').exists()).toBe(false)
  })

  it('blocks saved mappings that the current manifest does not declare', async () => {
    reconciliationStore.reconciliationConfig.entities.site.site_code.property_mappings = { old_property: 'site_name' }
    const wrapper = await mountView()

    await wrapper.get('[data-testid="open-reconcile"]').trigger('click')
    await nextTick()

    expect(wrapper.get('[data-testid="matching-blocked"]').text()).toContain(
      "Property mapping 'old_property' not declared for remote type 'site'."
    )
    expect(wrapper.get('[data-testid="find-candidates-button"]').attributes('disabled')).toBeDefined()
    expect(reconciliationStore.autoReconcile).not.toHaveBeenCalled()
  })

  it('warns and avoids reconciliation requests for entities without business keys', async () => {
    reconciliationStore.specifications[0]!.has_business_keys = false
    const wrapper = await mountView()

    await wrapper.get('[data-testid="open-reconcile"]').trigger('click')
    await nextTick()

    expect(wrapper.get('[data-testid="matching-blocked"]').text()).toContain(
      "Entity 'site' has no business keys configured."
    )
    expect(wrapper.get('[data-testid="find-candidates-button"]').attributes('disabled')).toBeDefined()
    expect(wrapper.get('[data-testid="manual-link-open"]').attributes('disabled')).toBeDefined()
    expect(wrapper.find('[data-testid="preview-error"]').exists()).toBe(false)
    expect(wrapper.find('[data-testid="mapping-error"]').exists()).toBe(false)
    expect(reconciliationStore.loadPreviewData).not.toHaveBeenCalled()
    expect(reconciliationStore.loadMappingData).not.toHaveBeenCalled()
    expect(reconciliationStore.autoReconcile).not.toHaveBeenCalled()
  })

  it('blocks candidate search when the manifest request fails', async () => {
    reconciliationStore.getServiceManifest = vi.fn().mockRejectedValue(new Error('Manifest unavailable'))
    const wrapper = await mountView()

    await wrapper.get('[data-testid="open-reconcile"]').trigger('click')
    await nextTick()

    expect(wrapper.get('[data-testid="matching-blocked"]').text()).toContain('Manifest unavailable')
    expect(wrapper.get('[data-testid="find-candidates-button"]').attributes('disabled')).toBeDefined()
    expect(reconciliationStore.autoReconcile).not.toHaveBeenCalled()
  })

  it('allows candidate search for a supported zero-property type', async () => {
    reconciliationStore.reconciliationConfig.entities.site.site_code.remote.service_type = 'feature_type'
    reconciliationStore.reconciliationConfig.entities.site.site_code.property_mappings = {}
    reconciliationStore.autoReconcile = vi.fn().mockResolvedValue({
      proposed: 0,
      unmatched: 0,
      total: 0,
      candidates: {},
      errors: [],
    })
    const wrapper = await mountView()

    await wrapper.get('[data-testid="open-reconcile"]').trigger('click')
    await nextTick()
    const button = wrapper.get('[data-testid="find-candidates-button"]')
    expect(button.attributes('disabled')).toBeUndefined()
    await button.trigger('click')
    await flushPromises()

    expect(reconciliationStore.autoReconcile).toHaveBeenCalledWith('test_project', 'site', 'site_code', 0.95, 0.7)
  })

  it('does not load the preview until the review tab is opened', async () => {
    reconciliationStore.loadPreviewData = vi.fn(async () => {})
    const wrapper = await mountView()

    expect(reconciliationStore.loadPreviewData).not.toHaveBeenCalled()

    await wrapper.get('[data-testid="open-reconcile"]').trigger('click')
    await flushPromises()

    expect(reconciliationStore.loadPreviewData).toHaveBeenCalledWith('test_project', 'site', 'site_code')
  })

  it('loads the preview once when the review tab is reopened', async () => {
    reconciliationStore.loadPreviewData = vi.fn(async () => {})
    const wrapper = await mountView()

    await wrapper.get('[data-testid="open-reconcile"]').trigger('click')
    await flushPromises()
    await wrapper.get('[data-testid="open-reconcile"]').trigger('click')
    await flushPromises()

    expect(reconciliationStore.loadPreviewData).toHaveBeenCalledTimes(1)
  })

  it('shows a loading state instead of the empty state while the preview request is in flight', async () => {
    let resolvePreview: (() => void) | undefined
    reconciliationStore.loadPreviewData = vi.fn(
      () =>
        new Promise<void>((resolve) => {
          resolvePreview = resolve
        })
    )
    const wrapper = await mountView()

    await wrapper.get('[data-testid="open-reconcile"]').trigger('click')
    await nextTick()

    expect(wrapper.find('[data-testid="preview-loading"]').exists()).toBe(true)
    expect(wrapper.text()).not.toContain('No Preview Rows')

    resolvePreview?.()
    await flushPromises()

    expect(wrapper.find('[data-testid="preview-loading"]').exists()).toBe(false)
    expect(wrapper.text()).toContain('No Preview Rows')
  })

  it('uses complete Browse results for exact New-name checks', async () => {
    reconciliationStore.previewData = {
      test_project: {
        site: { site_code: [{ local_key_value: 'A', site_code: 'Same', status: null, errors: [] }] },
      },
    }
    reconciliationStore.loadSelectionCapabilities = vi.fn(async () => ({
      type: { browse_supported: true, search_supported: true },
    }))
    reconciliationStore.browseSelection = vi.fn(async () => ({
      items: [{ name: 'Existing name' }, { name: 'Other name' }],
    }))
    const wrapper = await mountView()

    await wrapper.get('[data-testid="open-reconcile"]').trigger('click')
    await flushPromises()
    const checkName = wrapper.findComponent({ name: 'ReconciliationReview' }).props('checkName') as (
      name: string
    ) => Promise<{ coverage: string; duplicate: boolean; message: string }>

    await expect(checkName('Existing name')).resolves.toMatchObject({ coverage: 'complete', duplicate: true })
    await expect(checkName('Missing name')).resolves.toMatchObject({ coverage: 'complete', duplicate: false })
    expect(reconciliationStore.browseSelection).toHaveBeenCalledTimes(2)
    expect(reconciliationStore.searchSelection).not.toHaveBeenCalled()
  })

  it('falls back to bounded Search and skips id syntax as a name query', async () => {
    reconciliationStore.previewData = {
      test_project: {
        site: { site_code: [{ local_key_value: 'A', site_code: 'Same', status: null, errors: [] }] },
      },
    }
    reconciliationStore.loadSelectionCapabilities = vi.fn(async () => ({
      type: {
        browse_supported: true,
        search_supported: true,
        interactive_search_max_results: 7,
      },
    }))
    reconciliationStore.browseSelection = vi.fn().mockRejectedValue(new Error('complete list exceeds browse limits'))
    reconciliationStore.searchSelection = vi.fn(async () => ({
      mode: 'ranked',
      items: [{ name: 'Existing name' }],
    }))
    const wrapper = await mountView()

    await wrapper.get('[data-testid="open-reconcile"]').trigger('click')
    await flushPromises()
    const checkName = wrapper.findComponent({ name: 'ReconciliationReview' }).props('checkName') as (
      name: string
    ) => Promise<{ coverage: string; duplicate: boolean; message: string }>

    await expect(checkName('Existing name')).resolves.toMatchObject({ coverage: 'limited', duplicate: true })
    await expect(checkName('id: 42')).resolves.toMatchObject({ coverage: 'unavailable', duplicate: false })
    expect(reconciliationStore.searchSelection).toHaveBeenCalledTimes(1)
    expect(reconciliationStore.searchSelection).toHaveBeenCalledWith('test_project', 'site', 'site_code', {
      query: 'Existing name',
      limit: 7,
    })
  })

  it('offers export guidance next to the export button without a persistent alert', async () => {
    const wrapper = await mountView()

    await wrapper.get('[data-testid="open-reconcile"]').trigger('click')
    await nextTick()

    expect(wrapper.find('[data-testid="reconciliation-export-info"]').exists()).toBe(false)
    expect(wrapper.get('[data-testid="export-help"]').attributes('aria-label')).toBe('Export guidance')
    expect(wrapper.find('[data-testid="export-to-mapping-button"]').exists()).toBe(true)
  })

  describe('single view', () => {
    async function openReconcile() {
      reconciliationStore.previewData = {
        test_project: {
          site: { site_code: [{ local_key_value: 'A', site_code: 'Same', status: null, errors: [] }] },
        },
      }
      reconciliationStore.autoReconcile = vi.fn(async () => ({ total: 1, proposed: 0, unmatched: 1, errors: [] }))
      const wrapper = await mountView()
      await wrapper.get('[data-testid="open-reconcile"]').trigger('click')
      await flushPromises()
      return wrapper
    }

    it('is opened by Reconcile', async () => {
      const wrapper = await openReconcile()

      expect(wrapper.find('[data-testid="review-stub"]').exists()).toBe(true)
    })

    it('opens the manual link dialog for the row that asked for it', async () => {
      const wrapper = await openReconcile()

      await wrapper.get('[data-testid="review-stub-manual-link"]').trigger('click')

      expect(wrapper.get<HTMLInputElement>('[data-testid="manual-link-key"] input').element.value).toBe('A')
    })

    it('reloads translated search details into review after matching', async () => {
      const wrapper = await openReconcile()
      const translation = { source_language: 'sv', target_language: 'en', terms: ['hearth'] }
      const candidate = { id: 'site/1', name: 'Hearth', score: 85, matched_term: 'hearth' }
      reconciliationStore.loadPreviewData = vi.fn(async () => {
        reconciliationStore.previewData = {
          test_project: {
            site: {
              site_code: [
                {
                  local_key_value: 'A',
                  site_code: 'Same',
                  reconciliation_metadata: { translation },
                  candidates: [candidate],
                },
              ],
            },
          },
        }
      })

      await wrapper.get('[data-testid="find-candidates-button"]').trigger('click')
      await flushPromises()

      expect(reconciliationStore.loadPreviewData).toHaveBeenCalledWith('test_project', 'site', 'site_code')
      expect(wrapper.findComponent({ name: 'ReconciliationReview' }).props('previewRows')[0]).toMatchObject({
        reconciliation_metadata: { translation },
        candidates: [candidate],
      })
    })

    const actions = [
      ['Export to Mapping', 'export-to-mapping-button', () => reconciliationStore.exportToMapping],
      ['Find Candidates', 'find-candidates-button', () => reconciliationStore.autoReconcile],
      ['Find Candidates from the pane', 'review-stub-find', () => reconciliationStore.autoReconcile],
    ] as const

    describe.each(actions)('%s', (_name, button, action) => {
      async function start(staged: number) {
        const wrapper = await openReconcile()
        stagedCount.value = staged
        await wrapper.get(`[data-testid="${button}"]`).trigger('click')
        await flushPromises()
        return wrapper
      }

      async function choose(wrapper: Awaited<ReturnType<typeof openReconcile>>, choice: string) {
        await wrapper.get(`[data-testid="staged-drafts-${choice}"]`).trigger('click')
        await flushPromises()
      }

      it('runs at once without staged decisions', async () => {
        const wrapper = await start(0)

        expect(action()).toHaveBeenCalledTimes(1)
        expect(wrapper.find('[data-testid="staged-drafts-dialog"]').exists()).toBe(false)
      })

      it('runs nothing and keeps the drafts on Cancel', async () => {
        const wrapper = await start(2)
        expect(wrapper.get('[data-testid="staged-drafts-dialog"]').text()).toContain('2 staged decisions')

        await choose(wrapper, 'cancel')

        expect(action()).not.toHaveBeenCalled()
        expect(reviewMocks.save).not.toHaveBeenCalled()
        expect(reviewMocks.discardAll).not.toHaveBeenCalled()
        expect(wrapper.find('[data-testid="staged-drafts-dialog"]').exists()).toBe(false)
      })

      it('runs after a successful save', async () => {
        const wrapper = await start(1)
        expect(action()).not.toHaveBeenCalled()

        await choose(wrapper, 'save')

        expect(reviewMocks.save).toHaveBeenCalledTimes(1)
        expect(action()).toHaveBeenCalledTimes(1)
      })

      it('runs nothing after a failed save', async () => {
        reviewMocks.save.mockResolvedValue(false)
        const wrapper = await start(1)

        await choose(wrapper, 'save')

        expect(action()).not.toHaveBeenCalled()
        expect(wrapper.find('[data-testid="staged-drafts-dialog"]').exists()).toBe(false)
      })

      it('waits for a save in progress before continuing', async () => {
        const wrapper = await openReconcile()
        stagedCount.value = 1
        reviewSaving.value = true
        await flushPromises()
        if (button === 'export-to-mapping-button') {
          expect(wrapper.get(`[data-testid="${button}"]`).attributes('disabled')).toBeDefined()
          reviewSaving.value = false
          await flushPromises()
          await wrapper.get(`[data-testid="${button}"]`).trigger('click')
          reviewSaving.value = true
        } else {
          await wrapper.get(`[data-testid="${button}"]`).trigger('click')
        }
        await flushPromises()

        for (const choice of ['save', 'discard']) {
          expect(wrapper.get(`[data-testid="staged-drafts-${choice}"]`).attributes('disabled')).toBeDefined()
        }
        expect(action()).not.toHaveBeenCalled()

        // The save in progress succeeds, so nothing is left to save.
        stagedCount.value = 0
        reviewSaving.value = false
        reviewMocks.save.mockResolvedValue(false)
        await flushPromises()
        await choose(wrapper, 'save')

        expect(action()).toHaveBeenCalledTimes(1)
      })

      it('runs after discarding', async () => {
        const wrapper = await start(1)

        await choose(wrapper, 'discard')

        expect(reviewMocks.discardAll).toHaveBeenCalledTimes(1)
        expect(action()).toHaveBeenCalledTimes(1)
      })
    })
  })

  it('shows the specifications help only in a tooltip', async () => {
    const help =
      'Configure reconciliation specifications for your entities. Click the reconcile button on any specification to start.'

    const wrapper = await mountView()

    expect(wrapper.text()).not.toContain(help)
    expect(wrapper.findAllComponents(components.VTooltip).map((tooltip) => tooltip.props('text'))).toContain(help)
  })
})
