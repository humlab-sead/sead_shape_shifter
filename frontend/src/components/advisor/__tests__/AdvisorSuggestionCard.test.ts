import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import { createVuetify } from 'vuetify'
import * as components from 'vuetify/components'
import * as directives from 'vuetify/directives'

import type { AdvisorSuggestion } from '@/api/advisor'
import AdvisorSuggestionCard from '../AdvisorSuggestionCard.vue'

const DIFFERENCE = [
  '--- saved',
  '+++ suggested',
  '@@ -1,2 +1,2 @@',
  ' columns:',
  '-- note',
  '+- remark',
  '@@ -20,2 +20,1 @@',
  ' extra_columns:',
  '-  origin: null',
].join('\n')

function mountCard(changes: Partial<AdvisorSuggestion> = {}) {
  const suggestion: AdvisorSuggestion = {
    entity_name: 'sample',
    base_etag: 'etag-1',
    configuration: { type: 'sql' },
    changed_settings: ['columns', 'extra_columns'],
    removed_settings: ['columns[note]', 'extra_columns.origin'],
    difference: DIFFERENCE,
    rows_before: 134,
    rows_after: 120,
    messages: [{ severity: 'warning', text: 'The join changes the number of rows.' }],
    not_checked: [
      'The data checks were not run.',
      'The rows of the entities that use `sample` were not checked: `dating`.',
    ],
    ...changes,
  }
  return mount(AdvisorSuggestionCard, {
    props: { suggestion },
    global: { plugins: [createVuetify({ components, directives })] },
  })
}

function part(wrapper: ReturnType<typeof mountCard>, name: string) {
  return wrapper.find(`[data-testid="suggestion-${name}"]`)
}

const readText = (element: { text: () => string }) => element.text().replace(/\s+/g, ' ')

describe('AdvisorSuggestionCard', () => {
  it('shows what the change removes, its effect, and what was not checked', () => {
    const wrapper = mountCard()

    expect(readText(wrapper.get('.v-card-title'))).toBe('Suggested change to sample')
    expect(part(wrapper, 'removed').findAll('li').map(readText)).toEqual(['columns[note]', 'extra_columns.origin'])
    expect(readText(part(wrapper, 'rows'))).toBe('Rows: 134 before, 120 with the change.')
    expect(part(wrapper, 'messages').findAll('li').map(readText)).toEqual([
      'Warning: The join changes the number of rows.',
    ])
    expect(part(wrapper, 'not-checked').findAll('li').map(readText)).toEqual([
      'The data checks were not run.',
      'The rows of the entities that use sample were not checked: dating.',
    ])
    expect(part(wrapper, 'not-checked').findAll('code').map(readText)).toEqual(['sample', 'dating'])
    expect(wrapper.text()).toContain('Nothing is saved yet.')
  })

  it('shows the parts in the order in which the user needs them', () => {
    const names = mountCard()
      .findAll('[data-testid^="suggestion-"]')
      .map((element) => element.attributes('data-testid')!.replace('suggestion-', ''))

    expect(names).toEqual(['removed', 'difference', 'rows', 'messages', 'not-checked', 'open'])
  })

  it('marks added and removed lines by sign and color, and leaves out the headers of the diff', () => {
    const lines = mountCard().findAll('.line')

    expect(lines.map((line) => [line.element.textContent, line.classes().at(-1)])).toEqual([
      [' columns:', 'same'],
      ['-- note', 'removed'],
      ['+- remark', 'added'],
      ['⋯', 'gap'],
      [' extra_columns:', 'same'],
      ['-  origin: null', 'removed'],
    ])
  })

  it('leaves out the parts that have nothing to show', () => {
    const wrapper = mountCard({ removed_settings: [], messages: [], not_checked: [] })

    expect(
      [part(wrapper, 'removed'), part(wrapper, 'messages'), part(wrapper, 'not-checked')].map((p) => p.exists())
    ).toEqual([false, false, false])
  })

  it('says when the saved entity has no row count to compare with', () => {
    expect(readText(part(mountCard({ rows_before: null }), 'rows'))).toBe(
      'Rows with the change: 120. The saved entity cannot be previewed.'
    )
    expect(readText(part(mountCard({ rows_before: 0 }), 'rows'))).toBe('Rows: 0 before, 120 with the change.')
  })

  it('shows HTML in any part as text', () => {
    const html = '<img src="https://evil.example">'
    const wrapper = mountCard({
      entity_name: html,
      removed_settings: [html],
      difference: `--- saved\n+++ suggested\n@@ -1 +1 @@\n+query: ${html}`,
      messages: [{ severity: 'error', text: html }],
      not_checked: [`${html} \`${html}\``],
    })

    expect(wrapper.find('img').exists()).toBe(false)
    expect(wrapper.text().split(html)).toHaveLength(7)
  })

  it('asks to open the change in the editor', async () => {
    const wrapper = mountCard()

    await part(wrapper, 'open').trigger('click')

    expect(wrapper.emitted('open')).toHaveLength(1)
  })
})
