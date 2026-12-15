/**
 * The values of the target record being compared: requested only while shown, and kept for the open review.
 */

import { computed, ref, shallowReactive, watch } from 'vue'
import { useReconciliationStore } from '@/stores/reconciliation'
import { reconciliationErrorMessage } from '@/utils/reconciliationDrafts'
import type { ReconciliationRecordDetails } from '@/types/reconciliation'

export interface RecordDetailsOptions {
  /** Project, entity and target field. */
  scope: () => [string, string, string]
  targetId: () => number | null
  /** True while the record is on screen. */
  active: () => boolean
}

export function useRecordDetails(options: RecordDetailsOptions) {
  const reconciliationStore = useReconciliationStore()
  const records = shallowReactive(new Map<string, ReconciliationRecordDetails>())
  const pending = new Set<string>()
  const state = ref<'idle' | 'loading' | 'ready' | 'error'>('idle')
  const error = ref('')

  const currentKey = computed(() => {
    const targetId = options.targetId()
    return targetId === null ? null : JSON.stringify([...options.scope(), targetId])
  })
  const record = computed(() => (currentKey.value === null ? null : (records.get(currentKey.value) ?? null)))

  async function load(key: string, scope: [string, string, string], targetId: number) {
    pending.add(key)
    try {
      records.set(key, await reconciliationStore.loadRecordDetails(...scope, targetId))
      if (currentKey.value === key) state.value = 'ready'
    } catch (failure) {
      // A failure is not kept, so showing the record again asks for it again.
      if (currentKey.value !== key) return
      state.value = 'error'
      error.value = reconciliationErrorMessage(
        failure,
        'The record could not be loaded from the reconciliation service.'
      )
    } finally {
      pending.delete(key)
    }
  }

  watch(
    [currentKey, () => options.active()],
    ([key, active]) => {
      error.value = ''
      if (key !== null && records.has(key)) state.value = 'ready'
      else if (key === null || !active) state.value = 'idle'
      else {
        state.value = 'loading'
        if (!pending.has(key)) void load(key, options.scope(), options.targetId()!)
      }
    },
    { immediate: true }
  )

  return { record, state, error }
}
