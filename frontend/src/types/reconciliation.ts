/**
 * TypeScript types for entity reconciliation.
 */

export interface ReconciliationSource {
  data_source: string
  type: string
  query: string
}

export interface ReconciliationTypeOption {
  id: string
  name: string
  disabled?: boolean
}

export interface ReconciliationManifest {
  supportedTypes: ReconciliationTypeOption[]
  propertiesByType: Record<string, string[]>
  /** Versioned record-selection extension; null when the service does not publish a valid one. */
  selection: ReconciliationSelectionDescriptor | null
}

/**
 * Same-service record-selection discovery metadata advertised by the Authority Service.
 */
export interface ReconciliationSelectionDescriptor {
  version: number
  typesPath: string
}

export type ReconciliationManifestResult =
  | { status: 'valid'; manifest: ReconciliationManifest }
  | { status: 'error'; error: string }

export interface ReconciliationCompatibility {
  status: 'supported' | 'unsupported' | 'unknown' | 'disabled'
  canMatch: boolean
  message: string | null
}

export interface ReconciliationRemote {
  service_type?: string | null // Must match reconciliation.supportedTypes
  columns?: string[] // Additional columns for display/matching
}

export interface ResolvedEntityPair {
  local_key_value: string
  source_value: unknown
  status: ReconciliationDecisionStatus
  target_id: number | null
  candidate_id?: string | null
  confidence?: number | null
  notes?: string | null
  created_at?: string | null
  created_by?: string | null
  last_modified?: string | null
  curated_values?: CuratedValues | null
}

export type ReconciliationDecisionStatus = 'proposed' | 'accepted' | 'rejected' | 'local-only'
export type CuratedScalar = string | number | boolean | null
export type CuratedValues = Record<string, CuratedScalar>

export interface CurationColumnOption {
  name: string
  required: boolean
  nullable: boolean | null
  type: string | null
  allowed_values: Array<string | number | boolean>
  is_name: boolean
}

export interface CurationOptionsResponse {
  available: boolean
  columns: CurationColumnOption[]
  grouping_available?: boolean
  grouping_unavailable_reason?: string | null
  /** Columns whose values must be equal for rows in one group. */
  group_foreign_key_columns?: string[]
}

export interface DecisionUpdateRequest {
  local_key_value: string
  status: Exclude<ReconciliationDecisionStatus, 'proposed'>
  target_id?: number
  candidate_id?: string
  notes?: string | null
  curated_values?: CuratedValues
  expected_curated_values?: CuratedValues
}

export interface EntityResolutionSet {
  source?: string | ReconciliationSource | null // Entity name, custom query, or null for default
  property_mappings: Record<string, string> // property_id -> source_column
  remote: ReconciliationRemote
  auto_accept_threshold: number
  review_threshold: number
  mapping: ResolvedEntityPair[]
  /** Parent key to the keys of the rows grouped under it. A grouped row has no entry in `mapping`. */
  groups?: Record<string, string[]>
}

export interface EntityResolutionCatalog {
  version: '3.0' | '3.1' | '3.2'
  service_url: string
  entities: Record<string, Record<string, EntityResolutionSet>> // entity_name -> target_field -> spec
}

export interface ReconciliationCandidate {
  id: string
  name: string
  score?: number | null
  match?: boolean
  description?: string
  matched_term?: string | null
}

export interface ReconciliationTranslation {
  source_language: string
  target_language: string
  terms: string[]
}

export interface ReconciliationPreviewMetadata {
  translation?: ReconciliationTranslation | null
  source_value?: unknown
}

export interface AutoReconcileResult {
  proposed: number
  unmatched: number
  total: number
  candidates: Record<string, ReconciliationCandidate[]>
  errors: ReconciliationRowError[]
}

export interface ReconciliationRowError {
  row_index: number
  local_key_value?: string | null
  message: string
}

export interface ExportToMappingResult {
  exported: number
  removed: number
  exported_local_only_approvals: number
  removed_local_only_approvals: number
  skipped_manual: number
  exported_child_links?: number
  exported_aliases?: number
  removed_aliases?: number
  entity: string
  field: string
  outcomes: ExportToMappingOutcome[]
}

