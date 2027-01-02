<template>
  <!-- On a narrow window, Vuetify lays the drawer over the page and would close it when the page's tab changes. -->
  <v-navigation-drawer
    v-model="isOpen"
    tag="aside"
    aria-label="Advisor"
    location="right"
    width="460"
    :scrim="false"
    disable-resize-watcher
    disable-route-watcher
    touchless
  >
    <template #prepend>
      <v-toolbar color="primary" density="compact">
        <v-toolbar-title class="text-subtitle-1">
          <v-icon size="small" class="mr-2">mdi-chat-question-outline</v-icon>
          Advisor
        </v-toolbar-title>
        <v-btn
          variant="text"
          size="small"
          prepend-icon="mdi-plus"
          data-testid="advisor-new-chat"
          :disabled="messages.length === 0 && !error"
          @click="advisorStore.startNewChat()"
        >
          New chat
        </v-btn>
        <v-btn
          icon="mdi-close"
          variant="text"
          size="small"
          aria-label="Close the Advisor"
          data-testid="advisor-close"
          @click="isOpen = false"
        />
      </v-toolbar>
      <v-alert v-if="hasUnsavedChanges" type="info" variant="tonal" density="compact" class="ma-3 mb-0">
        The Advisor sees only the saved version of this project.
      </v-alert>
    </template>

    <div ref="conversation" role="log" aria-label="Conversation" class="pa-3">
      <p v-if="messages.length === 0" class="text-body-2 text-medium-emphasis">
        Ask about this project, one of its entities, or a validation message. For example: “Why does the entity sample
        fail validation?”
      </p>
      <template v-for="(message, index) in messages" :key="index">
        <div v-if="message.role === 'user'" class="question mb-3">
          <div
            v-if="message.selection"
            class="selection text-caption text-medium-emphasis mb-1"
            data-testid="advisor-sent-selection"
          >
            <strong>{{ selectionTitle(message.selection) }}</strong>
            <div v-if="message.selection.kind === 'message'" class="selection-text">
              {{ message.selection.message.message }}
            </div>
          </div>
          <v-sheet color="primary" rounded class="question-text px-3 py-2 text-body-2">{{ message.text }}</v-sheet>
        </div>
        <div v-else class="mb-5">
          <!-- The renderer turns HTML, links, and images in the answer into text. -->
          <!-- eslint-disable-next-line vue/no-v-html -->
          <div class="answer text-body-2" data-testid="advisor-answer" v-html="renderAdvisorMarkdown(message.text)" />
          <advisor-suggestion-card
            v-if="message.suggestion"
            :suggestion="message.suggestion"
            @open="emit('open-suggestion', message.suggestion)"
          />
          <div
            v-if="message.sources.length > 0"
            class="sources text-caption text-medium-emphasis mt-2"
            data-testid="advisor-sources"
          >
            <strong>Sources</strong>
            <ul>
              <!-- eslint-disable-next-line vue/no-v-html -->
              <li v-for="source in message.sources" :key="source.label" v-html="renderAdvisorInline(source.label)" />
            </ul>
          </div>
          <div
            v-if="message.responseMs !== undefined"
            class="text-caption text-medium-emphasis mt-1"
            data-testid="advisor-response-time"
          >
            Answered in {{ (message.responseMs / 1000).toFixed(1) }} s
          </div>
        </div>
      </template>
    </div>

    <template #append>
      <v-divider />
      <div class="pa-3">
        <div v-if="loading" role="status" class="mb-3" data-testid="advisor-progress">
          <v-progress-linear indeterminate color="primary" class="mb-2" />
          <span v-if="cancelling" class="text-caption">Cancelling</span>
          <!-- eslint-disable-next-line vue/no-v-html -->
          <span v-else class="text-caption" v-html="renderAdvisorInline(progress ?? '')" />
        </div>
        <v-alert v-if="error" type="error" variant="tonal" density="compact" class="mb-3">{{ error }}</v-alert>

        <v-sheet
          v-if="selection"
          border
          rounded
          class="d-flex align-start pl-3 py-1 mb-3"
          role="group"
          aria-label="Selected for your question"
          data-testid="advisor-selection"
        >
          <div class="selection flex-grow-1 text-caption py-1">
            <strong>{{ selectionTitle(selection) }}</strong>
            <div v-if="selection.kind === 'message'" class="selection-text">{{ selection.message.message }}</div>
          </div>
          <v-btn
            icon="mdi-close"
            variant="text"
            size="x-small"
            aria-label="Remove the selected item"
            data-testid="advisor-remove-selection"
            @click="advisorStore.select(null)"
          />
        </v-sheet>

        <v-textarea
          ref="questionField"
          v-model="draft"
          label="Your question"
          data-testid="advisor-question"
          variant="outlined"
          density="compact"
          rows="2"
          max-rows="8"
          auto-grow
          hide-details
          :maxlength="MAX_QUESTION_LENGTH"
          :readonly="loading"
          @keydown.enter="handleEnter"
        />
        <div class="d-flex align-center mt-2">
          <span class="text-caption text-medium-emphasis mr-3">
            The Advisor gives advice and can be wrong. Check important answers.
          </span>
          <v-spacer />
          <v-btn
            v-if="loading"
            variant="outlined"
            data-testid="advisor-cancel"
            :loading="cancelling"
            @click="handleCancel"
          >
            Cancel
          </v-btn>
          <v-btn
            v-else
            color="primary"
            variant="flat"
            prepend-icon="mdi-send"
            data-testid="advisor-send"
            :disabled="!draft.trim()"
            @click="handleSend"
          >
            Send
          </v-btn>
        </div>
      </div>
    </template>
  </v-navigation-drawer>
