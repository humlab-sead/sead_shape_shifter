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
        <v-sheet v-if="message.role === 'user'" color="primary" rounded class="question px-3 py-2 mb-3 text-body-2">
          {{ message.text }}
        </v-sheet>
        <div v-else class="mb-5">
          <!-- The renderer turns HTML, links, and images in the answer into text. -->
          <!-- eslint-disable-next-line vue/no-v-html -->
          <div class="answer text-body-2" data-testid="advisor-answer" v-html="renderAdvisorMarkdown(message.text)" />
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
import { useAdvisorStore } from '@/stores/advisor'
import { renderAdvisorInline, renderAdvisorMarkdown } from '@/utils/advisorMarkdown'

/** The backend rejects longer questions. */
const MAX_QUESTION_LENGTH = 4000

defineProps<{
  hasUnsavedChanges?: boolean
}>()

const isOpen = defineModel<boolean>({ required: true })

const advisorStore = useAdvisorStore()
const { messages, draft, loading, cancelling, progress, error } = storeToRefs(advisorStore)

const conversation = ref<HTMLElement | null>(null)
const questionField = ref<{ focus: () => void } | null>(null)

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

watch(isOpen, async (open) => {
  if (!open) return
  await nextTick()
  questionField.value?.focus()
})
</script>

<style scoped>
.question {
  margin-left: 48px;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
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