export interface ExportToMappingOutcome {
  local_key_value: string
  outcome: 'verified' | 'not_found' | 'invalid_candidate' | 'unverified'
  reason?: string | null
}

export interface DeleteSpecificationResult extends EntityResolutionCatalog {
  removed_owned_links: number
  removed_owned_approvals: number
  removed_owned_aliases: number
}

export interface ReconciliationPreviewRow {
  [key: string]: unknown // Dynamic entity columns
  local_key_value?: string | null
  status?: ReconciliationDecisionStatus | null
  target_id?: number | null
  candidate_id?: string | null
  confidence?: number | null
  notes?: string | null
  curated_values?: CuratedValues | null
  curation_source_values?: Record<string, unknown>
  /** The saved parent of a grouped row. */
  parent_key?: string | null
  /** The saved children of a parent row, including keys that are no longer in the source rows. */
  group_child_keys?: string[]
  candidates?: ReconciliationCandidate[]
  reconciliation_metadata?: ReconciliationPreviewMetadata
  errors?: string[]
}

export interface MappingLink {
  target_id: number | null
  source: 'manual' | 'reconciliation' | 'import'
  confidence?: number | null
  created_at: string
  committed_at?: string | null
  owner?: MappingLinkOwner | null
  verified_at?: string | null
  notes?: string | null
  created_by: string
  reviewed_by?: string | null
  protected?: boolean | null
}

export interface MappingLinkOwner {
  entity_name: string
  target_field: string
}

export interface MappingEntityResponse {
  entity_name: string
  local_key: string | string[]
  public_id: string
  entity_type: string
  description?: string | null
  links: Record<string, MappingLink>
  local_only_approvals?: Record<string, MappingLocalOnlyApproval>
  aliases?: Record<string, MappingAlias>
  protection_target_field?: string | null
}

export interface MappingLocalOnlyApproval {
  owner: MappingLinkOwner
  committed_at?: string | null
  protected?: boolean | null
}

/** A row grouped under a New row, recorded in the mapping sidecar by export. */
export interface MappingAlias {
  parent_key: string
  owner: MappingLinkOwner
  committed_at?: string | null
  protected?: boolean | null
}

export interface MappingLinkRecordResponse {
  entity_name: string
  local_key_value: string
  local_key: string | string[]
  public_id: string
  link: MappingLink
}

export interface MappingLinkUpsertRequest {
  target_id: number
  notes?: string
}

export interface MappingEntryDeleteResponse {
  entity_name: string
  local_key_value: string
  deleted_link: boolean
  deleted_local_only_approval: boolean
  deleted_alias?: boolean
}

// Specification management types

export interface EntityResolutionListItem {
  entity_name: string
  has_business_keys: boolean
  target_field: string
  source?: string | ReconciliationSource | null
  property_mappings: Record<string, string>
  remote: ReconciliationRemote
  auto_accept_threshold: number
  review_threshold: number
  mapping_count: number
  grouped_row_count: number
  property_mapping_count: number
}

export interface EntityResolutionCatalogCreateRequest {
  entity_name: string
  target_field: string
  spec: EntityResolutionSet
}

export interface EntityResolutionCatalogUpdateRequest {
  source?: string | ReconciliationSource | null
  property_mappings: Record<string, string>
  remote: ReconciliationRemote
  auto_accept_threshold: number
  review_threshold: number
}

// Record selection types: capabilities, search, browse, and workspace drafts.

export interface SelectionDisplayField {
  name: string
  source: 'record' | 'fields'
  label: string
  value_type: 'string' | 'integer' | 'number' | 'boolean'
  display: boolean
}

export interface SelectionFieldFilter {
  field: string
  operator: 'contains_ci' | 'equals'
}

/** Independent capability flags and limits advertised for one record type. */
export interface SelectionTypeCapabilities {
  type: string
  search_supported: boolean
  identifier_search_supported: boolean
  browse_supported: boolean
  details_supported: boolean
  export_verification_supported: boolean
  id_base: string | null
  id_path: string
  browse_max_rows: number | null
  browse_max_bytes: number | null
  interactive_search_max_results: number | null
  display_fields: SelectionDisplayField[]
  text_filter_fields: string[]
  sort_fields: string[]
  field_filters: SelectionFieldFilter[]
}

