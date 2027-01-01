import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { nextTick, ref } from 'vue'
import { enableAutoUnmount, mount, shallowMount } from '@vue/test-utils'
import { createVuetify } from 'vuetify'
import * as components from 'vuetify/components'
import * as directives from 'vuetify/directives'
import type { EntityResponse } from '@/api/entities'
import EntityListCard from '../EntityListCard.vue'

const entities = ref<EntityResponse[]>([])
const loading = ref(false)
const error = ref<string | null>(null)
const remove = vi.fn()

vi.mock('@/composables', () => ({
  useEntities: () => ({
    entities,
    loading,
    error,
    remove,
  }),
}))

const EntityFormDialogStub = {
  name: 'EntityFormDialog',
  props: ['modelValue', 'entity', 'initialFocus'],
  emits: ['update:modelValue', 'saved'],
  template: `<div class="entity-form-dialog-stub" :data-open="String(modelValue)" :data-entity="entity?.name || ''"><button
    class="close-entity-dialog"
    @click="$emit('update:modelValue', false)"
  /></div>`,
}

const DeleteConfirmationDialogStub = {
  name: 'DeleteConfirmationDialog',
  template: '<div class="delete-confirmation-dialog-stub" />',
}

const VTextFieldStub = {
  name: 'VTextField',
  props: ['modelValue', 'prependInnerIcon', 'label', 'variant', 'density', 'clearable', 'hideDetails', 'prefix'],
  template: '<div class="v-text-field-stub" />',
}

const VSelectStub = {
  name: 'VSelect',
  props: ['modelValue', 'items', 'label', 'variant', 'density', 'clearable', 'hideDetails', 'prefix'],
  template: '<div class="v-select-stub" />',
}

const globalStubs = {
  EntityFormDialog: EntityFormDialogStub,
  DeleteConfirmationDialog: DeleteConfirmationDialogStub,
  VTextField: VTextFieldStub,
  VSelect: VSelectStub,
}

function createEntity(name: string): EntityResponse {
  return {
    name,
    entity_data: { type: 'entity' },
    etag: `${name}-etag`,
  }
}

describe('EntityListCard', () => {
  // All tests share the list of entities, so a component that stays mounted would react to the next test.
  enableAutoUnmount(afterEach)

  beforeEach(() => {
    entities.value = []
    loading.value = false
    error.value = null
    remove.mockReset()
  })

  it('opens the requested entity immediately when it is already loaded', async () => {
    entities.value = [createEntity('sample_type')]

    const wrapper = shallowMount(EntityListCard, {
      props: {
        projectName: 'demo',
        entityToEdit: 'sample_type',
      },
      global: {
        renderStubDefaultSlot: true,
        stubs: globalStubs,
      },
    })

    await nextTick()

    const dialog = wrapper.get('.entity-form-dialog-stub')
    expect(dialog.attributes('data-open')).toBe('true')
    expect(dialog.attributes('data-entity')).toBe('sample_type')
    expect(wrapper.emitted('entity-edit-request-consumed')).toEqual([['sample_type']])
  })

  it('retries the edit request after entities finish loading', async () => {
    const wrapper = shallowMount(EntityListCard, {
      props: {
        projectName: 'demo',
        entityToEdit: 'sample_type',
      },
      global: {
        renderStubDefaultSlot: true,
        stubs: globalStubs,
      },
    })

    await nextTick()
    expect(wrapper.emitted('entity-edit-request-consumed')).toBeUndefined()

    entities.value = [createEntity('sample_type')]
    await nextTick()
    await nextTick()

    const dialog = wrapper.get('.entity-form-dialog-stub')
    expect(dialog.attributes('data-open')).toBe('true')
    expect(dialog.attributes('data-entity')).toBe('sample_type')
    expect(wrapper.emitted('entity-edit-request-consumed')).toEqual([['sample_type']])
  })

  it('can consume the same entity edit request more than once after the parent clears it', async () => {
    entities.value = [createEntity('sample_type')]

    const wrapper = shallowMount(EntityListCard, {
      props: {
        projectName: 'demo',
        entityToEdit: 'sample_type',
      },
      global: {
        renderStubDefaultSlot: true,
        stubs: globalStubs,
      },
    })

    await nextTick()
    await wrapper.setProps({ entityToEdit: null })
    await wrapper.setProps({ entityToEdit: 'sample_type' })
    await nextTick()

    expect(wrapper.emitted('entity-edit-request-consumed')).toEqual([['sample_type'], ['sample_type']])
  })

  it('passes an edit focus request to the dialog', async () => {
    entities.value = [createEntity('sample_type')]

    const wrapper = shallowMount(EntityListCard, {
      props: {
        projectName: 'demo',
        entityToEdit: 'sample_type',
        entityEditFocus: { field: 'columns', column: 'dataset_id' },
      },
      global: {
        renderStubDefaultSlot: true,
        stubs: globalStubs,
      },
    })

    await nextTick()

    const dialog = wrapper.findComponent({ name: 'EntityFormDialog' })
    expect(dialog.props('initialFocus')).toEqual({ field: 'columns', column: 'dataset_id' })
  })

  it('offers the Advisor on each row when it is enabled, without opening the editor', async () => {
    entities.value = [createEntity('sample'), createEntity('site')]
    const wrapper = mount(EntityListCard, {
      props: { projectName: 'demo' },
      global: { plugins: [createVuetify({ components, directives })], stubs: globalStubs },
    })
    expect(wrapper.findAll('[data-testid="ask-advisor"]')).toHaveLength(0)

    await wrapper.setProps({ advisorEnabled: true })
    const buttons = wrapper.findAll('[data-testid="ask-advisor"]')
    expect(buttons.map((button) => button.attributes('aria-label'))).toEqual([
      'Ask the Advisor about sample',
      'Ask the Advisor about site',
    ])
    await buttons[1]!.trigger('click')

    expect(wrapper.emitted('ask-advisor')).toEqual([['site']])
    expect(wrapper.get('.entity-form-dialog-stub').attributes('data-open')).toBe('false')
  })

  it('clears the focus request when the dialog closes', async () => {
    entities.value = [createEntity('sample_type')]

    const wrapper = shallowMount(EntityListCard, {
      props: {
        projectName: 'demo',
        entityToEdit: 'sample_type',
        entityEditFocus: { field: 'columns', column: 'dataset_id' },
      },
      global: {
        renderStubDefaultSlot: true,
        stubs: globalStubs,
      },
    })

    await nextTick()
    expect(wrapper.findComponent({ name: 'EntityFormDialog' }).props('initialFocus')).toEqual({
      field: 'columns',
      column: 'dataset_id',
    })

    await wrapper.get('.close-entity-dialog').trigger('click')
    await nextTick()

    expect(wrapper.findComponent({ name: 'EntityFormDialog' }).props('initialFocus')).toBeNull()
  })
})
