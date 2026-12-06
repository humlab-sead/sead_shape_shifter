import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import { createVuetify } from 'vuetify'
import * as components from 'vuetify/components'
import * as directives from 'vuetify/directives'
import type { ReconciliationRecordDetails } from '@/types/reconciliation'
import ReconciliationInfoTab from '../ReconciliationInfoTab.vue'

const longText = 'A source description that is much longer than sixty characters and must stay complete in the pane.'

const record: ReconciliationRecordDetails = {
  target_id: 5112,
  type: 'site',
  name: 'Birka',
  description: 'Sediments.',
  fields: { latitude: 59.33621, longitude: 17.545465, national_id: null },
}

const defaults = {
  row: {
    local_key_value: 'A',
    site_name: 'Birka',
    lat: '59.3350',
    lon: '17.5440',
    comment: longText,
    notes: 'Saved note',
  },
  targetField: 'site_name',
  propertyMappings: { latitude: 'lat', longitude: 'lon' },
  targetId: 5112 as number | null,
  origin: 'selected candidate' as const,
  noRecordReason: '',
  record: record as ReconciliationRecordDetails | null,
  state: 'ready' as const,
  error: '',
  saved: 'Proposed',
  unsaved: 'Accept Birka (5112)',
  currentId: { id: 5112, source: { label: 'Reconciled · verified', description: '', icon: '' } },
  parentLabel: null as string | null,
}

function mountTab(props: Record<string, unknown> = {}) {
  const wrapper = mount(ReconciliationInfoTab, {
    props: { ...defaults, ...props },
    global: { plugins: [createVuetify({ components, directives })] },
  })
  const find = (id: string) => wrapper.find(`[data-testid="${id}"]`)
  return { wrapper, find, text: (id: string) => find(id).text().replace(/\s+/g, ' ') }
}

describe('ReconciliationInfoTab', () => {
  it.each([
    ['selected candidate', 'selected candidate'],
    ['selected record', 'selected record'],
    ['staged', 'staged target'],
    ['saved', 'saved target'],
    ['current', 'active ID'],
  ])('names the record shown for %s', (origin, shownAs) => {
    expect(mountTab({ origin }).text('info-heading')).toBe(`SEAD: Birka (5112), ${shownAs}`)
  })

  it('puts the source values beside the record values, with the distance', () => {
    const { text } = mountTab()

    expect(text('info-compare')).toContain('latitude (lat)59.335059.33621')
    expect(text('info-compare')).toContain('national_id ——')
    expect(text('info-compare')).toContain('Sediments.')
    expect(text('info-distance')).toContain('0.16 km')
  })

  it('gives no distance without two coordinate pairs', () => {
    expect(
      mountTab({ propertyMappings: { latitude: 'lat' } })
        .find('info-distance')
        .exists()
    ).toBe(false)
  })

  it('shows each state on its own line', () => {
    const { text, find } = mountTab()

    expect(text('info-key')).toMatch(/^Key:/)
    expect(text('info-saved')).toBe('Saved:Proposed')
    expect(text('info-unsaved')).toBe('Unsaved:Accept Birka (5112)')
    expect(text('info-current-id')).toBe('Active ID:5112 (Reconciled · verified)')
    expect(text('info-saved-notes')).toBe('Notes:Saved note')
    expect(find('info-parent').exists()).toBe(false)
  })

  it.each([
    [{ id: null, source: { label: 'Normalized', description: '', icon: '' } }, '—'],
    [{ id: null, source: { label: 'Unavailable', description: '', icon: '' } }, 'Unavailable'],
    [null, '—'],
  ])('shows a missing active ID', (currentId, shown) => {
    expect(mountTab({ currentId }).text('info-current-id')).toBe(`Active ID:${shown}`)
  })

  it('names the parent of a grouped row', () => {
    expect(mountTab({ parentLabel: 'Uppsala' }).text('info-parent')).toContain('Uppsala')
  })

  it('lists the source values and says why there is no record', () => {
    const { text, find } = mountTab({
      targetId: null,
      origin: null,
      record: null,
      state: 'idle',
      noRecordReason: 'No target ID to compare with.',
    })

    expect(text('info-no-record')).toBe('No target ID to compare with.')
    expect(text('info-compare')).toContain('59.3350')
    expect(find('info-loading').exists()).toBe(false)
  })

  it('shows that the record is loading', () => {
    expect(mountTab({ record: null, state: 'loading' }).find('info-loading').exists()).toBe(true)
  })

  it('keeps the source values and status when the record cannot be loaded', () => {
    const { text } = mountTab({ record: null, state: 'error', error: 'The service does not provide record values.' })

    expect(text('info-error')).toContain('The service does not provide record values.')
    expect(text('info-compare')).toContain('59.3350')
    expect(text('info-saved')).toContain('Proposed')
    expect(text('info-source-row')).toContain(longText)
  })

  it('lists every source column in full', () => {
    const { text } = mountTab()

    for (const column of ['site_name', 'lat', 'lon', 'comment']) expect(text('info-source-row')).toContain(column)
    expect(text('info-source-row')).toContain(longText)
    expect(text('info-source-row')).not.toContain('local_key_value')
    expect(text('info-source-row')).not.toContain('Saved note')
  })
})
