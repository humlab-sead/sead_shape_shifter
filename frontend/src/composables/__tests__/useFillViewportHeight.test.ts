import { mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, nextTick, ref } from 'vue'

import { useFillViewportHeight } from '../useFillViewportHeight'

function rect(top: number, height: number, width = 800): DOMRect {
  return {
    top,
    bottom: top + height,
    height,
    width,
    left: 0,
    right: width,
    x: 0,
    y: top,
    toJSON: () => ({}),
  } as DOMRect
}

async function mountFilled(top: number, width = 800) {
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(() => rect(top, 100, width))
  const Host = defineComponent({
    setup() {
      const target = ref<HTMLElement | null>(null)
      const height = useFillViewportHeight(target, 240)
      return () =>
        h('div', { style: 'padding-bottom: 16px' }, [h('div', { ref: target, 'data-height': height.value ?? 'unset' })])
    },
  })
  const wrapper = mount(Host, { attachTo: document.body })
  await nextTick()
  await nextTick()
  return wrapper
}

describe('useFillViewportHeight', () => {
  afterEach(() => {
    vi.restoreAllMocks()
    window.innerHeight = 768
    document.body.innerHTML = ''
  })

  it('fills the window below the element, leaving room for ancestor bottom spacing', async () => {
    window.innerHeight = 1000
    const wrapper = await mountFilled(400)

    expect(wrapper.get('[data-height]').attributes('data-height')).toBe('584')
  })

  it('keeps the minimum height in a short window', async () => {
    window.innerHeight = 500
    const wrapper = await mountFilled(400)

    expect(wrapper.get('[data-height]').attributes('data-height')).toBe('240')
  })

  it('follows window resizing', async () => {
    window.innerHeight = 1000
    const wrapper = await mountFilled(400)

    window.innerHeight = 800
    window.dispatchEvent(new Event('resize'))
    await nextTick()

    expect(wrapper.get('[data-height]').attributes('data-height')).toBe('384')
  })

  it('does not set a height while the element is hidden', async () => {
    const wrapper = await mountFilled(0, 0)

    expect(wrapper.get('[data-height]').attributes('data-height')).toBe('unset')
  })
})
