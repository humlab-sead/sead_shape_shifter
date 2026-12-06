import { computed, onMounted, ref, watch, type Ref } from 'vue'
import { useEventListener, useResizeObserver } from '@vueuse/core'

function ancestorsOf(element: HTMLElement | null): HTMLElement[] {
  const ancestors: HTMLElement[] = []
  for (let node = element?.parentElement; node; node = node.parentElement) {
    ancestors.push(node)
  }
  return ancestors
}

function bottomSpacing(element: HTMLElement): number {
  const style = window.getComputedStyle(element)
  return [style.paddingBottom, style.borderBottomWidth, style.marginBottom].reduce(
    (sum, value) => sum + (parseFloat(value) || 0),
    0
  )
}

/**
 * Returns the height in pixels that makes `target` end at the bottom of the browser window, so the page needs no
 * scrollbar. Assumes that nothing is shown below the element except the bottom padding, border and margin of its
 * ancestors. Never returns less than `minHeight`. The value is null until the element is visible.
 */
export function useFillViewportHeight(target: Ref<HTMLElement | null>, minHeight: number): Ref<number | null> {
  const height = ref<number | null>(null)
  const ancestors = computed(() => ancestorsOf(target.value))

  function update(): void {
    const element = target.value
    if (!element) return
    const box = element.getBoundingClientRect()
    if (box.width === 0) return

    // Measured from the top of the document, so scrolling the page does not change the height.
    const top = box.top + window.scrollY
    const below = ancestors.value.reduce((sum, ancestor) => sum + bottomSpacing(ancestor), 0)
    height.value = Math.max(minHeight, Math.floor(window.innerHeight - top - below))
  }

  // Content added or removed above the element changes the size of at least one ancestor.
  useResizeObserver(ancestors, update)
  useEventListener(window, 'resize', update)
  watch(target, update, { flush: 'post' })
  onMounted(update)

  return height
}