</template>

<script setup lang="ts">
import { nextTick, ref, watch } from 'vue'
import { storeToRefs } from 'pinia'
import { useAdvisorStore, type AdvisorSelection } from '@/stores/advisor'
import type { AdvisorSuggestion } from '@/api/advisor'
import type { ValidationSeverity } from '@/types'
import { renderAdvisorInline, renderAdvisorMarkdown } from '@/utils/advisorMarkdown'
import AdvisorSuggestionCard from './AdvisorSuggestionCard.vue'

/** The backend rejects longer questions. */
const MAX_QUESTION_LENGTH = 4000

const SEVERITY_LABELS: Record<ValidationSeverity, string> = { error: 'Error', warning: 'Warning', info: 'Information' }

defineProps<{
  hasUnsavedChanges?: boolean
}>()

const emit = defineEmits<{
  /** The user wants to see a suggested change in the entity editor. */
  'open-suggestion': [suggestion: AdvisorSuggestion]
}>()

const isOpen = defineModel<boolean>({ required: true })

const advisorStore = useAdvisorStore()
const { messages, draft, selection, loading, cancelling, progress, error } = storeToRefs(advisorStore)

const conversation = ref<HTMLElement | null>(null)
const questionField = ref<{ focus: () => void } | null>(null)

/** Returns a short title for the selected item. The text of a validation message is shown below it. */
function selectionTitle(selected: AdvisorSelection): string {
  if (selected.kind === 'entity') return `Entity ${selected.entityName}`
  const { severity, entity } = selected.message
  return entity ? `${SEVERITY_LABELS[severity]} in ${entity}` : SEVERITY_LABELS[severity]
}

// The Send and Cancel buttons replace each other, so a clicked button disappears and would take the focus with it.
function handleSend(): void {
  questionField.value?.focus()
  void advisorStore.ask()
}

function handleCancel(): void {
  questionField.value?.focus()
  void advisorStore.cancel()
}

function handleEnter(event: KeyboardEvent): void {
  // Enter also confirms a character in some input methods.
  if (event.shiftKey || event.isComposing) return
  event.preventDefault()
  void advisorStore.ask()
}

// Keep the latest question at the top, so that a long answer can be read from its beginning.
watch(
  () => messages.value.length,
  async () => {
    await nextTick()
    const questions = conversation.value?.querySelectorAll('.question')
    questions?.[questions.length - 1]?.scrollIntoView({ block: 'start' })
  }
)

async function focusQuestion(): Promise<void> {
  await nextTick()
  if (isOpen.value) questionField.value?.focus()
}

watch(isOpen, focusQuestion)

// The chat can already be open when the user selects an item. A watcher on the selection would also take the focus
// when an item comes back with its question, while the user may be typing somewhere else.
advisorStore.$onAction(({ name, after }) => {
  if (name === 'select') after(focusQuestion)
})
</script>

<style scoped>
.question {
  margin-left: 48px;
}

.question-text {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.selection {
  min-width: 0;
  overflow-wrap: anywhere;
}

.selection-text {
  display: -webkit-box;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 3;
  line-clamp: 3;
}

.answer {
  overflow-wrap: anywhere;
}

.answer :deep(p),
.answer :deep(ul),
.answer :deep(ol),
.answer :deep(pre),
.answer :deep(table) {
  margin-bottom: 0.75em;
}

.answer :deep(h1),
.answer :deep(h2),
.answer :deep(h3),
.answer :deep(h4) {
  margin-bottom: 0.5em;
  font-size: 1rem;
  font-weight: 600;
}

.answer :deep(ul),
.answer :deep(ol),
.sources ul {
  padding-left: 1.5em;
}

.answer :deep(code),
.sources :deep(code) {
  padding: 0.1em 0.3em;
  border-radius: 4px;
  background: rgba(var(--v-theme-on-surface), 0.08);
}

.answer :deep(pre) {
  padding: 8px;
  overflow-x: auto;
  border-radius: 4px;
  background: rgba(var(--v-theme-on-surface), 0.08);
}

.answer :deep(pre code) {
  padding: 0;
  background: none;
}

.answer :deep(table) {
  display: block;
  overflow-x: auto;
  border-collapse: collapse;
}

.answer :deep(th),
.answer :deep(td) {
  padding: 4px 8px;
  border: 1px solid rgba(var(--v-border-color), var(--v-border-opacity));
  overflow-wrap: normal;
}
</style>
