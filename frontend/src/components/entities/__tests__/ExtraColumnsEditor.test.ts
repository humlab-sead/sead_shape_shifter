import { describe, expect, it } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createVuetify } from 'vuetify'
import * as components from 'vuetify/components'
import * as directives from 'vuetify/directives'

import ExtraColumnsEditor from '../ExtraColumnsEditor.vue'

async function mountEditor(props: Record<string, unknown>) {
  const wrapper = mount(ExtraColumnsEditor, {
    props,
    global: { plugins: [createVuetify({ components, directives })] },
  })
  await flushPromises()
  return wrapper
}

describe('ExtraColumnsEditor', () => {
  it('shows a green message when an extra column fills the public ID', async () => {
    const wrapper = await mountEditor({
      modelValue: { genus_id: 'sead_genus_id' },
      availableColumns: ['sead_genus_id'],
      reservedNames: ['system_id', 'sead_genus_id'],
      publicIdName: 'genus_id',
    })

    const message = wrapper.find('[data-testid="extra-column-fills-public-id"]')
    expect(message.text()).toBe("Fills the existing public ID column 'genus_id'.")
    expect(message.classes()).toContain('text-success')
    expect(wrapper.text()).not.toContain('conflicts with')
    // The message belongs to the column name and is not repeated below the expression.
    expect(wrapper.text().split('Fills the existing public ID column').length).toBe(2)
  })

  it('shows an error for a column name that already exists', async () => {
    const wrapper = await mountEditor({
      modelValue: { genus_name: 'sead_genus_id' },
      availableColumns: ['sead_genus_id', 'genus_name'],
      reservedNames: ['system_id', 'genus_name'],
      publicIdName: 'genus_id',
    })

    expect(wrapper.text()).toContain("'genus_name' conflicts with an existing or reserved result column.")
    expect(wrapper.find('[data-testid="extra-column-fills-public-id"]').exists()).toBe(false)
  })
})
