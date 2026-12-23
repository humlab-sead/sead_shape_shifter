import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createVuetify } from 'vuetify'
import * as components from 'vuetify/components'
import * as directives from 'vuetify/directives'
import { reactive, toRefs } from 'vue'

import type { EntityResolutionListItem, ReconciliationManifestResult } from '@/types/reconciliation'
import SpecificationsList from '../SpecificationsList.vue'

vi.mock('pinia', async () => {
  const actual = await vi.importActual<typeof import('pinia')>('pinia')

  return {
    ...actual,
    storeToRefs: (store: object) => toRefs(store),
  }
})

const notificationMocks = vi.hoisted(() => ({
  success: vi.fn(),
  error: vi.fn(),
}))

const apiMocks = vi.hoisted(() => ({
  deleteSpecification: vi.fn(),
  listSpecifications: vi.fn(),
}))

const specification = {
  entity_name: 'site',
  has_business_keys: true,
  target_field: 'site_code',
  source: null as EntityResolutionListItem['source'],
  property_mappings: {},
  remote: { service_type: 'site', columns: [] },
  auto_accept_threshold: 0.95,
  review_threshold: 0.7,
  mapping_count: 2,
  grouped_row_count: 0,
  property_mapping_count: 0,
}

const validManifestResult = {
  status: 'valid' as const,
  manifest: {
    supportedTypes: [
      { id: 'site', name: 'Site' },
      { id: 'feature_type', name: 'Feature type' },
    ],
    propertiesByType: { site: ['place_name'], feature_type: [] },
    selection: null,
  },
}

const reconciliationStore = reactive({
  specifications: [specification],
  loadingSpecs: false,
  specsError: null as string | null,
  loadSpecifications: vi.fn(async () => {}),
  getAvailableFields: vi.fn(async () => ['site_code']),
  deleteSpecification: vi.fn(async () => ({ removedOwnedLinks: 3, removedOwnedApprovals: 2 })),
})

vi.mock('@/stores/reconciliation', () => ({
  useReconciliationStore: () => reconciliationStore,
}))

vi.mock('@/composables/useNotification', () => ({
  useNotification: () => ({
    success: notificationMocks.success,
    error: notificationMocks.error,
  }),
}))

vi.mock('@/api/reconciliation', () => ({
  reconciliationSpecApi: {
    deleteSpecification: apiMocks.deleteSpecification,
    listSpecifications: apiMocks.listSpecifications,
  },
  reconciliationServiceApi: {},
}))

const vuetify = createVuetify({ components, directives })

class ResizeObserverMock {
  observe() {}
  unobserve() {}
  disconnect() {}
}

vi.stubGlobal('ResizeObserver', ResizeObserverMock)

async function mountList(manifestResult: ReconciliationManifestResult | null = validManifestResult) {
  const wrapper = mount(SpecificationsList, {
    global: {
      plugins: [vuetify],
      stubs: {
        SpecificationEditor: true,
        VDataTable: {
          props: ['items'],
          template:
            '<div><div v-for="(item, index) in items" :key="index"><slot name="item.status" :item="item" />' +
            '<slot name="item.remote" :item="item" /><slot name="item.actions" :item="item" /></div></div>',
        },
        VDialog: {
          props: ['modelValue'],
          template: '<div v-if="modelValue" data-testid="delete-dialog"><slot /></div>',
        },
        VTooltip: {
          props: ['text'],
          template:
            '<div><slot name="activator" :props="{}" /><span data-testid="tooltip-text">{{ text }}</span><slot /></div>',
        },
        VBtn: {
          emits: ['click'],
          template: '<button v-bind="$attrs" @click="$emit(\'click\', $event)"><slot /></button>',
        },
      },
    },
    props: { projectName: 'test_project', manifestResult },
  })

  await flushPromises()
  return wrapper
}

/** The texts of the tooltips in the list. */
function tooltips(wrapper: Awaited<ReturnType<typeof mountList>>): string[] {
  return wrapper.findAll('[data-testid="tooltip-text"]').map((tooltip) => tooltip.text())
}

