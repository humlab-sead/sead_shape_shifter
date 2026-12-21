<template>
  <div class="mb-2" @pointerdown="onPointerDown" @focusin="onFocusIn" @focusout="open = false">
    <slot />
    <v-tooltip v-model="open" activator="parent" location="top" max-width="360" open-delay="300" :text="text" />
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'

/** Shows help text for the form field in the slot when it is pointed at or reached with the keyboard. */
defineProps<{ text: string }>()

const open = ref(false)
let focusComesFromMouse = false

function onPointerDown(event: PointerEvent) {
  focusComesFromMouse = event.pointerType === 'mouse'
}

/** Opens the tooltip for keyboard and touch focus. After a mouse click it would stay open while the user types. */
function onFocusIn() {
  if (!focusComesFromMouse) open.value = true
  focusComesFromMouse = false
}
</script>
