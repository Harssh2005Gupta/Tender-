// Mirrors core/models.py exactly. Keep in sync with the FastAPI backend.

export type ChecklistStatus =
  | 'PENDING'
  | 'IN_REVIEW'
  | 'VERIFIED'
  | 'REJECTED'
  | 'NEEDS_CLARIFICATION'
  | 'NEEDS_REREVIEW'
export type VerificationSource = 'AI_GENERATED' | 'HUMAN_VERIFIED'
export type AuditEntityType = 'checklist_item' | 'risk_assessment' | 'amendment_report'
export type ChangeType = 'MODIFIED' | 'ADDED' | 'DELETED' | 'CLARIFIED'
export type ChangeCategory =
  | 'ADDED'
  | 'DELETED'
  | 'MODIFIED'
  | 'REPLACED'
  | 'CLARIFIED'
  | 'NUMERICAL_CHANGE'
  | 'DEADLINE_CHANGE'
  | 'ELIGIBILITY_CHANGE'
  | 'FINANCIAL_CHANGE'
  | 'TECHNICAL_CHANGE'
  | 'UNCHANGED'
export type ChangeDirection =
  | 'INCREASED'
  | 'DECREASED'
  | 'EXTENDED'
  | 'SHORTENED'
  | 'STRICTER'
  | 'RELAXED'
  | 'SHIFTED'
  | 'ADDED'
  | 'REMOVED'
  | 'REPLACED'
  | 'CLARIFIED'
  | 'UNCHANGED'
  | 'UNKNOWN'

export interface DiffSegment {
  op: 'equal' | 'delete' | 'insert'
  text: string
}

export type RiskCategory =
  | 'ELIGIBILITY_RISK'
  | 'FINANCIAL_RISK'
  | 'TECHNICAL_RISK'
  | 'DEADLINE_RISK'
  | 'DOCUMENTATION_RISK'
  | 'CONTRACTUAL_RISK'
  | 'OPERATIONAL_RISK'
export type RiskLevel = 'CRITICAL' | 'HIGH' | 'MEDIUM' | 'LOW'
export type LineageStatus =
  | 'EFFECTIVE'
  | 'SUPERSEDED'
  | 'REPEATED'
  | 'REVERTED'
  | 'CONFLICT'
  | 'UNRESOLVED'
  | 'UNCHANGED'
export type VersionProcessingStatus = 'PROCESSED' | 'DUPLICATE' | 'INCOMPLETE' | 'FAILED'
export type ClauseRelationType =
  | 'DEPENDS_ON'
  | 'REFERENCES'
  | 'SUPPORTS'
  | 'CONTRADICTS'
  | 'QUALIFIES'
  | 'REQUIRES_DOCUMENTATION_FOR'
export type ImpactPropagationType = 'DIRECT' | 'INDIRECT' | 'NONE'

export interface ClauseRelationshipEdge {
  edge_id: string
  source_clause_id: string
  target_clause_id: string
  relationship_type: ClauseRelationType
  reason: string
  evidence_excerpt: string
  source_page: number
  target_page: number
  shared_entities: string[]
  confidence: number
  needs_human_review: boolean
  detection_method: string
}

export interface ClauseGraphNode {
  clause_id: string
  title: string
  section_heading: string
  page_number: number
  impact_type: ImpactPropagationType
  change_category: string | null
  risk_level: string | null
  hop_distance: number
  amended_by: string | null
  via_clause_id: string | null
  impact_reason: string | null
  entities: string[]
  requirements: string[]
  conditions: string[]
  degree: number
}

export interface IndirectClauseImpact {
  affected_clause_id: string
  source_amended_clause_id: string
  amendment_id: string
  relationship_type: ClauseRelationType
  via_clause_id: string
  hop_distance: number
  reason: string
  evidence_excerpt: string
  source_page: number
  target_page: number
  confidence: number
  needs_human_review: boolean
}

export interface DependencyGraphResponse {
  tender_id: string
  graph_engine: string
  total_nodes: number
  total_edges: number
  direct_impacts_count: number
  indirect_impacts_count: number
  contradictions_count: number
  uncertain_edges_count: number
  nodes: ClauseGraphNode[]
  edges: ClauseRelationshipEdge[]
  indirect_impacts: IndirectClauseImpact[]
  relationship_counts: Record<string, number>
}

