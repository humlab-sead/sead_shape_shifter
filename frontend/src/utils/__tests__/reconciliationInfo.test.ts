import { describe, expect, it } from 'vitest'
import type { ReconciliationPreviewRow, ReconciliationRecordDetails } from '@/types'
import { compareLines, distanceKm, formatInfoValue, infoTableLines, sourceColumns } from '../reconciliationInfo'

const mappings = { latitude: 'lat', longitude: 'lon', place_name: 'parish', country: 'country_name' }

const row: ReconciliationPreviewRow = {
  site_name: 'Birka',
  lat: '59.3350',
  lon: '17.5440',
  parish: 'Adelsö',
  country_name: 'Sweden',
}

function details(fields: Record<string, unknown> = {}): ReconciliationRecordDetails {
  return {
    target_id: 5112,
    type: 'site',
    name: 'Birka',
    description: 'Sediments.',
    fields: { latitude: 59.33621, longitude: 17.545465, place_name: 'Sweden, Uppland', national_id: null, ...fields },
  }
}

describe('compareLines', () => {
  it('lists the search label, the mapped properties, the other record fields and the description', () => {
    const lines = compareLines(row, 'site_name', mappings, details())

    expect(lines).toEqual([
      { label: 'name', sourceColumn: 'site_name', sourceValue: 'Birka', recordValue: 'Birka' },
      { label: 'latitude', sourceColumn: 'lat', sourceValue: '59.3350', recordValue: 59.33621 },
      { label: 'longitude', sourceColumn: 'lon', sourceValue: '17.5440', recordValue: 17.545465 },
      { label: 'place_name', sourceColumn: 'parish', sourceValue: 'Adelsö', recordValue: 'Sweden, Uppland' },
      { label: 'country', sourceColumn: 'country_name', sourceValue: 'Sweden', recordValue: undefined },
      { label: 'national_id', sourceColumn: null, sourceValue: undefined, recordValue: null },
      { label: 'description', sourceColumn: null, sourceValue: undefined, recordValue: 'Sediments.' },
    ])
  })

  it('keeps the name and mapped lines without a record', () => {
    const lines = compareLines(row, 'site_name', { latitude: 'lat' }, null)

    expect(lines.map((line) => line.label)).toEqual(['name', 'latitude', 'description'])
    expect(lines.every((line) => line.recordValue === undefined)).toBe(true)
  })

  it('puts the record description beside a mapped description, once', () => {
    const lines = compareLines({ ...row, note: 'Mine' }, 'site_name', { description: 'note' }, details())

    expect(lines.filter((line) => line.label === 'description')).toEqual([
      { label: 'description', sourceColumn: 'note', sourceValue: 'Mine', recordValue: 'Sediments.' },
    ])
  })
})

describe('distanceKm', () => {
  it('measures the distance between the two coordinate pairs', () => {
    expect(distanceKm(row, mappings, details())).toBeCloseTo(0.16, 2)
  })

  it('is zero for identical points, including at latitude 0', () => {
    expect(distanceKm({ lat: 0, lon: '0' }, mappings, details({ latitude: 0, longitude: 0 }))).toBe(0)
  })

  it.each([
    ['without a mapped column', row, { latitude: 'lat' }, details()],
    ['without a record', row, mappings, null],
    ['without a record value', row, mappings, details({ longitude: null })],
    ['with a blank source value', { ...row, lat: '' }, mappings, details()],
    ['with a decimal comma', { ...row, lat: '59,335' }, mappings, details()],
    ['with latitude out of range', { ...row, lat: 95 }, mappings, details()],
    ['with longitude out of range', { ...row, lon: 190 }, mappings, details()],
  ])('is not given %s', (_case, source, propertyMappings, record) => {
    expect(distanceKm(source, propertyMappings, record)).toBeNull()
  })
})

