import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import FieldTooltip from '../FieldTooltip.vue'

function mountTooltip() {
  return mount(FieldTooltip, {
    props: { text: 'What the field is for' },
    slots: { default: '<input />' },
    global: {
      stubs: { VTooltip: { name: 'VTooltip', props: ['modelValue', 'text', 'activator'], template: '<span />' } },
    },
  })
}

describe('FieldTooltip', () => {
  it('attaches the help text to the field in the slot', () => {
    const tooltip = mountTooltip().getComponent({ name: 'VTooltip' })

    expect(tooltip.props('text')).toBe('What the field is for')
    expect(tooltip.props('activator')).toBe('parent')
  })

  it('opens on keyboard focus and closes when the focus leaves', async () => {
    const wrapper = mountTooltip()
    const tooltip = wrapper.getComponent({ name: 'VTooltip' })

    await wrapper.get('input').trigger('focusin')
    expect(tooltip.props('modelValue')).toBe(true)

    await wrapper.get('input').trigger('focusout')
    expect(tooltip.props('modelValue')).toBe(false)
  })

  it.each([
    ['mouse', false],
    ['touch', true],
  ])('sets open to the expected value after focus from %s', async (pointerType, open) => {
    const wrapper = mountTooltip()

    await wrapper.get('input').trigger('pointerdown', { pointerType })
    await wrapper.get('input').trigger('focusin')

    expect(wrapper.getComponent({ name: 'VTooltip' }).props('modelValue')).toBe(open)
  })
})