export interface TenderVersionRecord {
  version_id: string
  tender_id: string
  report_id: string | null
  version_number: number
  version_label: string
  doc_role: 'original' | 'amendment'
  filename: string
  sha256: string
  upload_date: string
  amendment_date: string | null
  amendment_date_iso: string | null
  processing_status: VersionProcessingStatus
  previous_version_id: string | null
  has_supersession_language: boolean
  supersedes_label: string | null
  changes_count: number
  warnings: string[]
}

export interface ClauseVersionEntry {
  clause_version_id: string
  tender_id: string
  version_id: string
  version_number: number
  version_label: string
  clause_id: string
  previous_clause_version_id: string | null
  change_id: string | null
  lineage_status: LineageStatus
  previous_value: string | null
  new_value: string | null
  effective_text: string
  amendment_date: string | null
  upload_date: string
  is_current_effective: boolean
  conflict_reason: string | null
  needs_human_review: boolean
  delta_summary: string
  has_supersession_language: boolean
}

export interface ConsolidatedRequirement {
  clause_id: string
  title: string
  section_heading: string
  original_page: number
  original_text: string
  effective_text: string
  effective_value: string | null
  previous_value: string | null
  effective_version_label: string
  effective_version_number: number
  status: LineageStatus
  change_count: number
  needs_human_review: boolean
  conflict_reason: string | null
  history: ClauseVersionEntry[]
}

export interface TenderVersionHistoryResponse {
  tender_id: string
  filename: string
  total_versions: number
  total_corrigenda: number
  conflicts_count: number
  unresolved_count: number
  reverted_count: number
  repeated_count: number
  superseded_count: number
  versions: TenderVersionRecord[]
  consolidated_requirements: ConsolidatedRequirement[]
  warnings: string[]
}

export interface RiskFactorBreakdown {
  requirement_type_score: number
  change_severity_score: number
  mandatory_impact_score: number
  financial_impact_score: number
  eligibility_impact_score: number
  deadline_proximity_score: number
  uncertainty_penalty: number
  notes: string[]
}

export interface ChangeRiskAssessment {
  change_id: string
  amendment_id: string
  clause_id: string
  risk_category: RiskCategory
  risk_level: RiskLevel
  risk_score: number
  reason: string
  potential_impact: string
  recommended_action: string
  needs_human_review: boolean
  review_reason: string | null
  factor_breakdown: RiskFactorBreakdown
  scoring_explanation: string
  disclaimer: string
}

export interface BidRiskSummary {
  overall_score: number
  overall_level: RiskLevel
  total_changes: number
  distribution_by_level: Record<string, number>
  distribution_by_category: Record<string, number>
  critical_high_count: number
  pending_human_reviews: number
  financial_impact_summary: string
  eligibility_impact_summary: string
  technical_impact_summary: string
  recommended_actions: {
    change_id: string
    clause_id: string
    risk_level: string
    risk_category: string
    action: string
  }[]
  scoring_explanation: string
  score_formula_breakdown: Record<string, number>
  disclaimer: string
  assessments: ChangeRiskAssessment[]
}

export interface EvidenceGrounding {
  original_quote_verified: boolean
  amendment_quote_verified: boolean
  original_document_name?: string
  original_clause_number?: string
  original_page_number: number
  amendment_document_name?: string
  amendment_clause_number?: string
  amendment_page_number: number
  original_excerpt: string
  amendment_excerpt: string
  verification_notes: string[]
}

export interface AuditEventRecord {
  event_id: string
  tender_id: string
  entity_type: AuditEntityType
  entity_id: string
  action: string
  previous_value: string | null
  new_value: string | null
  actor: string
  verification_source: VerificationSource
  note: string | null
  timestamp: string
}
export type TableCategory = 'financial' | 'technical' | 'eligibility' | 'deadline' | 'amendment_matrix' | 'general'
export type ExtractionMethod = 'native' | 'ocr' | 'hybrid' | 'table' | 'unreadable'
export type WarningSeverity = 'info' | 'warning' | 'error'
export type QualityStatus = 'GOOD' | 'FAIR' | 'POOR' | 'INCOMPLETE'
export type OcrStatus = 'not_needed' | 'completed' | 'partial' | 'unavailable' | 'failed'

