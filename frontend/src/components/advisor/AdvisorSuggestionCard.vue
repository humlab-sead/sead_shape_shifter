<template>
  <!-- All text comes from the project or the model, so it is shown as text and never as HTML. -->
  <v-card variant="outlined" class="mt-2" data-testid="advisor-suggestion">
    <v-card-title class="text-subtitle-2 text-wrap">
      Suggested change to <code>{{ suggestion.entity_name }}</code>
    </v-card-title>
    <v-card-text class="text-body-2">
      <v-alert
        v-if="suggestion.removed_settings.length > 0"
        type="warning"
        variant="tonal"
        density="compact"
        class="mb-3"
        data-testid="suggestion-removed"
      >
        This removes:
        <ul>
          <li v-for="setting in suggestion.removed_settings" :key="setting">
            <code>{{ setting }}</code>
          </li>
        </ul>
      </v-alert>

      <div
        class="difference mb-3"
        role="group"
        tabindex="0"
        aria-label="Difference from the saved entity"
        data-testid="suggestion-difference"
      >
        <div class="difference-lines">
          <div v-for="(line, index) in differenceLines" :key="index" :class="['line', line.kind]">{{ line.text }}</div>
        </div>
      </div>

      <p class="mb-3" data-testid="suggestion-rows">{{ rowCounts }}</p>

      <div v-if="suggestion.messages.length > 0" class="mb-3" data-testid="suggestion-messages">
        <strong>Messages that remain</strong>
        <ul>
          <li v-for="(message, index) in suggestion.messages" :key="index">
            {{ SEVERITY_LABELS[message.severity] }}: {{ message.text }}
          </li>
        </ul>
      </div>

      <div v-if="suggestion.not_checked.length > 0" data-testid="suggestion-not-checked">
        <strong>Not checked</strong>
        <ul>
          <li v-for="text in suggestion.not_checked" :key="text">
            <template v-for="(part, index) in splitNames(text)" :key="index"
              ><code v-if="part.isName">{{ part.text }}</code
              ><template v-else>{{ part.text }}</template></template
            >
          </li>
        </ul>
      </div>
    </v-card-text>
    <v-card-actions class="px-4">
      <span class="text-caption text-medium-emphasis">Nothing is saved yet.</span>
      <v-spacer />
      <v-btn
        color="primary"
        variant="tonal"
        size="small"
        prepend-icon="mdi-pencil"
        data-testid="suggestion-open"
        @click="emit('open')"
      >
        Open in editor
      </v-btn>
    </v-card-actions>
  </v-card>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { AdvisorSuggestion } from '@/api/advisor'
import type { ValidationSeverity } from '@/types'

const SEVERITY_LABELS: Record<ValidationSeverity, string> = { error: 'Error', warning: 'Warning', info: 'Information' }

type LineKind = 'added' | 'removed' | 'same' | 'gap'

const props = defineProps<{
  suggestion: AdvisorSuggestion
}>()

const emit = defineEmits<{
  /** The user wants to see the change in the entity editor. */
  open: []
}>()

/** The lines of the unified diff, without its two header lines. A gap stands for the lines between two parts. */
const differenceLines = computed(() => {
  const lines = props.suggestion.difference.split('\n').slice(2)
  return lines.flatMap((text, index): { text: string; kind: LineKind }[] => {
    if (text.startsWith('@@')) return index === 0 ? [] : [{ text: '⋯', kind: 'gap' }]
    return [{ text, kind: text.startsWith('+') ? 'added' : text.startsWith('-') ? 'removed' : 'same' }]
  })
})

const rowCounts = computed(() => {
  const { rows_before: before, rows_after: after } = props.suggestion
  return before === null
    ? `Rows with the change: ${after}. The saved entity cannot be previewed.`
    : `Rows: ${before} before, ${after} with the change.`
})

/** Splits a text at the names in backticks. */
function splitNames(text: string): { text: string; isName: boolean }[] {
  return text.split('`').map((part, index) => ({ text: part, isName: index % 2 === 1 }))
}
</script>

<style scoped>
ul {
  padding-left: 1.5em;
}

li {
  overflow-wrap: anywhere;
}

.difference {
  overflow-x: auto;
  border-radius: 4px;
  background: rgba(var(--v-theme-on-surface), 0.05);
  font-family: monospace;
  font-size: 0.8rem;
}

/* As wide as the longest line, so that the color of each line covers it when the user scrolls. */
.difference-lines {
  width: max-content;
  min-width: 100%;
  padding: 4px 0;
}

.line {
  min-height: 1.5em;
  padding: 0 8px;
  white-space: pre;
}

.added {
  background: rgba(var(--v-theme-success), 0.18);
}

.removed {
  background: rgba(var(--v-theme-error), 0.18);
}
</style>
