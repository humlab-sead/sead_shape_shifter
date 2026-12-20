import { describe, expect, it } from 'vitest'

import {
  applySuggestionToExpression,
  analyzeExtraColumnExpression,
  extractFormulaReferences,
  extractInterpolationReferences,
  formatExtraColumnEditorValue,
  getExtraColumnDiagnostics,
  getExtraColumnSuggestions,
  parseExtraColumnConstantLiteral,
  parseExtraColumnEditorValue,
} from '../extraColumnsEditorUtils'

describe('extraColumnsEditorUtils', () => {
  it('extracts interpolation references', () => {
    expect(extractInterpolationReferences('{first_name} {last_name}')).toEqual(['first_name', 'last_name'])
  })

  it('extracts interpolation references with non-ASCII column names', () => {
    expect(extractInterpolationReferences('ArboDat {Ökogruppe}')).toEqual(['Ökogruppe'])
  })

  it('extracts formula references without DSL function names', () => {
    expect(extractFormulaReferences('=concat(upper(code), trim(name))')).toEqual(['code', 'name'])
    expect(extractFormulaReferences("=map_value(code, 'A', 1)")).toEqual(['code'])
  })

  it('classifies copy expressions using available columns', () => {
    expect(analyzeExtraColumnExpression('existing_column', ['existing_column']).kind).toBe('copy')
  })

  it('classifies interpolation and formula expressions', () => {
    expect(analyzeExtraColumnExpression('{first} {last}').kind).toBe('interpolation')
    expect(analyzeExtraColumnExpression('=concat(first, last)').kind).toBe('formula')
  })

  it('classifies non-ASCII interpolations instead of constants', () => {
    const analysis = analyzeExtraColumnExpression('ArboDat {Ökogruppe}', ['Ökogruppe'])
    expect(analysis.kind).toBe('interpolation')
    expect(analysis.references).toEqual(['Ökogruppe'])
  })

  it('parses constant scalar literals for save', () => {
    expect(parseExtraColumnConstantLiteral('11')).toBe(11)
    expect(parseExtraColumnConstantLiteral('11.5')).toBe(11.5)
    expect(parseExtraColumnConstantLiteral('true')).toBe(true)
    expect(parseExtraColumnConstantLiteral('null')).toBeNull()
    expect(parseExtraColumnConstantLiteral('literal')).toBe('literal')
  })

  it('parses only constant expressions as scalars', () => {
    expect(parseExtraColumnEditorValue('11', ['sample_code'])).toBe(11)
    expect(parseExtraColumnEditorValue('sample_code', ['sample_code'])).toBe('sample_code')
    expect(parseExtraColumnEditorValue('{sample_code}', ['sample_code'])).toBe('{sample_code}')
    expect(parseExtraColumnEditorValue('=concat(sample_code)', ['sample_code'])).toBe('=concat(sample_code)')
  })

  it('formats existing scalar values for editor display', () => {
    expect(formatExtraColumnEditorValue(11)).toBe('11')
    expect(formatExtraColumnEditorValue(11.5)).toBe('11.5')
    expect(formatExtraColumnEditorValue(true)).toBe('true')
    expect(formatExtraColumnEditorValue(null)).toBeNull()
  })

  it('reports duplicate and reserved-name conflicts', () => {
    const diagnostics = getExtraColumnDiagnostics(
      [
        { column: 'system_id', source: 'sample_code' },
        { column: 'system_id', source: '{sample_code}' },
      ],
      0,
      {
        reservedNames: ['system_id', 'sample_code'],
        availableColumns: ['sample_code'],
      }
    )

    expect(
      diagnostics.some((diagnostic) => diagnostic.severity === 'error' && diagnostic.message.includes('Duplicate'))
    ).toBe(true)
    expect(
      diagnostics.some((diagnostic) => diagnostic.severity === 'error' && diagnostic.message.includes('reserved'))
    ).toBe(true)
  })

  describe('extra column that fills the public ID', () => {
    const diagnose = (source: string | null, availableColumns = ['sead_genus_id', 'genus_name']) =>
      getExtraColumnDiagnostics([{ column: 'genus_id', source }], 0, {
        reservedNames: ['system_id'],
        availableColumns,
        publicIdName: 'genus_id',
      })

    it.each(['sead_genus_id', 'SEAD_GENUS_ID', '=to_int(sead_genus_id)', '{sead_genus_id}'])(
      'reports success for %s',
      (source) => {
        const diagnostics = diagnose(source)

        expect(diagnostics.filter((diagnostic) => diagnostic.severity === 'success')).toEqual([
          { severity: 'success', message: "Fills the existing public ID column 'genus_id'." },
        ])
        expect(diagnostics.some((diagnostic) => diagnostic.severity === 'error')).toBe(false)
      }
    )

    it.each(['clean_id', 'CLEAN_ID'])('reports an error for %s, which names another derived column', (source) => {
      const diagnostics = getExtraColumnDiagnostics(
        [
          { column: 'clean_id', source: '=to_int(sead_genus_id)' },
          { column: 'genus_id', source },
        ],
        1,
        {
          reservedNames: ['system_id'],
          availableColumns: ['sead_genus_id', 'clean_id'],
          publicIdName: 'genus_id',
        }
      )

      expect(diagnostics.some((diagnostic) => diagnostic.severity === 'success')).toBe(false)
      expect(diagnostics.filter((diagnostic) => diagnostic.severity === 'error')).toEqual([
        {
          severity: 'error',
          message: `'${source}' is a derived column, which cannot be copied by name, so every row would get the text as public ID. Use a source column or a formula.`,
        },
      ])
    })

    it.each(['sead_genusid', '5', '==5'])('reports an error for the constant %s', (source) => {
      const diagnostics = diagnose(source)

      expect(diagnostics.some((diagnostic) => diagnostic.severity === 'success')).toBe(false)
      expect(
        diagnostics.some((diagnostic) => diagnostic.severity === 'error' && diagnostic.message.includes(source))
      ).toBe(true)
    })

    it('does not call a value unknown before the column names are loaded', () => {
      expect(diagnose('sead_genus_id', []).some((diagnostic) => diagnostic.severity === 'error')).toBe(false)
    })

    it('does not claim to fill the column when the expression is empty', () => {
      const severities = diagnose(null).map((diagnostic) => diagnostic.severity)

      expect(severities).toEqual(['info'])
    })
  })

  it('warns when interpolation references are not currently available', () => {
    const diagnostics = getExtraColumnDiagnostics([{ column: 'label', source: '{country_name} / {sample_code}' }], 0, {
      reservedNames: [],
      availableColumns: ['sample_code'],
    })

    expect(
      diagnostics.some((diagnostic) => diagnostic.message.includes('Interpolates: country_name, sample_code'))
    ).toBe(true)
    expect(
      diagnostics.some((diagnostic) => diagnostic.severity === 'warning' && diagnostic.message.includes('country_name'))
    ).toBe(true)
  })

  it('reports non-ASCII column interpolation instead of a constant', () => {
    const diagnostics = getExtraColumnDiagnostics([{ column: 'abbreviation', source: 'ArboDat {Ökogruppe}' }], 0, {
      reservedNames: [],
      availableColumns: ['Ökogruppe'],
    })

    expect(diagnostics.some((diagnostic) => diagnostic.message.includes('Interpolates: Ökogruppe'))).toBe(true)
    expect(diagnostics.some((diagnostic) => diagnostic.message.includes('constant literal'))).toBe(false)
  })

  it('suggests placeholders for empty or interpolation expressions', () => {
    expect(getExtraColumnSuggestions('', ['sample_code', 'country_name'])).toEqual([
      { label: '{sample_code}', value: '{sample_code}', category: 'placeholder' },
      { label: '{country_name}', value: '{country_name}', category: 'placeholder' },
    ])
  })

  it('suggests functions and raw columns for formula expressions', () => {
    const suggestions = getExtraColumnSuggestions('=concat(code)', ['code', 'name'])

    expect(suggestions.some((suggestion) => suggestion.category === 'function' && suggestion.value === 'upper()')).toBe(
      true
    )
    expect(
      suggestions.some((suggestion) => suggestion.category === 'function' && suggestion.value === 'map_value()')
    ).toBe(true)
    expect(suggestions.some((suggestion) => suggestion.category === 'column' && suggestion.value === 'name')).toBe(true)
  })

  it('applies suggestions based on expression mode', () => {
    expect(
      applySuggestionToExpression('', { label: 'concat()', value: 'concat()', category: 'function' }, ['code'])
    ).toBe('=concat()')

    expect(
      applySuggestionToExpression(
        '{sample_code}',
        { label: '{country_name}', value: '{country_name}', category: 'placeholder' },
        ['sample_code']
      )
    ).toBe('{sample_code} {country_name}')

    expect(
      applySuggestionToExpression('=concat(code', { label: 'name', value: 'name', category: 'column' }, [
        'code',
        'name',
      ])
    ).toBe('=concat(code, name')
  })
})