/** Versioned capabilities for the specification's own record type. */
export interface SelectionCapabilities {
  version: number
  type: SelectionTypeCapabilities
}

/** One selectable target record shared by ranked search and browse. */
export interface SelectionRecord {
  id: string
  target_id: number | null
  type: string
  name: string
  description?: string | null
  fields: Record<string, unknown>
  /** Ranked search score in the OpenRefine 0-100 scale; null for browse records. */
  score?: number | null
}

/** The values of one target record, for comparing it with a source row. */
export interface ReconciliationRecordDetails {
  target_id: number
  type: string
  name: string | null
  description: string | null
  fields: Record<string, unknown>
}

export interface SelectionSearchRequest {
  query: string
  limit?: number
  context?: Record<string, string>
}

export interface SelectionSearchResult {
  mode: 'ranked' | 'exact'
  items: SelectionRecord[]
}

export interface SelectionBrowseResult {
  items: SelectionRecord[]
  completeness: 'complete'
}

export type SelectionMode = 'search' | 'browse'

/** A decision staged in the browser but not yet saved. */
export type StagedDecision =
  | { status: 'accepted'; id: string; target_id: number; name: string; expected_curated_values?: CuratedValues }
  | { status: 'local-only'; curated_values?: CuratedValues; expected_curated_values?: CuratedValues }
  | { status: 'rejected'; expected_curated_values?: CuratedValues }
  | { status: 'grouped'; parent_key: string; expected_curated_values?: CuratedValues }
  | { status: 'ungrouped'; parent_key: string; expected_curated_values?: CuratedValues }

export type DraftStatus = StagedDecision['status']

export interface DecisionDraftRequest {
  local_key_value: string
  displayed_values: Record<string, unknown>
  status: DraftStatus
  parent_key?: string
  target_id?: number | null
  candidate_id?: string | null
  notes?: string | null
  curated_values?: CuratedValues | null
  expected_curated_values?: CuratedValues | null
}

export interface DecisionBatchRequest {
  drafts: DecisionDraftRequest[]
}

export interface SavedDecision {
  local_key_value: string
  status: DraftStatus
  parent_key?: string | null
  /** The saved notes that were removed when the row was grouped. */
  dropped_notes?: string | null
  target_id?: number | null
  candidate_id?: string | null
  notes?: string | null
  last_modified?: string | null
  curated_values?: CuratedValues | null
}

export interface SpecificationDecisionCounts {
  accepted: number
  local_only: number
  proposed: number
  rejected: number
  /** Rows grouped under a parent. */
  grouped?: number
  total: number
}

export interface DecisionBatchCounts {
  saved: number
  accepted: number
  local_only: number
  rejected: number
  grouped?: number
  ungrouped?: number
  specification: SpecificationDecisionCounts
}

export interface DecisionBatchResult {
  saved: SavedDecision[]
  counts: DecisionBatchCounts
}

export interface DecisionBatchIssue {
  row_index?: number | null
  local_key_value?: string | null
  field?: string | null
  code: string
  message: string
}

/** Saved decision state used for the advisory stale-view comparison. */
export interface DecisionState {
  status: ReconciliationDecisionStatus | null
  target_id: number | null
  candidate_id: string | null
  notes: string | null
  curated_values?: CuratedValues | null
}

/** One row's unsaved workspace state. */
export interface WorkspaceRowDraft {
  query: string
  notes: string
  decision: StagedDecision | null
  displayedValues: Record<string, unknown>
}

/** Scoped, versioned browser draft for one specification. */
export interface WorkspaceDraft {
  focusedKey: string | null
  mode: SelectionMode
  searchQuery: string
  browseText: string
  browseFieldFilters: Record<string, string>
  sortField: string
  sortDirection: 'asc' | 'desc'
  rows: Record<string, WorkspaceRowDraft>
}

export type WorkspaceDraftStatus = 'restored' | 'empty' | 'invalid'
