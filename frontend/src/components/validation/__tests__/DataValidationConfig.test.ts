import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import { createVuetify } from 'vuetify'
import * as components from 'vuetify/components'
import * as directives from 'vuetify/directives'
import DataValidationConfig from '../DataValidationConfig.vue'

const vuetify = createVuetify({ components, directives })

function mountConfig() {
  return mount(DataValidationConfig, {
    global: {
      plugins: [vuetify],
    },
    props: {
      availableEntities: ['orders'],
      loading: false,
    },
  })
}

describe('DataValidationConfig', () => {
  it('describes the empty-result check as a warning about entities with no data', () => {
    const wrapper = mountConfig()

    expect(wrapper.text()).toContain('Warn on Empty Results')
    expect(wrapper.text()).toContain('Warn when an entity returns no data')
    expect(wrapper.text()).not.toContain('Non-Empty Result')
  })

  it('runs every selectable check by default', async () => {
    const wrapper = mountConfig()

    await wrapper.find('form').trigger('submit')

    expect(wrapper.emitted('run')).toEqual([
      [
        {
          validationMode: 'complete',
          validators: ['column_exists', 'natural_key_uniqueness', 'non_empty_result'],
        },
      ],
    ])
  })

  it('omits a check the user unchecks from the run request', async () => {
    const wrapper = mountConfig()

    await wrapper.find('input[type="checkbox"][value="non_empty_result"]').setValue(false)
    await wrapper.find('form').trigger('submit')

    expect(wrapper.emitted('run')?.[0]?.[0]).toMatchObject({
      validators: ['column_exists', 'natural_key_uniqueness'],
    })
  })

  it('sends an empty check list when every selectable check is unchecked', async () => {
    const wrapper = mountConfig()

    for (const value of ['column_exists', 'natural_key_uniqueness', 'non_empty_result']) {
      await wrapper.find(`input[type="checkbox"][value="${value}"]`).setValue(false)
    }
    await wrapper.find('form').trigger('submit')

    expect(wrapper.emitted('run')?.[0]?.[0]).toMatchObject({ validators: [] })
  })

  it('offers a sample size only for sample data and sends it with the run request', async () => {
    const wrapper = mountConfig()
    expect(wrapper.text()).not.toContain('Sample Size')

    await wrapper.find('input[type="radio"][value="sample"]').setValue()
    expect(wrapper.text()).toContain('Sample Size')
    await wrapper.find('form').trigger('submit')
    await wrapper.find('input[type="number"]').setValue('250')
    await wrapper.find('form').trigger('submit')

    expect(wrapper.emitted('run')?.map(([config]) => config)).toEqual([
      expect.objectContaining({ validationMode: 'sample', sampleSize: 1000 }),
      expect.objectContaining({ validationMode: 'sample', sampleSize: 250 }),
    ])
  })

  it.each([
    ['', 1000],
    ['3', 10],
    ['99999', 10000],
  ])('sends a sample size within the limits when the field holds "%s"', async (entered, expected) => {
    const wrapper = mountConfig()
    await wrapper.find('input[type="radio"][value="sample"]').setValue()

    await wrapper.find('input[type="number"]').setValue(entered)
    await wrapper.find('form').trigger('submit')

    expect(wrapper.emitted('run')?.[0]?.[0]).toMatchObject({ sampleSize: expected })
  })

  it('restores every check on reset', async () => {
    const wrapper = mountConfig()

    await wrapper.find('input[type="checkbox"][value="non_empty_result"]').setValue(false)
    const resetButton = wrapper.findAll('button').find((button) => button.text().includes('Reset to Defaults'))
    await resetButton?.trigger('click')
    await wrapper.find('form').trigger('submit')

    expect(wrapper.emitted('run')?.[0]?.[0]).toMatchObject({
      validators: ['column_exists', 'natural_key_uniqueness', 'non_empty_result'],
    })
  })
})
