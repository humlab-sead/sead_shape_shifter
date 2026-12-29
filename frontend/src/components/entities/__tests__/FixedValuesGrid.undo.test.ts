import { afterEach, describe, expect, it } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { AgGridVue } from 'ag-grid-vue3'
import type { GridApi } from 'ag-grid-community'
import { createVuetify } from 'vuetify'
import * as components from 'vuetify/components'
import * as directives from 'vuetify/directives'

import FixedValuesGrid from '../FixedValuesGrid.vue'

// Mounts the real grid: undo depends on how ag-grid reacts to the values that v-model feeds back.
const COLUMNS = ['system_id', 'method_id', 'name']
const NAME_COLUMN = 'col_2'

let wrapper: VueWrapper<any>

// ag-grid and ag-grid-vue3 defer events and option changes with setTimeout.
async function settle(): Promise<void> {
  for (let i = 0; i < 3; i += 1) {
    await new Promise((resolve) => setTimeout(resolve, 10))
    await flushPromises()
  }
}

async function mountGrid(): Promise<VueWrapper<any>> {
  wrapper = mount(FixedValuesGrid, {
    attachTo: document.body,
    props: {
      modelValue: [[1, 53, 'Sampling']],
      columns: COLUMNS,
      publicId: 'method_id',
      'onUpdate:modelValue': (value: any[][]) => wrapper.setProps({ modelValue: value }),
    },
    global: { plugins: [createVuetify({ components, directives })] },
  })
  await settle()
  return wrapper
}

function gridApi(): GridApi {
  return (wrapper.findComponent(AgGridVue).vm as any).api
}

function nameCell(): HTMLElement {
  return wrapper.element.querySelector(`.ag-row[row-index="0"] .ag-cell[col-id="${NAME_COLUMN}"]`)
}

// Types into the name cell and leaves it open, as a user does before pressing Enter or clicking away.
async function startTypingName(value: string): Promise<void> {
  gridApi().startEditingCell({ rowIndex: 0, colKey: NAME_COLUMN })
  await settle()
  const input = nameCell().querySelector('input')!
  input.value = value
  input.dispatchEvent(new Event('input', { bubbles: true }))
}

async function typeName(value: string): Promise<void> {
  await startTypingName(value)
  gridApi().stopEditing()
  await settle()
}

function button(label: string) {
  return wrapper.findAll('button').find((candidate) => candidate.text() === label)!
}

const isDisabled = (label: string): boolean => button(label).attributes('disabled') !== undefined

async function clickButton(label: string): Promise<void> {
  await button(label).trigger('click')
  await settle()
}

async function pressCtrl(key: 'z' | 'y'): Promise<void> {
  const code = key === 'z' ? 'KeyZ' : 'KeyY'
  nameCell().dispatchEvent(new KeyboardEvent('keydown', { key, code, ctrlKey: true, bubbles: true }))
  await settle()
}

const modelName = (): string => wrapper.props('modelValue')[0][2]

describe('FixedValuesGrid undo', () => {
  afterEach(() => wrapper.unmount())

  it('undoes typed cell edits one at a time with Ctrl+Z', async () => {
    await mountGrid()
    await typeName('Coring')
    await typeName('Digging')
    expect(modelName()).toBe('Digging')

    await pressCtrl('z')
    expect(modelName()).toBe('Coring')

    await pressCtrl('z')
    expect(modelName()).toBe('Sampling')
    expect(nameCell().textContent).toBe('Sampling')
  })

  it('redoes an undone edit with Ctrl+Y', async () => {
    await mountGrid()
    await typeName('Coring')
    await pressCtrl('z')
    expect(modelName()).toBe('Sampling')

    await pressCtrl('y')

    expect(modelName()).toBe('Coring')
  })

  it('shows incoming values that need type conversion', async () => {
    await mountGrid()

    await wrapper.setProps({ modelValue: [[1, '54', 'Converted']] })
    await settle()

    expect(nameCell().textContent).toBe('Converted')
  })

  it('shows values that arrive from outside, including values the grid reported before', async () => {
    await mountGrid()
    await typeName('Coring')

    await wrapper.setProps({ modelValue: [[1, 53, 'Reloaded']] })
    await settle()
    expect(nameCell().textContent).toBe('Reloaded')

    await wrapper.setProps({ modelValue: [[1, 53, 'Coring']] })
    await settle()
    expect(nameCell().textContent).toBe('Coring')
  })
})

describe('FixedValuesGrid undo and redo buttons', () => {
  afterEach(() => wrapper.unmount())

  it('are disabled until there is something to undo or redo', async () => {
    await mountGrid()

    expect(isDisabled('Undo')).toBe(true)
    expect(isDisabled('Redo')).toBe(true)
  })

  it('undo and redo a cell edit', async () => {
    await mountGrid()
    await typeName('Coring')
    expect(isDisabled('Undo')).toBe(false)

    await clickButton('Undo')
    expect(modelName()).toBe('Sampling')
    expect(isDisabled('Undo')).toBe(true)

    await clickButton('Redo')
    expect(modelName()).toBe('Coring')
    expect(isDisabled('Redo')).toBe(true)
  })

  it('work while the cell is still being edited', async () => {
    await mountGrid()
    await startTypingName('Coring')
    await settle()

    await clickButton('Undo')
    expect(modelName()).toBe('Sampling')

    // Redo brings the value back only if Undo first kept what was typed in the open cell.
    await clickButton('Redo')
    expect(modelName()).toBe('Coring')
  })

  it('are disabled once adding a row has cleared the history', async () => {
    await mountGrid()
    await typeName('Coring')

    await clickButton('Add Row')

    expect(wrapper.props('modelValue')).toHaveLength(2)
    expect(isDisabled('Undo')).toBe(true)
  })
})
