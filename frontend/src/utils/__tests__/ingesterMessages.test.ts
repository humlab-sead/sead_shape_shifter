import { describe, expect, it } from 'vitest'
import { formatRowNumbers, groupIngesterMessages } from '@/utils/ingesterMessages'

const NOT_APPROVED = 'No exported local-only approval authorizes allocation for this business key'

describe('groupIngesterMessages', () => {
  it('groups messages per entity in the order they first appear', () => {
    const groups = groupIngesterMessages([
      "Entity 'genus' has 2 row(s) without a resolved target ID for 'genus_id'",
      "Entity 'taxa' has 1 row(s) without a resolved target ID for 'taxon_id'",
      `Entity 'genus' row '1': ${NOT_APPROVED}`,
    ])

    expect(groups.map((group) => [group.entity, group.count])).toEqual([
      ['genus', 2],
      ['taxa', 1],
    ])
  })

  it('combines messages that differ only in the row number and keeps every row number', () => {
    const groups = groupIngesterMessages(
      ['0', '1', '2', '5'].map((row) => `Entity 'genus' row '${row}': ${NOT_APPROVED}`)
    )

    expect(groups).toEqual([
      { entity: 'genus', count: 4, messages: [{ text: NOT_APPROVED, rows: ['0', '1', '2', '5'], count: 4 }] },
    ])
  })

  it('keeps different messages for the same entity apart', () => {
    const [group] = groupIngesterMessages([
      "Entity 'site' row '1' collides with target ID 7",
      "Entity 'site' row '2' collides with target ID 8",
    ])

    expect(group?.messages.map((message) => [message.text, message.rows])).toEqual([
      ['collides with target ID 7', ['1']],
      ['collides with target ID 8', ['2']],
    ])
  })

  it('splits text on line breaks and collects lines without an entity in one group', () => {
    const groups = groupIngesterMessages(
      `SIMS rejected the batch (HTTP 409)\n\nEntity 'site': the target model does not list these columns: x\nRun it again\nRun it again`
    )

    expect(groups).toEqual([
      {
        entity: null,
        count: 3,
        messages: [
          { text: 'SIMS rejected the batch (HTTP 409)', rows: [], count: 1 },
          { text: 'Run it again', rows: [], count: 2 },
        ],
      },
      {
        entity: 'site',
        count: 1,
        messages: [{ text: 'the target model does not list these columns: x', rows: [], count: 1 }],
      },
    ])
  })

  it('returns no groups for empty input', () => {
    expect(groupIngesterMessages('')).toEqual([])
    expect(groupIngesterMessages([])).toEqual([])
    expect(groupIngesterMessages(null)).toEqual([])
  })
})

describe('formatRowNumbers', () => {
  it('writes consecutive row numbers as ranges', () => {
    expect(formatRowNumbers(['0', '1', '2', '5', '8', '9'])).toBe('0–2, 5, 8–9')
  })

  it('sorts numbers, drops repeats and keeps row labels that are not numbers', () => {
    expect(formatRowNumbers(['10', '2', '3', '2', 'total'])).toBe('2–3, 10, total')
  })
})