describe('sourceColumns', () => {
  it('keeps real translation and metadata-named source columns without showing generated search details', () => {
    const metadata = { source_language: 'sv', target_language: 'en', terms: ['hearth'] }
    const translated: ReconciliationPreviewRow = {
      local_key_value: 'A',
      site_name: 'härd',
      translation: 'source translation',
      reconciliation_metadata: { source_value: 'source metadata', translation: metadata },
      candidates: [],
      errors: [],
    }

    expect(sourceColumns(translated)).toEqual([
      ['site_name', 'härd'],
      ['translation', 'source translation'],
      ['reconciliation_metadata', 'source metadata'],
    ])
    expect(sourceColumns({ site_name: 'härd', reconciliation_metadata: { translation: metadata } })).toEqual([
      ['site_name', 'härd'],
    ])
  })

  it('lists the source columns in order, without the reconciliation fields', () => {
    const preview: ReconciliationPreviewRow = {
      site_name: 'Birka',
      local_key_value: 'A',
      parent_key: null,
      group_child_keys: [],
      lat: 1,
      status: null,
      target_id: null,
      candidate_id: null,
      confidence: null,
      notes: null,
      curated_values: null,
      curation_source_values: {},
      candidates: [],
      errors: [],
      lon: null,
    }

    expect(sourceColumns(preview)).toEqual([
      ['site_name', 'Birka'],
      ['lat', 1],
      ['lon', null],
    ])
  })
})

describe('formatInfoValue', () => {
  it.each([
    [null, '—'],
    [undefined, '—'],
    ['', '—'],
    [0, '0'],
    [false, 'false'],
    [{ a: 1 }, '{"a":1}'],
    [[1, 2], '[1,2]'],
  ])('shows %j as %s', (value, text) => {
    expect(formatInfoValue(value)).toBe(text)
  })
})

describe('infoTableLines', () => {
  const wide: ReconciliationPreviewRow = { ...row, system_id: 11, local_key_value: 'A', notes: 'n' }

  it('puts the columns used in matching first, then the other source columns, then SEAD-only values', () => {
    const lines = infoTableLines(wide, 'site_name', mappings, details())

    expect(lines.source.map((line) => line.column)).toEqual([
      'site_name',
      'lat',
      'lon',
      'parish',
      'country_name',
      'system_id',
    ])
    expect(lines.source[0]!.matches).toEqual([{ property: 'name', value: 'Birka' }])
    expect(lines.source[1]!.matches).toEqual([{ property: 'latitude', value: 59.33621 }])
    expect(lines.source[5]!.matches).toEqual([])
    expect(lines.seadOnly).toEqual([
      { kind: 'sead', property: 'national_id', value: null },
      { kind: 'sead', property: 'description', value: 'Sediments.' },
    ])
    expect(lines.editedOnly).toEqual([])
  })

  it('lists a column once when two properties use it', () => {
    const lines = infoTableLines(
      { site_name: 'Birka', place: 'Uppland' },
      'site_name',
      { place_name: 'place', region: 'place' },
      null
    )

    expect(lines.source.find((line) => line.column === 'place')!.matches.map((match) => match.property)).toEqual([
      'place_name',
      'region',
    ])
  })

  it('keeps a matched column that the row does not have', () => {
    const lines = infoTableLines({ site_name: 'Birka' }, 'site_name', { latitude: 'lat' }, null)

    expect(lines.source.map((line) => line.column)).toEqual(['site_name', 'lat'])
    expect(lines.source[1]!.sourceValue).toBeUndefined()
  })

  it('sets an edited value on the source column of the same name, and lists the rest with their old value', () => {
    const lines = infoTableLines(
      wide,
      'site_name',
      mappings,
      null,
      { site_name: 'Curated', extra: null },
      { extra: 'old' }
    )

    expect(lines.source[0]).toMatchObject({ column: 'site_name', hasEdit: true, editedValue: 'Curated' })
    expect(lines.source[1]).toMatchObject({ column: 'lat', hasEdit: false })
    expect(lines.editedOnly).toEqual([{ kind: 'edited', column: 'extra', sourceValue: 'old', editedValue: null }])
  })
})
