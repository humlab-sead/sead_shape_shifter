import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { nextTick } from 'vue'

import NewDecisionCurationDialog from '../NewDecisionCurationDialog.vue'
import type { CurationColumnOption, CuratedValues } from '@/types/reconciliation'

interface NameCheckResult {
  coverage: 'complete' | 'limited' | 'unavailable'
  duplicate: boolean
  message: string
}

const columns: CurationColumnOption[] = [
  {
    name: 'site_name',
    required: true,
    nullable: false,
    type: 'string',
    allowed_values: [],
    is_name: true,
  },
  {
    name: 'description',
    required: false,
    nullable: true,
    type: 'string',
    allowed_values: [],
    is_name: false,
  },
]

const stubs = {
  VDialog: {
    props: ['modelValue'],
    template: '<div v-if="modelValue"><slot /></div>',
  },
  VCard: { template: '<div><slot /></div>' },
  VCardTitle: { template: '<div><slot /></div>' },
  VCardSubtitle: { template: '<div><slot /></div>' },
  VCardText: { template: '<div><slot /></div>' },
  VCardActions: { template: '<div><slot /></div>' },
  VSpacer: { template: '<span />' },
  VBtn: {
    props: ['disabled'],
    emits: ['click'],
    template: '<button v-bind="$attrs" :disabled="disabled" @click="$emit(\'click\', $event)"><slot /></button>',
  },
  VAlert: {
    inheritAttrs: false,
    template: '<div v-bind="$attrs"><slot /></div>',
  },
  VSelect: {
    inheritAttrs: false,
    props: ['modelValue', 'items', 'itemTitle', 'itemValue'],
    emits: ['update:modelValue'],
    template: `
      <select
        v-bind="$attrs"
        :value="modelValue ?? ''"
        @change="$emit('update:modelValue', $event.target.value)"
      >
        <option
          v-for="item in items"
          :key="String(typeof item === 'object' && itemValue ? item[itemValue] : item)"
          :value="typeof item === 'object' && itemValue ? item[itemValue] : item"
        >
          {{ typeof item === 'object' && itemTitle ? item[itemTitle] : item }}
        </option>
      </select>
    `,
  },
  VTextField: {
    inheritAttrs: false,
    props: ['modelValue'],
    emits: ['update:modelValue'],
    template:
      '<input v-bind="$attrs" :value="modelValue ?? \'\'" @input="$emit(\'update:modelValue\', $event.target.value)" />',
  },
  VTextarea: {
    inheritAttrs: false,
    props: ['modelValue'],
    emits: ['update:modelValue'],
    template:
      '<textarea v-bind="$attrs" :value="modelValue ?? \'\'" @input="$emit(\'update:modelValue\', $event.target.value)" />',
  },
}

async function mountDialog(
  props: {
    columns?: CurationColumnOption[]
    sourceValues?: Record<string, unknown>
    otherNewNames?: string[]
    checkName?: (name: string) => Promise<NameCheckResult>
  } = {}
) {
  const wrapper = mount(NewDecisionCurationDialog, {
    props: {
      modelValue: false,
      available: true,
      columns: props.columns ?? columns,
      sourceValues: props.sourceValues ?? { site_name: 'Source name', description: 'Source description' },
      originalLabel: 'Original label',
      otherNewNames: props.otherNewNames ?? [],
      checkName: props.checkName,
    },
    global: { stubs },
  })
  await wrapper.setProps({ modelValue: true })
  await nextTick()
  return wrapper
}

afterEach(() => {
  vi.useRealTimers()
})

