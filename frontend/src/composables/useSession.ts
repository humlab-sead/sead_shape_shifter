/**
 * Session management composable for easy integration in components.
 */

import { computed, onUnmounted } from 'vue'
import { storeToRefs } from 'pinia'
import { useSessionStore } from '@/stores/session'
import type { SessionCreateRequest } from '@/types/session'

export function useSession() {
  const sessionStore = useSessionStore()

  const {
    currentSession,
    activeSessions,
    loading,
    error,
    hasActiveSession,
    sessionId,
    projectName: projectName,
    version,
    hasConcurrentEdits,
    otherActiveSessions,
  } = storeToRefs(sessionStore)

  /**
   * Start a new editing session for a project.
   * If a session already exists for this browser, reuse it instead of creating a new one.
   */
  async function startSession(projectName: string, userId?: string) {
    // First check if we already have an active session for this project
    if (hasActiveSession.value && currentSession.value?.project_name === projectName) {
      console.debug(`Reusing existing session for project "${projectName}"`)
      // Refresh session to update last_accessed and get latest info
      try {
        await sessionStore.refreshSession()
        sessionStore.startAutoRefresh(30000)
        return currentSession.value
      } catch (err) {
        // If refresh fails, session may have expired - create new one
        console.warn('Session refresh failed, creating new session:', err)
      }
    }

    const request: SessionCreateRequest = {
      project_name: projectName,
      user_id: userId,
    }

    try {
      await sessionStore.createSession(request)

      // Start auto-refresh to detect concurrent edits
      sessionStore.startAutoRefresh(30000) // 30 seconds

      return currentSession.value
    } catch (err) {
      console.error('Failed to start session:', err)
      throw err
    }
  }

  /**
   * End the current editing session.
   */
  async function endSession() {
    try {
      await sessionStore.closeSession()
      sessionStore.stopAutoRefresh()
    } catch (err) {
      console.error('Failed to end session:', err)
      throw err
    }
  }

  /**
   * Check for concurrent editors.
   */
  function checkConcurrentEditors() {
    return {
      hasConcurrent: hasConcurrentEdits.value,
      count: otherActiveSessions.value.length,
      sessions: otherActiveSessions.value,
    }
  }

  /**
   * Show warning if there are concurrent editors.
   */
  const concurrentEditWarning = computed(() => {
    if (!hasConcurrentEdits.value) return null

    const count = otherActiveSessions.value.length
    return `${count} other user${count > 1 ? 's are' : ' is'} currently editing this project`
  })

  /**
   * Auto-cleanup on component unmount.
   */
  onUnmounted(() => {
    sessionStore.stopAutoRefresh()
  })

  return {
    // State
    currentSession,
    activeSessions,
    loading,
    error,

    // Computed
    hasActiveSession,
    sessionId,
    projectName,
    version,
    hasConcurrentEdits,
    otherActiveSessions,
    concurrentEditWarning,

    // Actions
    startSession,
    endSession,
    checkConcurrentEditors,
  }
}