export interface ExtractionWarning {
  code: string
  severity: WarningSeverity
  message: string
  page_number: number | null
}

export interface ExtractedTable {
  table_id: string
  document_name: string
  page_number: number
  table_index: number
  category: TableCategory
  section_heading: string
  headers: string[]
  rows: string[][]
  markdown_text: string
  bbox: number[] | null
}

export interface PageExtractionInfo {
  page_number: number
  text_length: number
  image_count: number
  column_count: number
  method: ExtractionMethod
  ocr_used: boolean
  ocr_engine: string | null
  ocr_confidence: number | null
  table_count: number
  headers_footers_removed: number
  is_toc: boolean
  readable: boolean
  warnings: string[]
}

export interface DocumentExtractionQuality {
  score: number
  status: QualityStatus
  total_pages: number
  readable_pages: number
  unreadable_pages: number[]
  ocr_pages: number[]
  ocr_status: OcrStatus
  ocr_engine: string | null
  multi_column_pages: number[]
  tables_extracted: number
  table_categories: Record<string, number>
  headers_footers_removed: number
  toc_pages_skipped: number[]
  clauses_extracted: number
  multi_page_clauses: number
  tender_id_detected: string | null
  warnings: ExtractionWarning[]
  pages: PageExtractionInfo[]
}

export interface TenderClause {
  clause_id: string
  title: string
  text: string
  page_number: number
  document_name?: string
  clause_number?: string
  section_heading?: string
  parent_clause_id?: string | null
  original_text?: string
  page_numbers?: number[]
  end_page_number?: number | null
  extraction_method?: ExtractionMethod
  ocr_confidence?: number | null
  tables?: ExtractedTable[]
  is_continuation?: boolean
}

export interface ClauseRef {
  clause_id: string
  page_number: number
  excerpt: string
}

export interface AmendmentRef {
  amendment_id: string
  page_number: number
  excerpt: string
}

export interface AffectedChecklistAction {
  item_id: string
  action_required: string
}

export interface AmendmentImpact {
  change_type: ChangeType
  original_clause_ref: ClauseRef
  amendment_ref: AmendmentRef
  delta_summary: string
  affected_checklist_items: AffectedChecklistAction[]
  confidence_score: number
  needs_human_review: boolean
  review_reason: string | null
  llm_provider_used: string
  match_method: string | null
  match_details: Record<string, unknown> | null
  // Phase 2 structured fields
  change_id?: string
  amendment_clause_id?: string
  change_category?: ChangeCategory
  old_requirement?: string
  new_requirement?: string
  changed_parameter?: string | null
  old_value?: string | null
  new_value?: string | null
  old_numerical_value?: number | null
  new_numerical_value?: number | null
  old_date?: string | null
  new_date?: string | null
  date_kind?: string | null
  unit?: string | null
  change_direction?: ChangeDirection
  impact_explanation?: string
  is_unchanged?: boolean
  moved_or_renamed?: boolean
  financial_years_old?: string[]
  financial_years_new?: string[]
  evidence_verified?: boolean
  evidence_details?: EvidenceGrounding | null
  confidence_breakdown?: Record<string, number> | null
  original_diff_segments?: DiffSegment[]
  amendment_diff_segments?: DiffSegment[]
  risk_assessment?: ChangeRiskAssessment | null
  verification_source?: VerificationSource
}

export interface AuditTrailEntry {
  timestamp: string
  amendment_id: string
  change_type: ChangeType
  previous_status: ChecklistStatus
  new_status: ChecklistStatus
  delta_summary: string
  action_required: string
  confidence_score: number
  needs_human_review: boolean
  review_reason: string | null
  original_clause_ref: ClauseRef
  amendment_ref: AmendmentRef
  reviewer_name?: string | null
  reviewer_note?: string | null
  verification_source?: VerificationSource
}

export interface ChecklistItem {
  item_id: string
  title: string
  description: string
  linked_clause_ids: string[]
  status: ChecklistStatus
  needs_human_review: boolean
  reviewer_name?: string | null
  reviewer_note?: string | null
  last_reviewed_at?: string | null
  verification_source?: VerificationSource
  audit_trail: AuditTrailEntry[]
}

