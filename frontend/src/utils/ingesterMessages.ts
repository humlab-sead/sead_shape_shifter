/**
 * Groups the messages of an ingester run per entity, so that a run with many row errors stays readable.
 *
 * The backend writes messages as `Entity '<name>' row '<row>': <text>` or `Entity '<name>' <text>`.
 */

export interface IngesterMessage {
  /** The message without the entity name and row number. */
  text: string
  /** The rows the message applies to. Empty when the message names no row. */
  rows: string[]
  /** How many messages have this text. */
  count: number
}

export interface IngesterMessageGroup {
  /** The entity the messages are about, or null for messages that do not start with an entity name. */
  entity: string | null
  /** How many messages the group had before equal texts were combined. */
  count: number
  messages: IngesterMessage[]
}

const ENTITY_MESSAGE = /^Entity '([^']+)'(?: row '([^']*)')?:?\s+(.+)$/

/**
 * Groups messages per entity and combines messages that differ only in the row number.
 *
 * Accepts a list of messages or one text with a message per line. Skips empty lines. Keeps entities and
 * messages in the order they first appear.
 */
export function groupIngesterMessages(messages: string | string[] | null | undefined): IngesterMessageGroup[] {
  const lines = (Array.isArray(messages) ? messages : [messages ?? '']).flatMap((message) => message.split('\n'))
  const groups = new Map<string | null, Map<string, IngesterMessage>>()

  for (const line of lines.map((item) => item.trim()).filter(Boolean)) {
    const match = ENTITY_MESSAGE.exec(line)
    const entity = match?.[1] ?? null
    const row = match?.[2]
    const text = match?.[3] ?? line

    const byText = groups.get(entity) ?? new Map<string, IngesterMessage>()
    groups.set(entity, byText)
    const message = byText.get(text) ?? { text, rows: [], count: 0 }
    byText.set(text, message)

    message.count += 1
    if (row !== undefined) message.rows.push(row)
  }

  return [...groups].map(([entity, byText]) => {
    const grouped = [...byText.values()]
    return { entity, count: grouped.reduce((total, message) => total + message.count, 0), messages: grouped }
  })
}

/** Writes row numbers in ascending order with ranges, for example `0–2, 5`. Labels that are not numbers come last. */
export function formatRowNumbers(rows: string[]): string {
  const unique = [...new Set(rows)]
  const numbers = unique
    .filter((row) => /^\d+$/.test(row))
    .map(Number)
    .sort((a, b) => a - b)
  const labels = unique.filter((row) => !/^\d+$/.test(row))

  const ranges: [number, number][] = []
  for (const number of numbers) {
    const last = ranges[ranges.length - 1]
    if (last && number === last[1] + 1) last[1] = number
    else ranges.push([number, number])
  }

  return [...ranges.map(([first, last]) => (first === last ? `${first}` : `${first}–${last}`)), ...labels].join(', ')
}
