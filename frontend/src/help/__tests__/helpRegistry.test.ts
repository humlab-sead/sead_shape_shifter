import { describe, expect, it } from 'vitest'
import { DEPLOY_STRATEGIES } from '@/components/ingester/dispatchHelp'
import { HELP_TOPICS, resolveHelpTopic, type HelpContext } from '../helpRegistry'

function context(overrides: Partial<HelpContext> = {}): HelpContext {
  return {
    routeName: 'home',
    tab: null,
    ...overrides,
  }
}

describe('resolveHelpTopic', () => {
  it('returns the topic for a standalone route', () => {
    expect(resolveHelpTopic(context({ routeName: 'schema-explorer' }))?.title).toBe('Schema Explorer')
  })

  it('returns the topic for a project-detail tab', () => {
    const topic = resolveHelpTopic(context({ routeName: 'project-detail', tab: 'validation' }))
    expect(topic?.title).toBe('Validation')
  })

  it('returns the review table help for the reconciliation tab', () => {
    const topic = resolveHelpTopic(context({ routeName: 'project-detail', tab: 'reconciliation' }))
    expect(topic?.title).toBe('Reconcile & Review')
    expect(topic?.rowActions?.length).toBeGreaterThan(0)
  })

  it('explains the Change Request requirements and deploy outputs on the dispatch tab', () => {
    const topic = resolveHelpTopic(context({ routeName: 'project-detail', tab: 'dispatch' }))
    const text = JSON.stringify(topic)

    expect(topic?.title).toBe('Dispatch')
    expect(text).toContain('registered provider-schema pair')
    expect(text).toContain('missing, blank or duplicate keys stop the run')
    for (const { title, guidance } of DEPLOY_STRATEGIES) {
      expect(text).toContain(title)
      expect(text).toContain(guidance)
    }
  })

  it('returns null for an unknown route or tab', () => {
    expect(resolveHelpTopic(context({ routeName: 'unknown-route' }))).toBeNull()
    expect(resolveHelpTopic(context({ routeName: 'project-detail', tab: 'unknown-tab' }))).toBeNull()
  })

  it('ignores the project-detail tab when no tab is active', () => {
    expect(resolveHelpTopic(context({ routeName: 'project-detail', tab: null }))).toBeNull()
  })
})

describe('HELP_TOPICS', () => {
  it('lists only shortcuts that the app handles', () => {
    const keys = (topic: string) => HELP_TOPICS[topic]?.shortcuts?.map((shortcut) => shortcut.keys)

    // Nothing handles Ctrl+N or Ctrl+S on the projects page.
    expect(keys('projects')).toBeUndefined()
    // The entity editor is a persistent dialog, so Esc does not close it.
    expect(keys('project-detail-entities')).toEqual(['Ctrl+Shift+P'])
    expect(keys('project-detail-reconciliation')).toEqual([
      'Alt+Right',
      'Alt+Left',
      'Alt+Down',
      'Alt+Enter',
      'Alt+Backspace',
    ])
    expect(keys('query-tester')).toEqual(['Ctrl/Cmd+Enter'])
  })

  it('gives every topic a title', () => {
    for (const [key, topic] of Object.entries(HELP_TOPICS)) {
      expect(topic.title, `topic ${key} needs a title`).toBeTruthy()
    }
  })
})
