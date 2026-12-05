/**
 * Record Search and Browse for the row a reviewer is deciding: capabilities, request order and the selected record.
 */

import { computed, onScopeDispose, reactive, ref, watch } from 'vue'
import { useReconciliationStore } from '@/stores/reconciliation'
import type { SelectionDraftState } from '@/composables/useReviewDrafts'
import { displayedSelectionFields, selectionFieldValue } from '@/utils/selectionRecord'
import { reconciliationErrorCode, reconciliationErrorMessage } from '@/utils/reconciliationDrafts'
import type {
  ReconciliationSelectionDescriptor,
  SelectionCapabilities,
  SelectionMode,
  SelectionRecord,
} from '@/types/reconciliation'

export interface RecordSelectionOptions {
  /** Project, entity and target field. */
  scope: () => [string, string, string]
  selectionDescriptor: () => ReconciliationSelectionDescriptor | null
  /** Business key of the row being reviewed. */
  activeKey: () => string | null
  /** Called when a setting that is stored with the drafts changes. */
  onChange: () => void
}

const TYPEAHEAD_DEBOUNCE_MS = 300

export type RecordSelection = ReturnType<typeof useRecordSelection>

export function useRecordSelection(options: RecordSelectionOptions) {
  const reconciliationStore = useReconciliationStore()
  const composing = ref(false)
  const capabilities = ref<SelectionCapabilities | null>(null)
  const capabilityState = ref<'loading' | 'ready' | 'fallback'>('loading')
  const fallbackMessage = ref<string | null>(null)
  const mode = ref<SelectionMode>('search')

  const searchQuery = ref('')
  const searchState = ref<'idle' | 'loading' | 'ready' | 'empty' | 'invalid' | 'unsupported' | 'error'>('idle')
  const searchError = ref('')
  const searchMode = ref<'ranked' | 'exact'>('ranked')
  const searchResults = ref<SelectionRecord[]>([])
  const selectedRecord = ref<SelectionRecord | null>(null)

  const browseState = ref<'idle' | 'loading' | 'ready' | 'too-large' | 'unsupported' | 'error'>('idle')
  const browseError = ref('')
  const browseItems = ref<SelectionRecord[]>([])
  const browseText = ref('')
  const browseFieldFilters = reactive<Record<string, string>>({})
  const sortField = ref('name')
  const sortDirection = ref<'asc' | 'desc'>('asc')

  // A response is used only while its sequence number is still the latest one.
  let searchSequence = 0
  let browseSequence = 0
  let searchTimer: ReturnType<typeof setTimeout> | null = null

  async function loadCapabilities() {
    if (!options.selectionDescriptor()) {
      capabilityState.value = 'fallback'
      fallbackMessage.value =
        'The reconciliation service does not advertise record selection, so Search and Browse are not available for this specification.'
      return
    }

    capabilityState.value = 'loading'
    try {
      capabilities.value = await reconciliationStore.loadSelectionCapabilities(...options.scope())
      capabilityState.value = 'ready'
      const flags = capabilities.value.type
      if (
        mode.value === 'search' &&
        !flags.search_supported &&
        !flags.identifier_search_supported &&
        flags.browse_supported
      ) {
        mode.value = 'browse'
      }
      if (mode.value === 'browse') await loadBrowse()
    } catch (error) {
      capabilityState.value = 'fallback'
      fallbackMessage.value = reconciliationErrorMessage(
        error,
        'Record selection could not be started because the reconciliation service did not answer.'
      )
    }
  }

  // ---------- Ranked search and exact lookup ----------

  function invalidateSelection() {
    searchSequence += 1
    browseSequence += 1
    selectedRecord.value = null
  }

  function clearSearchResults() {
    searchResults.value = []
    searchState.value = 'idle'
  }

  /** Keeps the earlier rows in the grid, marked as searching, until the new result arrives. */
  function onQueryChange() {
    invalidateSelection()
    if (composing.value) {
      clearSearchResults()
      return
    }
    if (searchQuery.value?.trim() && options.activeKey() && capabilities.value) {
      searchState.value = 'loading'
      scheduleSearch()
    } else {
      clearSearchResults()
    }
    options.onChange()
  }

  /** Sends a pending search again after its request was discarded by a row or mode change. */
  function restartPendingSearch() {
    if (searchState.value !== 'loading') return
    clearSearchResults()
    submitSearch()
  }

  function scheduleSearch() {
    if (searchTimer !== null) clearTimeout(searchTimer)
    const sequence = searchSequence
    searchTimer = setTimeout(() => {
      searchTimer = null
      if (sequence === searchSequence) void runSearch()
    }, TYPEAHEAD_DEBOUNCE_MS)
  }

  function submitSearch() {
    if (searchTimer !== null) {
      clearTimeout(searchTimer)
      searchTimer = null
    }
    void runSearch()
  }

  function handleSearchKeydown(event: KeyboardEvent) {
    if (event.altKey && !event.ctrlKey && !event.metaKey && !event.shiftKey) return
    event.preventDefault()
    submitSearch()
  }

  async function runSearch() {
    const key = options.activeKey()
    const query = searchQuery.value.trim()
    const caps = capabilities.value
    if (!caps || !key || !query) return

    const sequence = (searchSequence += 1)
    selectedRecord.value = null
    searchError.value = ''
    searchState.value = 'loading'

    try {
      const result = await reconciliationStore.searchSelection(...options.scope(), {
        query,
        limit: caps.type.interactive_search_max_results ?? undefined,
      })
      if (sequence !== searchSequence) return
      searchMode.value = result.mode
      searchResults.value = result.items
      searchState.value = result.items.length ? 'ready' : 'empty'
    } catch (error) {
      if (sequence !== searchSequence) return
      const code = reconciliationErrorCode(error)
      const message = reconciliationErrorMessage(error, 'The search request failed.')
      if (code === 'RECORD_SELECTION_INVALID_INPUT') {
        searchState.value = 'invalid'
      } else if (code === 'RECORD_SELECTION_UNSUPPORTED') {
        searchState.value = 'unsupported'
      } else {
        searchState.value = 'error'
      }
      searchError.value = message
      searchResults.value = []
    }
  }

  function selectRecord(record: SelectionRecord) {
    // While a search is pending, the rows in the Search grid belong to an earlier query.
    if (mode.value === 'search' && searchState.value === 'loading') return
    selectedRecord.value = record
  }

  // ---------- Complete-list browse ----------

  /** Columns to show, in the order the reconciliation service declares them. */
  const browseColumns = computed(() => displayedSelectionFields(capabilities.value?.type.display_fields))

  const browseTextFields = computed(() => capabilities.value?.type.text_filter_fields ?? [])
  const browseFieldFilterDeclarations = computed(() => capabilities.value?.type.field_filters ?? [])

  const filteredBrowseItems = computed(() => {
    const needle = browseText.value.trim().toLowerCase()
    return browseItems.value.filter((record) => {
      if (needle) {
        const matchesText = browseTextFields.value.some((field) =>
          String(selectionFieldValue(record, field) ?? '')
            .toLowerCase()
            .includes(needle)
        )
        if (!matchesText) return false
      }
      return browseFieldFilterDeclarations.value.every((filter) => {
        const expected = (browseFieldFilters[filter.field] ?? '').trim()
        if (!expected) return true
        const actual = selectionFieldValue(record, filter.field)
        if (filter.operator === 'contains_ci') {
          return String(actual ?? '')
            .toLowerCase()
            .includes(expected.toLowerCase())
        }
        if (actual === null || actual === undefined) return false
        return String(actual).toLowerCase() === expected.toLowerCase()
      })
    })
  })

  function compareIds(left: SelectionRecord, right: SelectionRecord): number {
    return (left.target_id ?? 0) - (right.target_id ?? 0)
  }

  const sortedBrowseItems = computed(() => {
    const items = [...filteredBrowseItems.value]
    const field = sortField.value
    const direction = sortDirection.value === 'asc' ? 1 : -1
    return items.sort((left, right) => {
      const leftValue = selectionFieldValue(left, field)
      const rightValue = selectionFieldValue(right, field)
      const leftMissing = leftValue === null || leftValue === undefined
      const rightMissing = rightValue === null || rightValue === undefined
      if (leftMissing && rightMissing) return compareIds(left, right)
      if (leftMissing) return 1
      if (rightMissing) return -1
      if (typeof leftValue === 'number' && typeof rightValue === 'number') {
        if (leftValue !== rightValue) return (leftValue - rightValue) * direction
        return compareIds(left, right)
      }
      const sorted = String(leftValue).localeCompare(String(rightValue), 'en', { sensitivity: 'base' })
      if (sorted !== 0) return sorted * direction
      return compareIds(left, right)
    })
  })

  const visibleBrowseItems = computed(() => sortedBrowseItems.value)

  watch(visibleBrowseItems, (items) => {
    const current = selectedRecord.value
    if (mode.value === 'browse' && current && !items.some((record) => record.id === current.id)) {
      selectedRecord.value = null
    }
  })

  function onBrowseFilterChange() {
    options.onChange()
  }

  async function loadBrowse() {
    const caps = capabilities.value
    if (!caps) return
    if (!caps.type.browse_supported) {
      browseState.value = 'unsupported'
      browseError.value = 'Browse is not enabled for this target type, so the complete list is unavailable.'
      return
    }

    const sequence = (browseSequence += 1)
    browseState.value = 'loading'
    browseError.value = ''
    try {
      const result = await reconciliationStore.browseSelection(...options.scope())
      if (sequence !== browseSequence) return
      browseItems.value = result.items
      browseState.value = 'ready'
    } catch (error) {
      if (sequence !== browseSequence) return
      const code = reconciliationErrorCode(error)
      browseItems.value = []
      if (code === 'RECORD_SELECTION_TOO_LARGE') {
        browseState.value = 'too-large'
        browseError.value = reconciliationErrorMessage(error, 'The complete list is too large to browse.')
      } else if (code === 'RECORD_SELECTION_UNSUPPORTED') {
        browseState.value = 'unsupported'
        browseError.value = reconciliationErrorMessage(error, 'Browse is not enabled for this target type.')
      } else {
        browseState.value = 'error'
        browseError.value = reconciliationErrorMessage(error, 'The complete list could not be loaded.')
      }
    }
  }

  function onModeChange(value: SelectionMode) {
    const current = selectedRecord.value
    mode.value = value
    invalidateSelection()

    // Keep a selection only when the same record exists in the mode now shown.
    if (current) {
      const source = value === 'browse' ? visibleBrowseItems.value : searchResults.value
      if (source.some((record) => record.id === current.id)) selectedRecord.value = current
    }

    if (value === 'browse' && browseState.value === 'idle') void loadBrowse()
    if (value === 'search') restartPendingSearch()
    options.onChange()
  }

  function resetBrowse() {
    browseItems.value = []
    browseState.value = 'idle'
  }

  /** The settings stored with the drafts. */
  function draftState(): SelectionDraftState {
    return {
      mode: mode.value,
      searchQuery: searchQuery.value,
      browseText: browseText.value,
      browseFieldFilters: { ...browseFieldFilters },
      sortField: sortField.value,
      sortDirection: sortDirection.value,
    }
  }

  function restoreState(state: SelectionDraftState) {
    mode.value = state.mode
    searchQuery.value = state.searchQuery
    browseText.value = state.browseText
    for (const [field, value] of Object.entries(state.browseFieldFilters)) browseFieldFilters[field] = value
    sortField.value = state.sortField
    sortDirection.value = state.sortDirection
  }

  onScopeDispose(() => {
    if (searchTimer !== null) clearTimeout(searchTimer)
  })

  return {
    composing,
    capabilities,
    capabilityState,
    fallbackMessage,
    mode,
    searchQuery,
    searchState,
    searchError,
    searchMode,
    searchResults,
    selectedRecord,
    browseState,
    browseError,
    browseItems,
    browseText,
    browseColumns,
    filteredBrowseItems,
    visibleBrowseItems,
    loadCapabilities,
    invalidateSelection,
    clearSearchResults,
    resetBrowse,
    restartPendingSearch,
    onQueryChange,
    submitSearch,
    handleSearchKeydown,
    selectRecord,
    loadBrowse,
    onBrowseFilterChange,
    onModeChange,
    draftState,
    restoreState,
  }
}
