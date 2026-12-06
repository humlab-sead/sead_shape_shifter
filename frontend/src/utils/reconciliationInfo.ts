/**
 * Puts the values of a source row beside the values of one target record.
 */

import type { ReconciliationPreviewRow, ReconciliationRecordDetails } from '@/types/reconciliation'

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
    { label: 'name', sourceColumn: targetField, sourceValue: row[targetField], recordValue: record?.name },
  ]
  for (const [property, column] of Object.entries(propertyMappings)) {
    lines.push({ label: property, sourceColumn: column, sourceValue: row[column], recordValue: recordValue(property) })
  }
  const unmapped = [...Object.keys(fields), 'description'].filter((property) => !has(propertyMappings, property))
  for (const property of unmapped) {
    lines.push({ label: property, sourceColumn: null, sourceValue: undefined, recordValue: recordValue(property) })
  }
  return lines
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
  const lat1 = coordinate(row[latitudeColumn], 90)
  const lon1 = coordinate(row[longitudeColumn], 180)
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
  return Object.entries(row).filter(([column]) => !RECONCILIATION_FIELDS.has(column))
}

/** A value as text. A missing or empty value is shown as a dash. */
export function formatInfoValue(value: unknown): string {
  if (value === null || value === undefined || value === '') return '—'
  return typeof value === 'object' ? JSON.stringify(value) : String(value)
}
