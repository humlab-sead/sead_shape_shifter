/** Deploy output choices and Context Help text for the Dispatch tab. */

export interface DeployStrategyOption {
  title: string
  value: string
  /** What the operator should check, or when to choose this output. */
  guidance: string
}

const INLINE_INSERT: DeployStrategyOption = {
  title: 'Inline SQL Insert Package',
  value: 'inline_insert',
  guidance: 'The package uses inline SQL insert statements.',
}

export const DEPLOY_STRATEGIES: DeployStrategyOption[] = [
  INLINE_INSERT,
  {
    title: 'COPY CSV Bundle',
    value: 'copy_csv',
    guidance: 'The package uses copy-statements to load data.',
  },
  {
    title: 'Inline Staging SQL Package',
    value: 'inline_staging',
    guidance: 'The package loads data into server-side staging tables for resolving of parent-child relationships.',
  },
]

/** Returns the guidance for a deploy output, or the inline insert guidance for an unknown value. */
export function deployStrategyGuidance(strategy: string): string {
  return (DEPLOY_STRATEGIES.find((option) => option.value === strategy) ?? INLINE_INSERT).guidance
}

export const dispatchHelp = {
  title: 'Dispatch',
  description:
    "Dispatches the processed data of this project to disk. The settings come from the project's options.ingesters section.",
  groups: [
    {
      title: 'SEAD Change Request',
      tips: [
        'The project needs a registered provider-schema pair and one fixed provider row.',
        'Every tracked entity needs declared business keys; missing, blank or duplicate keys stop the run.',
        'Run <strong>Validate</strong> first, then <strong>Dispatch</strong>, and review the deploy bundle.',
        'You need <strong>Execute</strong> access to the project.',
      ],
    },
    {
      title: 'Deploy output',
      tips: DEPLOY_STRATEGIES.map(({ title, guidance }) => `<strong>${title}:</strong> ${guidance}`),
    },
  ],
  tips: ['Point at a field, or move to it with the Tab key, to see what it is for.'],
}
