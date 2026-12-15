import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'

import PaneDivider from '../PaneDivider.vue'

function mountDivider(width = 320) {
  return mount(PaneDivider, { props: { modelValue: width, min: 220, max: 720, label: 'Resize panes' } })
}

function pointer(target: EventTarget, type: string, clientX: number) {
  target.dispatchEvent(new MouseEvent(type, { clientX, button: 0, bubbles: true }))
}

describe('PaneDivider', () => {
  it('is a focusable vertical separator that reports its width', () => {
    const divider = mountDivider()

    expect(divider.attributes('role')).toBe('separator')
    expect(divider.attributes('aria-orientation')).toBe('vertical')
    expect(divider.attributes('tabindex')).toBe('0')
    expect(divider.attributes('aria-valuenow')).toBe('320')
    expect(divider.attributes('aria-label')).toBe('Resize panes')
  })

  it('changes the width while dragged and stops on release', () => {
    const divider = mountDivider()

    pointer(divider.element, 'pointerdown', 400)
    pointer(divider.element, 'pointermove', 460)
    pointer(divider.element, 'pointerup', 460)
    pointer(divider.element, 'pointermove', 900)

    expect(divider.emitted('update:modelValue')).toEqual([[380]])
  })

  it('keeps a dragged width within its limits', () => {
    const divider = mountDivider()

    pointer(divider.element, 'pointerdown', 400)
    pointer(divider.element, 'pointermove', -1000)
    pointer(divider.element, 'pointermove', 5000)

    expect(divider.emitted('update:modelValue')).toEqual([[220], [720]])
  })

  it('resizes from the keyboard', async () => {
    const divider = mountDivider()

    await divider.trigger('keydown', { key: 'ArrowRight' })
    await divider.trigger('keydown', { key: 'ArrowLeft' })
    await divider.trigger('keydown', { key: 'Home' })
    await divider.trigger('keydown', { key: 'End' })

    expect(divider.emitted('update:modelValue')).toEqual([[336], [304], [220], [720]])
  })

  describe('sizing a pane on its right', () => {
    function mountRight() {
      return mount(PaneDivider, { props: { modelValue: 480, min: 360, max: 900, label: 'Resize', side: 'right' } })
    }

    it('narrows the pane when dragged right, starting from the width on screen', () => {
      const divider = mountRight()
      const pane = document.createElement('div')
      Object.defineProperty(pane, 'offsetWidth', { value: 500 })
      Object.defineProperty(divider.element, 'nextElementSibling', { value: pane })

      pointer(divider.element, 'pointerdown', 400)
      pointer(divider.element, 'pointermove', 460)

      expect(divider.emitted('update:modelValue')).toEqual([[440]])
    })

    it('reverses the arrow keys and keeps Home and End', async () => {
      const divider = mountRight()

      await divider.trigger('keydown', { key: 'ArrowRight' })
      await divider.trigger('keydown', { key: 'ArrowLeft' })
      await divider.trigger('keydown', { key: 'Home' })
      await divider.trigger('keydown', { key: 'End' })

      expect(divider.emitted('update:modelValue')).toEqual([[464], [496], [360], [900]])
    })
  })

  it('ignores Alt+Arrow, which moves between rows', async () => {
    const divider = mountDivider()

    await divider.trigger('keydown', { key: 'ArrowRight', altKey: true })

    expect(divider.emitted('update:modelValue')).toBeUndefined()
  })
})
