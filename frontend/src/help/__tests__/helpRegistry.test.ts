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
  it('gives every topic a title', () => {
    for (const [key, topic] of Object.entries(HELP_TOPICS)) {
      expect(topic.title, `topic ${key} needs a title`).toBeTruthy()
    }
  })
})