export interface TenderIngestResponse {
  tender_id: string
  filename: string
  clauses_extracted: number
  clauses: TenderClause[]
  checklist: ChecklistItem[]
  extraction_quality?: DocumentExtractionQuality | null
  tables?: ExtractedTable[]
  warnings?: ExtractionWarning[]
}

export interface AmendmentAnalysisResponse {
  report_id: string
  tender_id: string
  filename: string
  amendments_parsed: number
  impacts: AmendmentImpact[]
  updated_checklist: ChecklistItem[]
  extraction_quality?: DocumentExtractionQuality | null
  tables?: ExtractedTable[]
  warnings?: ExtractionWarning[]
  risk_summary?: BidRiskSummary | null
  version_record?: TenderVersionRecord | null
  version_history?: TenderVersionHistoryResponse | null
  dependency_graph?: DependencyGraphResponse | null
  audit_events?: AuditEventRecord[]
  ai_generated_count?: number
  human_verified_count?: number
}

export interface ChecklistStateResponse {
  tender_id: string
  filename: string
  clauses: TenderClause[]
  checklist: ChecklistItem[]
  amendment_reports: Record<string, unknown>[]
}

export interface ExecutiveReportResponse {
  tender_id: string
  filename: string
  total_clauses: number
  total_checklist_items: number
  amendments_analyzed: number
  items_needing_rereview: number
  human_review_flags: number
  checklist_status_breakdown: Record<string, number>
  llm_providers_used: string[]
  impacts: AmendmentImpact[]
  linked_audit_trail: Record<string, unknown>[]
  risk_summary?: BidRiskSummary | null
  version_record?: TenderVersionRecord | null
  version_history?: TenderVersionHistoryResponse | null
  dependency_graph?: DependencyGraphResponse | null
  audit_events?: AuditEventRecord[]
  ai_generated_count?: number
  human_verified_count?: number
}

export interface RetrievalMethodMetrics {
  method: string
  available: boolean
  status_note: string
  samples_evaluated: number
  precision: number
  recall: number
  f1: number
  top1_accuracy: number
  top3_recall: number
}

export interface ConfusionMatrixData {
  labels: string[]
  matrix: number[][]
}

export interface FailureExample {
  sample_id: string
  split: string
  is_synthetic: boolean
  stage: string
  expected: string
  predicted: string
  amendment_text: string
  reason: string
}

export interface EvaluationReport {
  generated_at: string
  dataset_path: string
  split_evaluated: string
  dataset_size: number
  total_dataset_samples: number
  split_counts: Record<string, number>
  synthetic_count: number
  real_count: number
  contains_synthetic_data: boolean
  accuracy_disclaimer: string
  leakage_check: {
    passed: boolean
    duplicate_sample_ids: string[]
    cross_split_amendment_overlaps: string[]
    cross_split_pair_overlaps: string[]
  }
  clause_match_precision: number
  clause_match_recall: number
  clause_match_f1: number
  change_classification_accuracy: number
  numerical_extraction_accuracy: number
  numerical_samples_count: number
  risk_category_accuracy: number
  risk_level_accuracy: number
  false_negative_rate: number
  retrieval_comparison: RetrievalMethodMetrics[]
  change_confusion_matrix: ConfusionMatrixData
  risk_level_confusion_matrix: ConfusionMatrixData
  failure_examples: FailureExample[]
  environment: Record<string, unknown>
}

export interface TenderSummaryItem {
  tender_id: string
  filename: string
  created_at: string
  clause_count: number
  versions_count: number
  corrigenda_count: number
  reports_count: number
  changes_count: number
  high_risk_count: number
  pending_reviews_count: number
  pending_risk_reviews_count: number
  overall_risk_score: number
  overall_risk_level: RiskLevel
  processing_status: string
}

export interface PlatformDashboardSummary {
  total_tenders: number
  amendments_analyzed: number
  detected_changes: number
  high_risk_changes: number
  pending_reviews: number
  risk_distribution: Record<string, number>
  recent_activity: AuditEventRecord[]
  tenders: TenderSummaryItem[]
}
