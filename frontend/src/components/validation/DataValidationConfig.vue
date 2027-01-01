<template>
  <v-expansion-panels v-model="panel" variant="accordion">
    <v-expansion-panel value="config">
      <v-expansion-panel-title>
        <div class="d-flex align-center">
          <v-icon icon="mdi-cog" class="mr-2" />
          <span class="font-weight-medium">Data Validation Options</span>
        </div>
      </v-expansion-panel-title>

      <v-expansion-panel-text>
        <v-form @submit.prevent="handleRun">
          <!-- Entity Selection -->
          <div class="mb-4">
            <v-label class="text-body-2 font-weight-medium mb-2"> Validate Specific Entities (optional) </v-label>
            <v-combobox
              v-model="selectedEntities"
              :items="availableEntities"
              multiple
              chips
              closable-chips
              clearable
              placeholder="All entities (leave empty to validate all)"
              hint="Select specific entities to validate, or leave empty for all"
              persistent-hint
            >
              <template #chip="{ item, props: chipProps }">
                <v-chip v-bind="chipProps" prepend-icon="mdi-cube" :text="item.title" />
              </template>
            </v-combobox>
          </div>

          <!-- Validation Mode -->
          <div class="mb-4">
            <v-label class="text-body-2 font-weight-medium mb-2"> Validation Mode </v-label>
            <v-radio-group v-model="validationMode" hide-details>
              <v-radio value="complete" color="info">
                <template #label>
                  <div>
                    <div class="font-weight-medium">Complete Data (Comprehensive)</div>
                    <div class="text-caption text-grey">
                      Validate using full normalized dataset. Slower but catches all issues.
                    </div>
                  </div>
                </template>
              </v-radio>
              <v-radio value="sample" color="info">
                <template #label>
                  <div>
                    <div class="font-weight-medium">Sample Data (Fast)</div>
                    <div class="text-caption text-grey">
                      Validate using a limited number of rows per entity. Foreign-key checks can report parent values as
                      missing that exist outside the sample.
                    </div>
                  </div>
                </template>
              </v-radio>
            </v-radio-group>
          </div>

          <!-- Sample Size -->
          <div v-if="validationMode === 'sample'" class="mb-4">
            <v-label class="text-body-2 font-weight-medium mb-2"> Sample Size </v-label>
            <v-slider
              v-model="sampleSize"
              :min="MIN_SAMPLE_SIZE"
              :max="MAX_SAMPLE_SIZE"
              :step="10"
              thumb-label
              color="info"
            >
              <template #append>
                <v-text-field
                  v-model.number="sampleSize"
                  type="number"
                  :min="MIN_SAMPLE_SIZE"
                  :max="MAX_SAMPLE_SIZE"
                  density="compact"
                  style="width: 100px"
                  hide-details
                  variant="outlined"
                />
              </template>
            </v-slider>
            <p class="text-caption text-grey mt-1">Largest number of rows to read for each entity (default: 1000)</p>
          </div>

          <!-- Validator Selection -->
          <div class="mb-4">
            <v-label class="text-body-2 font-weight-medium mb-2"> Validators to Run </v-label>
            <v-checkbox
              v-model="enabledValidators"
              label="Column Exists"
              value="column_exists"
              density="compact"
              hide-details
            >
              <template #label>
                <div>
                  <div class="font-weight-medium">Column Exists</div>
                  <div class="text-caption text-grey">Check if configured columns exist in the data</div>
                </div>
              </template>
            </v-checkbox>

            <v-checkbox
              v-model="enabledValidators"
              label="Natural Key Uniqueness"
              value="natural_key_uniqueness"
              density="compact"
              hide-details
            >
              <template #label>
                <div>
                  <div class="font-weight-medium">Natural Key Uniqueness</div>
                  <div class="text-caption text-grey">Check for duplicate natural keys in the data</div>
                </div>
              </template>
            </v-checkbox>

            <v-checkbox
              v-model="enabledValidators"
              label="Warn on Empty Results"
              value="non_empty_result"
              density="compact"
              hide-details
            >
              <template #label>
                <div>
                  <div class="font-weight-medium">Warn on Empty Results</div>
                  <div class="text-caption text-grey">Warn when an entity returns no data</div>
                </div>
              </template>
            </v-checkbox>
          </div>

          <!-- Actions -->
          <div class="d-flex justify-end gap-2">
            <v-btn variant="outlined" prepend-icon="mdi-refresh" @click="handleReset"> Reset to Defaults </v-btn>
            <v-btn type="submit" color="info" variant="flat" prepend-icon="mdi-play" :loading="loading">
              Run Validation
            </v-btn>
          </div>
        </v-form>
      </v-expansion-panel-text>
    </v-expansion-panel>
  </v-expansion-panels>
</template>

<script setup lang="ts">
import { ref } from 'vue'

interface Props {
  availableEntities?: string[]
  loading?: boolean
}

interface ValidationConfig {
  entities?: string[]
  sampleSize?: number
  validators?: string[]
  validationMode?: 'sample' | 'complete'
}

interface Emits {
  (e: 'run', config: ValidationConfig): void
}

withDefaults(defineProps<Props>(), {
  availableEntities: () => [],
  loading: false,
})

const emit = defineEmits<Emits>()

const MIN_SAMPLE_SIZE = 10
const MAX_SAMPLE_SIZE = 10000
const DEFAULT_SAMPLE_SIZE = 1000

// State
const panel = ref<string | undefined>('config')
const selectedEntities = ref<string[]>([])
const sampleSize = ref<number | string>(DEFAULT_SAMPLE_SIZE) // the number field gives '' when it is empty
const validationMode = ref<'sample' | 'complete'>('complete')
const enabledValidators = ref(['column_exists', 'natural_key_uniqueness', 'non_empty_result'])

// Methods
function handleReset() {
  selectedEntities.value = []
  sampleSize.value = DEFAULT_SAMPLE_SIZE
  validationMode.value = 'complete'
  enabledValidators.value = ['column_exists', 'natural_key_uniqueness', 'non_empty_result']
}

function handleRun() {
  const config: ValidationConfig = {
    validationMode: validationMode.value,
    // Send the exact selection so unchecking a check is honoured; an empty list
    // means none of the selectable checks run.
    validators: [...enabledValidators.value],
  }

  if (selectedEntities.value.length > 0) {
    config.entities = selectedEntities.value
  }

  if (validationMode.value === 'sample') {
    const rows = Math.round(Number(sampleSize.value)) || DEFAULT_SAMPLE_SIZE
    config.sampleSize = Math.min(MAX_SAMPLE_SIZE, Math.max(MIN_SAMPLE_SIZE, rows))
  }

  emit('run', config)
}
</script>
