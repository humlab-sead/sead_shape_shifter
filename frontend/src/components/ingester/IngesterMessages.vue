<template>
  <div class="ingester-messages text-caption" data-testid="ingester-messages" tabindex="0">
    <div v-for="group in groups" :key="group.entity ?? ''" class="mt-2">
      <strong v-if="group.entity">{{ group.entity }} ({{ countLabel(group.count, 'message') }})</strong>
      <ul>
        <li v-for="message in group.messages" :key="message.text">
          {{ message.text }}
          <div v-if="message.rows.length > 0" class="text-medium-emphasis">
            {{ countLabel(message.rows.length, 'row') }}: {{ formatRowNumbers(message.rows) }}
          </div>
          <span v-else-if="message.count > 1">({{ message.count }} times)</span>
        </li>
      </ul>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { formatRowNumbers, groupIngesterMessages } from '@/utils/ingesterMessages'

/** Shows ingester messages per entity. Takes a list of messages, or one text with a message per line. */
const props = defineProps<{ messages: string | string[] }>()

const groups = computed(() => groupIngesterMessages(props.messages))

function countLabel(count: number, noun: string): string {
  return `${count} ${noun}${count === 1 ? '' : 's'}`
}
</script>

<style scoped>
.ingester-messages {
  max-height: 70vh;
  overflow-y: auto;
}

.ingester-messages ul {
  padding-left: 20px;
}
</style>