describe('SpecificationsList', () => {
  beforeEach(() => {
    reconciliationStore.specifications = [specification]
    reconciliationStore.loadingSpecs = false
    reconciliationStore.specsError = null
    reconciliationStore.loadSpecifications = vi.fn(async () => {})
    reconciliationStore.getAvailableFields = vi.fn(async () => ['site_code'])
    reconciliationStore.deleteSpecification = vi.fn(async () => ({ removedOwnedLinks: 3, removedOwnedApprovals: 2 }))
    notificationMocks.success.mockReset()
    notificationMocks.error.mockReset()
    apiMocks.deleteSpecification.mockReset()
    apiMocks.listSpecifications.mockReset()
  })

  it('shows one icon in the notice for an empty list', async () => {
    reconciliationStore.specifications = []

    const wrapper = await mountList()

    const notice = wrapper.findComponent(components.VAlert)
    expect(notice.text()).toContain('No specifications configured')
    expect(notice.findAllComponents(components.VIcon)).toHaveLength(1)
  })

  it('reports the actual number of removed owned links', async () => {
    const wrapper = await mountList()

    await wrapper.get('[data-testid="delete-specification-button"]').trigger('click')
    await wrapper.get('[data-testid="confirm-delete-specification"]').trigger('click')
    await flushPromises()

    expect(reconciliationStore.deleteSpecification).toHaveBeenCalledWith('test_project', 'site', 'site_code', true)
    expect(notificationMocks.success).toHaveBeenCalledWith(
      'Specification deleted. 3 owned mapping link(s) and 2 New-row approvals removed.'
    )
    expect(notificationMocks.error).not.toHaveBeenCalled()
    expect(wrapper.find('[data-testid="delete-dialog"]').exists()).toBe(false)
  })

  it('warns about grouped rows and reports removed aliases', async () => {
    reconciliationStore.specifications = [{ ...specification, mapping_count: 0, grouped_row_count: 50 }]
    reconciliationStore.deleteSpecification = vi.fn(async () => ({
      removedOwnedLinks: 0,
      removedOwnedApprovals: 1,
      removedOwnedAliases: 50,
    }))
    const wrapper = await mountList()

    await wrapper.get('[data-testid="delete-specification-button"]').trigger('click')
    expect(wrapper.get('[data-testid="delete-dialog"]').text()).toContain(
      'Warning: This specification has 0 existing mappings and 50 grouped rows'
    )
    await wrapper.get('[data-testid="confirm-delete-specification"]').trigger('click')
    await flushPromises()

    expect(notificationMocks.success).toHaveBeenCalledWith(
      'Specification deleted. 0 owned mapping link(s) and 1 New-row approval removed. 50 aliases removed.'
    )
  })

  it('shows deletion failures without reporting success', async () => {
    reconciliationStore.deleteSpecification = vi.fn().mockRejectedValue({
      response: { data: { detail: 'Mapping sidecar changed; reload and retry.' } },
    })
    const wrapper = await mountList()

    await wrapper.get('[data-testid="delete-specification-button"]').trigger('click')
    await wrapper.get('[data-testid="confirm-delete-specification"]').trigger('click')
    await flushPromises()

    expect(notificationMocks.success).not.toHaveBeenCalled()
    expect(notificationMocks.error).toHaveBeenCalledWith(
      'Failed to delete specification: Mapping sidecar changed; reload and retry.'
    )
    expect(wrapper.find('[data-testid="delete-dialog"]').exists()).toBe(true)
  })

  it('shows unsupported saved types and property IDs instead of marking them valid', async () => {
    reconciliationStore.specifications = [
      {
        ...specification,
        remote: { service_type: 'taxon', columns: [] },
        property_mappings: { old_property: 'site_code' },
      },
    ]

    const wrapper = await mountList()
    await flushPromises()

    expect(wrapper.text()).toContain('taxon (unsupported)')
    expect(wrapper.text()).toContain("Remote type 'taxon' is not supported for reconciliation.")
    expect(wrapper.text()).not.toContain('Valid Configuration')
  })

  it('marks mappings for undeclared properties as unsupported', async () => {
    reconciliationStore.specifications = [
      {
        ...specification,
        property_mappings: { old_property: 'site_code' },
      },
    ]

    const wrapper = await mountList()
    await flushPromises()

    expect(wrapper.text()).toContain('site (unsupported)')
    expect(wrapper.text()).toContain("Property mapping 'old_property' not declared for remote type 'site'.")
  })

  it('shows an unknown status when the manifest cannot be checked', async () => {
    const wrapper = await mountList(null)
    await flushPromises()

    expect(wrapper.text()).toContain('site (unknown)')
    expect(wrapper.text()).toContain('Reconciliation service metadata has not been checked.')
    expect(wrapper.text()).not.toContain('Valid Configuration')
  })

  it('leaves loading the specification list to the parent view', async () => {
    await mountList()

    expect(reconciliationStore.loadSpecifications).not.toHaveBeenCalled()
  })

  it('requests the fields of a shared entity once for all its specifications', async () => {
    reconciliationStore.specifications = [
      specification,
      { ...specification, target_field: 'site_name' },
      { ...specification, entity_name: 'sample', target_field: 'sample_name', source: 'site' },
    ]
    reconciliationStore.getAvailableFields = vi.fn(async () => ['site_code', 'site_name', 'sample_name'])

    await mountList()

    expect(reconciliationStore.getAvailableFields).toHaveBeenCalledTimes(1)
    expect(reconciliationStore.getAvailableFields).toHaveBeenCalledWith('test_project', 'site')
  })

  it('updates compatibility from a new manifest without requesting entity fields again', async () => {
    const wrapper = await mountList(null)
    expect(wrapper.text()).toContain('Reconciliation service metadata has not been checked.')
    expect(reconciliationStore.getAvailableFields).toHaveBeenCalledTimes(1)

    await wrapper.setProps({ manifestResult: validManifestResult })
    await flushPromises()

    expect(wrapper.text()).not.toContain('Reconciliation service metadata has not been checked.')
    expect(wrapper.text()).toContain('Valid Configuration')
    expect(reconciliationStore.getAvailableFields).toHaveBeenCalledTimes(1)
  })

  it('reports a missing search field and asks again after a failed field request', async () => {
    reconciliationStore.getAvailableFields = vi
      .fn()
      .mockRejectedValueOnce(new Error('preview failed'))
      .mockResolvedValue(['other_column'])
    const wrapper = await mountList()

    expect(wrapper.text()).toContain("Entity 'site' not found or has no columns")

    reconciliationStore.specifications = [{ ...specification }]
    await flushPromises()

    expect(reconciliationStore.getAvailableFields).toHaveBeenCalledTimes(2)
    expect(wrapper.text()).toContain("Search field 'site_code' not found in entity 'site'")
  })

  it('offers one action that opens the view', async () => {
    const wrapper = await mountList(validManifestResult)
    await flushPromises()

    expect(wrapper.findAll('[data-testid="reconcile-specification-button"]')).toHaveLength(1)
    expect(wrapper.findAll('[data-testid^="review"]')).toHaveLength(0)
    expect(tooltips(wrapper).filter((text) => text.startsWith('Review'))).toEqual([])
    expect(tooltips(wrapper)).toContain('Reconcile & Review this specification')
  })

  it.each([
    ['unsupported', validManifestResult, { ...specification, remote: { service_type: 'taxon', columns: [] } }],
    ['unknown', null, specification],
  ])('keeps Reconcile available for %s specifications', async (_status, manifestResult, item) => {
    reconciliationStore.specifications = [item]
    const wrapper = await mountList(manifestResult)
    const reconcileButton = wrapper.get('[data-testid="reconcile-specification-button"]')

    expect(reconcileButton.attributes('disabled')).toBeUndefined()
    expect(tooltips(wrapper).some((text) => text.endsWith('Candidate search is unavailable.'))).toBe(true)
    await reconcileButton.trigger('click')
    expect(wrapper.emitted('reconcile')).toHaveLength(1)
  })

  it.each([
    ['without business keys', { ...specification, has_business_keys: false }, 'Add business keys'],
    [
      'without a remote service type',
      { ...specification, remote: { service_type: '', columns: [] } },
      'Configure a remote service type',
    ],
  ])('disables Reconcile for a specification %s', async (_case, item, reason) => {
    reconciliationStore.specifications = [item]
    const wrapper = await mountList(validManifestResult)
    const reconcileButton = wrapper.get('[data-testid="reconcile-specification-button"]')

    expect(reconcileButton.attributes('disabled')).toBeDefined()
    expect(tooltips(wrapper).some((text) => text.startsWith(reason))).toBe(true)
    await reconcileButton.trigger('click')
    expect(wrapper.emitted('reconcile')).toBeUndefined()
  })
})

describe('reconciliation store deletion result', () => {
  it('returns owned-entry counts and stores the catalog-shaped response', async () => {
    const { useReconciliationStore } =
      await vi.importActual<typeof import('@/stores/reconciliation')>('@/stores/reconciliation')
    setActivePinia(createPinia())
    const store = useReconciliationStore()
    const updatedCatalog = {
      version: '3.0' as const,
      service_url: 'http://localhost:8000',
      entities: { site: {} },
    }
    apiMocks.deleteSpecification.mockResolvedValue({
      ...updatedCatalog,
      removed_owned_links: 2,
      removed_owned_approvals: 1,
      removed_owned_aliases: 3,
    })
    apiMocks.listSpecifications.mockResolvedValue([])

    const removedEntries = await store.deleteSpecification('test_project', 'site', 'site_code', true)

    expect(removedEntries).toEqual({ removedOwnedLinks: 2, removedOwnedApprovals: 1, removedOwnedAliases: 3 })
    expect(store.reconciliationConfig).toEqual(updatedCatalog)
    expect(store.specifications).toEqual([])
  })
})
