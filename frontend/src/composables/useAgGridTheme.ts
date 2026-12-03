import { computed, type ComputedRef } from 'vue'
import { useTheme } from 'vuetify'

/**
 * Return the ag-Grid theme class that matches the active application theme.
 *
 * ag-Grid ships both material variants in one stylesheet, so switching the
 * class is enough. The auto-dark variant is not used because it follows the
 * operating system rather than the theme toggle stored by the application.
 */
export function useAgGridTheme(): ComputedRef<string> {
  const theme = useTheme()
  return computed(() => (theme.global.current.value.dark ? 'ag-theme-material-dark' : 'ag-theme-material'))
}