describe('NewDecisionCurationDialog', () => {
  it('saves only overrides and keeps explicit NULL separate from Use source', async () => {
    const wrapper = await mountDialog({ otherNewNames: ['Curated name'] })

    expect(wrapper.text()).toContain('Original label')
    expect(wrapper.text()).toContain('Source: Source name')

    await wrapper.get('[data-testid="curation-mode-site_name"]').setValue('override')
    await wrapper.get('[data-testid="curation-value-site_name"]').setValue('Curated name')
    expect(wrapper.text()).toContain('Another saved or staged New row in this specification uses the same name.')
    await wrapper.get('[data-testid="curation-mode-description"]').setValue('null')
    await wrapper.get('[data-testid="curation-notes"]').setValue('  Checked by reviewer  ')
    await wrapper.get('[data-testid="confirm-new"]').trigger('click')

    expect(wrapper.emitted('save')?.[0]?.[0]).toEqual({
      curated_values: { site_name: 'Curated name', description: null } satisfies CuratedValues,
      notes: 'Checked by reviewer',
    })
  })

  it('allows an optional column with no source value to remain uncurated', async () => {
    const wrapper = await mountDialog({ sourceValues: { site_name: 'Source name' } })

    expect(wrapper.text()).toContain('Source: not present')
    expect(wrapper.find('[data-testid="curation-form-error"]').exists()).toBe(false)
    expect(wrapper.get('[data-testid="confirm-new"]').attributes('disabled')).toBeUndefined()
    await wrapper.get('[data-testid="confirm-new"]').trigger('click')

    expect(wrapper.emitted('save')?.[0]?.[0]).toEqual({
      curated_values: {},
      notes: null,
    })
  })

  it('still requires a value for a required column when its source value is absent', async () => {
    const wrapper = await mountDialog({ sourceValues: { description: 'Source description' } })

    expect(wrapper.get('[data-testid="curation-form-error"]').text()).toBe(
      "Required target column 'site_name' needs a value."
    )
    expect(wrapper.get('[data-testid="confirm-new"]').attributes('disabled')).toBeDefined()
  })

  it('ignores a stale name-check reply after a later value is checked', async () => {
    vi.useFakeTimers()
    const pending: Array<(result: NameCheckResult) => void> = []
    const checkName = vi.fn(
      () =>
        new Promise<NameCheckResult>((resolve) => {
          pending.push(resolve)
        })
    )
    const wrapper = await mountDialog({ columns: [columns[0]!], sourceValues: { site_name: 'Source name' }, checkName })

    await wrapper.get('[data-testid="curation-mode-site_name"]').setValue('override')
    await wrapper.get('[data-testid="curation-value-site_name"]').setValue('First name')
    await nextTick()
    await vi.advanceTimersByTimeAsync(300)
    await flushPromises()
    expect(checkName).toHaveBeenNthCalledWith(1, 'First name')

    await wrapper.get('[data-testid="curation-value-site_name"]').setValue('Second name')
    await nextTick()
    await vi.advanceTimersByTimeAsync(300)
    await flushPromises()
    expect(checkName).toHaveBeenNthCalledWith(2, 'Second name')

    pending[1]!({ coverage: 'limited', duplicate: true, message: 'Exact second-name match.' })
    await flushPromises()
    pending[0]!({ coverage: 'complete', duplicate: false, message: 'Complete miss for first name.' })
    await flushPromises()

    expect(wrapper.get('[data-testid="curation-authority-name-warning"]').text()).toContain('Exact second-name match.')
    expect(wrapper.text()).not.toContain('Complete miss for first name.')
  })

  it('allows saving when the Authority name lookup is unavailable', async () => {
    vi.useFakeTimers()
    const checkName = vi.fn().mockRejectedValue(new Error('service offline'))
    const wrapper = await mountDialog({ columns: [columns[0]!], sourceValues: { site_name: 'Source name' }, checkName })

    await wrapper.get('[data-testid="curation-mode-site_name"]').setValue('override')
    await wrapper.get('[data-testid="curation-value-site_name"]').setValue('Curated name')
    await nextTick()
    await vi.advanceTimersByTimeAsync(300)
    await flushPromises()

    expect(wrapper.get('[data-testid="curation-name-coverage"]').text()).toContain('name check is unavailable')
    expect(wrapper.get('[data-testid="confirm-new"]').attributes('disabled')).toBeUndefined()
    await wrapper.get('[data-testid="confirm-new"]').trigger('click')

    expect(wrapper.emitted('save')).toHaveLength(1)
  })
})
