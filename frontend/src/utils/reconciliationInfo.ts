/**
 * Puts the values of a source row beside the values of one target record.
 */

import type { ReconciliationPreviewRow, ReconciliationRecordDetails } from '@/types/reconciliation'
import { sourceValue } from '@/utils/reconciliationReview'

/** Which target ID the record being shown belongs to. */
export type RecordOrigin = 'selected candidate' | 'selected record' | 'staged' | 'saved' | 'current'

export interface CompareLine {
  label: string
  /** The source column behind the line, or null when no column is compared. */
  sourceColumn: string | null
  sourceValue: unknown
  recordValue: unknown
}

/** Preview row fields that reconciliation adds to the source columns. */
const RECONCILIATION_FIELDS = new Set([
  'local_key_value',
  'parent_key',
  'group_child_keys',
  'status',
  'target_id',
  'candidate_id',
  'confidence',
  'notes',
  'curated_values',
  'curation_source_values',
  'candidates',
  'errors',
])

const EARTH_RADIUS_KM = 6371

const has = (values: object, key: string) => Object.prototype.hasOwnProperty.call(values, key)

/** Returns the search label line, one line per mapped property, the other record fields, then the description. */
export function compareLines(
  row: ReconciliationPreviewRow,
  targetField: string,
  propertyMappings: Record<string, string>,
  record: ReconciliationRecordDetails | null
): CompareLine[] {
  const fields = record?.fields ?? {}
  const recordValue = (property: string) => {
    if (property === 'description') return record?.description
    return has(fields, property) ? fields[property] : undefined
  }
  const lines: CompareLine[] = [
    { label: 'name', sourceColumn: targetField, sourceValue: sourceValue(row, targetField), recordValue: record?.name },
  ]
  for (const [property, column] of Object.entries(propertyMappings)) {
    lines.push({
      label: property,
      sourceColumn: column,
      sourceValue: sourceValue(row, column),
      recordValue: recordValue(property),
    })
  }
  const unmapped = [...Object.keys(fields), 'description'].filter((property) => !has(propertyMappings, property))
  for (const property of unmapped) {
    lines.push({ label: property, sourceColumn: null, sourceValue: undefined, recordValue: recordValue(property) })
  }
  return lines
}

/** One SEAD value shown on a source column's line. */
export interface RowTableMatch {
  /** The SEAD property compared with the column, such as `name` or `latitude`. */
  property: string
  value: unknown
}

/** A source column, with the SEAD values compared with it and the value a New decision sets for it. */
export interface RowTableSourceLine {
  kind: 'source'
  column: string
  sourceValue: unknown
  /** Empty when the column is not used in matching. */
  matches: RowTableMatch[]
  hasEdit: boolean
  editedValue: unknown
}

/** A SEAD value that no source column is compared with. */
export interface RowTableSeadLine {
  kind: 'sead'
  property: string
  value: unknown
}

/** A column a New decision sets that is not a source column. `sourceValue` is the value before the edit. */
export interface RowTableEditLine {
  kind: 'edited'
  column: string
  sourceValue: unknown
  editedValue: unknown
}

export interface InfoTableLines {
  source: RowTableSourceLine[]
  seadOnly: RowTableSeadLine[]
  editedOnly: RowTableEditLine[]
}

/**
 * Builds the lines of the Info table: every source column once, with the SEAD values compared with it,
 * then the SEAD values with no source column, then the New values that are not source columns.
 * Columns used in matching come first, in the order of the comparison.
 */
export function infoTableLines(
  row: ReconciliationPreviewRow,
  targetField: string,
  propertyMappings: Record<string, string>,
  record: ReconciliationRecordDetails | null,
  curatedValues: Record<string, unknown> = {},
  curationSourceValues: Record<string, unknown> = {}
): InfoTableLines {
  const compared = compareLines(row, targetField, propertyMappings, record)
  const matchesByColumn = new Map<string, RowTableMatch[]>()
  for (const line of compared) {
    if (line.sourceColumn === null) continue
    const matches = matchesByColumn.get(line.sourceColumn) ?? []
    matches.push({ property: line.label, value: line.recordValue })
    matchesByColumn.set(line.sourceColumn, matches)
  }

  const sourceLine = (column: string, matches: RowTableMatch[]): RowTableSourceLine => ({
    kind: 'source',
    column,
    sourceValue: sourceValue(row, column),
    matches,
    hasEdit: has(curatedValues, column),
    editedValue: curatedValues[column],
  })
  const source = [...matchesByColumn].map(([column, matches]) => sourceLine(column, matches))
  for (const [column] of sourceColumns(row)) {
    if (!matchesByColumn.has(column)) source.push(sourceLine(column, []))
  }

  const seadOnly = compared
    .filter((line) => line.sourceColumn === null)
    .map((line): RowTableSeadLine => ({ kind: 'sead', property: line.label, value: line.recordValue }))
  const shown = new Set(source.map((line) => line.column))
  const editedOnly = Object.entries(curatedValues)
    .filter(([column]) => !shown.has(column))
    .map(
      ([column, editedValue]): RowTableEditLine => ({
        kind: 'edited',
        column,
        sourceValue: curationSourceValues[column],
        editedValue,
      })
    )
  return { source, seadOnly, editedOnly }
}

/** A coordinate in decimal degrees written with a decimal point, within `limit` either side of zero. */
function coordinate(value: unknown, limit: number): number | null {
  if (typeof value !== 'number' && (typeof value !== 'string' || !value.trim())) return null
  const degrees = Number(value)
  return Number.isFinite(degrees) && Math.abs(degrees) <= limit ? degrees : null
}

/** Distance between the mapped source coordinates and the record's, or null unless both pairs are complete. */
export function distanceKm(
  row: ReconciliationPreviewRow,
  propertyMappings: Record<string, string>,
  record: ReconciliationRecordDetails | null
): number | null {
  const { latitude: latitudeColumn, longitude: longitudeColumn } = propertyMappings
  if (!record || !latitudeColumn || !longitudeColumn) return null
  const lat1 = coordinate(sourceValue(row, latitudeColumn), 90)
  const lon1 = coordinate(sourceValue(row, longitudeColumn), 180)
  const lat2 = coordinate(record.fields.latitude, 90)
  const lon2 = coordinate(record.fields.longitude, 180)
  if (lat1 === null || lon1 === null || lat2 === null || lon2 === null) return null

  const radians = (degrees: number) => (degrees * Math.PI) / 180
  const haversine =
    Math.sin(radians(lat2 - lat1) / 2) ** 2 +
    Math.cos(radians(lat1)) * Math.cos(radians(lat2)) * Math.sin(radians(lon2 - lon1) / 2) ** 2
  return 2 * EARTH_RADIUS_KM * Math.asin(Math.min(1, Math.sqrt(haversine)))
}

/** The source columns of a preview row, in order. */
export function sourceColumns(row: ReconciliationPreviewRow): [string, unknown][] {
  return Object.entries(row).flatMap(([column, value]): [string, unknown][] => {
    if (column === 'reconciliation_metadata') {
      if (!value || typeof value !== 'object' || Array.isArray(value)) return [[column, value]]
      return row.reconciliation_metadata && has(row.reconciliation_metadata, 'source_value')
        ? [[column, sourceValue(row, column)]]
        : []
    }
    return RECONCILIATION_FIELDS.has(column) ? [] : [[column, value]]
  })
}

/** A value as text. A missing or empty value is shown as a dash. */
export function formatInfoValue(value: unknown): string {
  if (value === null || value === undefined || value === '') return '—'
  return typeof value === 'object' ? JSON.stringify(value) : String(value)
}
