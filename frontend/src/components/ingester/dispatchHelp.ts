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
  guidance:
    'Review the generated deploy, revert, and verify SQL files plus the manifest before handing the package to the operator who will execute it.',
}

export const DEPLOY_STRATEGIES: DeployStrategyOption[] = [
  INLINE_INSERT,
  {
    title: 'COPY CSV Bundle',
    value: 'copy_csv',
    guidance:
      'Review the emitted SQL, manifest, and compressed table payload files before handing the bundle to the controlled SCCS runtime.',
  },
  {
    title: 'Inline Staging SQL Package',
    value: 'inline_staging',
    guidance:
      'Use this when the delivery adds child rows: the database assigns their IDs when the deploy SQL runs. The server needs a staging target schema.',
  },
]

/** Returns the guidance for a deploy output, or the inline insert guidance for an unknown value. */
export function deployStrategyGuidance(strategy: string): string {
  return (DEPLOY_STRATEGIES.find((option) => option.value === strategy) ?? INLINE_INSERT).guidance
}

export const dispatchHelp = {
  title: 'Dispatch',
  description:
    "Send the processed data of this project to a target system. The settings come from the project's options.ingesters section.",
  groups: [
    {
      title: 'SEAD Change Request',
      tips: [
        'The run uses the normalized tables from this saved project, not a workbook.',
        'The project needs a registered provider-schema pair and one fixed provider row. Both are read from the saved project.',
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
