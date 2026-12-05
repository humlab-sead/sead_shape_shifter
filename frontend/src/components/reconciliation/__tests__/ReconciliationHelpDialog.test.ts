import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import ReconciliationHelpDialog from '../ReconciliationHelpDialog.vue'

const slotStub = { template: '<div><slot /></div>' }

describe('ReconciliationHelpDialog', () => {
  it('explains the workflow, grid columns, view controls, shortcuts and the row action', () => {
    const wrapper = mount(ReconciliationHelpDialog, {
      props: { modelValue: true },
      global: {
        stubs: {
          VDialog: {
            props: ['modelValue'],
            template: '<div v-if="modelValue"><slot /></div>',
          },
          VExpansionPanels: slotStub,
          VExpansionPanel: slotStub,
          VExpansionPanelTitle: slotStub,
          VExpansionPanelText: slotStub,
          VCard: slotStub,
          VCardTitle: slotStub,
          VCardText: slotStub,
          VCardActions: slotStub,
          VAlert: slotStub,
          VDivider: { template: '<hr />' },
          VSpacer: { template: '<span />' },
          VIcon: { template: '<span><slot /></span>' },
          VBtn: {
            inheritAttrs: false,
            template: '<button type="button" v-bind="$attrs"><slot /></button>',
          },
        },
      },
    })

    const text = wrapper.text()
    expect(text).toContain('Find Candidates')
    expect(text).toContain('Business key')
    expect(text).toContain('Current ID')
    expect(text).not.toContain('Saved row ID')
    expect(text).not.toContain('Effective ID')
    expect(text).toContain('Score')
    expect(text).not.toContain('Review (n)')
    expect(text).toContain('To review')
    expect(text).not.toContain('Hide reviewed')
    expect(text).toContain('Candidates, Search and Browse')
    expect(text).toContain('Save and Discard')
    expect(text).toContain('highest score among the cached candidates')
    expect(text).toContain('Clear')
    expect(text).toContain('New')
    expect(text).not.toContain('Local-only')
    expect(text).toContain('Manual link')
    expect(text).toContain('Export to Mapping')
    expect(wrapper.get('[data-testid="reconciliation-help-guide"]').attributes('href')).toBe(
      '/help?doc=USER_GUIDE#reconciliation-workflow'
    )
  })
})
