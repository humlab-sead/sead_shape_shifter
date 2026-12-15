<template>
  <div
    class="pane-divider"
    role="separator"
    aria-orientation="vertical"
    tabindex="0"
    :aria-label="label"
    :aria-valuenow="modelValue"
    :aria-valuemin="min"
    :aria-valuemax="max"
    @pointerdown="startDrag"
    @pointermove="drag"
    @pointerup="stopDrag"
    @pointercancel="stopDrag"
    @lostpointercapture="stopDrag"
    @keydown="onKeydown"
  />
</template>

<script setup lang="ts">
interface Props {
  /** Width in pixels of the pane on `side` of the divider. */
  modelValue: number
  min: number
  max: number
  label: string
  /** The side of the divider that the sized pane is on. */
  side?: 'left' | 'right'
}

const props = withDefaults(defineProps<Props>(), { side: 'left' })

/** Moving the divider right widens a pane on its left and narrows one on its right. */
const direction = () => (props.side === 'right' ? -1 : 1)

const emit = defineEmits<{
  'update:modelValue': [width: number]
}>()

const KEY_STEP = 16

let dragStart: { x: number; width: number } | null = null

function resize(width: number) {
  emit('update:modelValue', Math.round(Math.min(props.max, Math.max(props.min, width))))
}

function startDrag(event: PointerEvent) {
  if (event.button !== 0) return
  const divider = event.currentTarget as HTMLElement
  // The layout can show the pane narrower than the requested width, so start from what is on screen.
  const pane = props.side === 'right' ? divider.nextElementSibling : divider.previousElementSibling
  const shownWidth = (pane as HTMLElement | null)?.offsetWidth
  dragStart = { x: event.clientX, width: shownWidth || props.modelValue }
  divider.setPointerCapture?.(event.pointerId)
  // Stops the drag from selecting text in the panes.
  event.preventDefault()
}

function drag(event: PointerEvent) {
  if (dragStart) resize(dragStart.width + direction() * (event.clientX - dragStart.x))
}

function stopDrag() {
  dragStart = null
}

function onKeydown(event: KeyboardEvent) {
  if (event.altKey || event.ctrlKey || event.metaKey) return
  const widths: Record<string, number> = {
    ArrowLeft: props.modelValue - direction() * KEY_STEP,
    ArrowRight: props.modelValue + direction() * KEY_STEP,
    Home: props.min,
    End: props.max,
  }
  const width = widths[event.key]
  if (width === undefined) return
  event.preventDefault()
  resize(width)
}
</script>

<style scoped>
.pane-divider {
  display: flex;
  justify-content: center;
  cursor: col-resize;
  touch-action: none;
}

.pane-divider::before {
  content: '';
  width: 4px;
  border-radius: 2px;
  background-color: rgba(var(--v-theme-on-surface), 0.16);
}

.pane-divider:hover::before,
.pane-divider:active::before,
.pane-divider:focus-visible::before {
  background-color: rgb(var(--v-theme-primary));
}

.pane-divider:focus-visible {
  outline: none;
}
</style>
