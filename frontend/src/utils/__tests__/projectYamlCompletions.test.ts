import type monaco from 'monaco-editor'
import { describe, expect, it, vi } from 'vitest'
import { registerProjectCompletions } from '../projectYamlCompletions'

describe('registerProjectCompletions', () => {
  it('only provides context suggestions for its editor model and returns the registration disposable', async () => {
    const disposable = { dispose: vi.fn() }
    const registerCompletionItemProvider = vi.fn().mockReturnValue(disposable)
    const monacoInstance = {
      languages: {
        registerCompletionItemProvider,
        CompletionItemKind: { Reference: 17 },
      },
    } as unknown as typeof monaco

    const editorModel = {
      getValueInRange: vi.fn().mockReturnValue('depends_on:'),
      getValue: vi.fn().mockReturnValue(''),
    } as unknown as monaco.editor.ITextModel
    const otherModel = {
      getValueInRange: vi.fn(),
      getValue: vi.fn(),
    } as unknown as monaco.editor.ITextModel
    const contextProvider = vi.fn(() => ({ entityNames: ['current-editor'], dataSourceNames: [] }))

    const registration = registerProjectCompletions(monacoInstance, editorModel, contextProvider)
    const provider = registerCompletionItemProvider.mock.calls[0]?.[1] as
      | monaco.languages.CompletionItemProvider
      | undefined
    const position = { lineNumber: 1, column: 12 } as monaco.Position
    const context: monaco.languages.CompletionContext = { triggerKind: 0 }
    const cancellationToken: monaco.CancellationToken = {
      isCancellationRequested: false,
      onCancellationRequested: () => ({ dispose: () => {} }),
    }

    expect(registration).toBe(disposable)
    expect(provider?.provideCompletionItems(otherModel, position, context, cancellationToken)).toEqual({
      suggestions: [],
    })
    expect(contextProvider).not.toHaveBeenCalled()

    expect(provider?.provideCompletionItems(editorModel, position, context, cancellationToken)).toMatchObject({
      suggestions: [{ label: 'current-editor' }],
    })
    expect(contextProvider).toHaveBeenCalledOnce()

    registration.dispose()
    expect(disposable.dispose).toHaveBeenCalledOnce()
  })
})
