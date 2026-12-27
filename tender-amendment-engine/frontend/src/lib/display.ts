import type { ChangeType, ChecklistItem, ChecklistStatus, RiskCategory, RiskLevel } from '../types'

export const RISK_LEVEL_STYLE: Record<RiskLevel, string> = {
  CRITICAL: 'border-2 border-black bg-[#ffe5ea] text-[#881337] font-bold',
  HIGH: 'border-2 border-black bg-[#ffe14d] text-black font-bold',
  MEDIUM: 'border-2 border-black bg-[#fff0f7] text-black font-bold',
  LOW: 'border-2 border-black bg-[#2ee6a6] text-black font-bold',
}

export const RISK_CATEGORY_LABEL: Record<RiskCategory, string> = {
  ELIGIBILITY_RISK: 'Eligibility Risk',
  FINANCIAL_RISK: 'Financial Risk',
  TECHNICAL_RISK: 'Technical Risk',
  DEADLINE_RISK: 'Deadline Risk',
  DOCUMENTATION_RISK: 'Documentation Risk',
  CONTRACTUAL_RISK: 'Contractual Risk',
  OPERATIONAL_RISK: 'Operational Risk',
}

export const CHANGE_LABEL: Record<ChangeType, string> = {
  MODIFIED: 'Modified',
  ADDED: 'Added',
  DELETED: 'Removed',
  CLARIFIED: 'Clarified',
}

export const STATUS_LABEL: Record<ChecklistStatus, string> = {
  PENDING: 'Pending',
  IN_REVIEW: 'In review',
  VERIFIED: 'Verified',
  REJECTED: 'Rejected',
  NEEDS_CLARIFICATION: 'Needs clarification',
  NEEDS_REREVIEW: 'Needs re-review',
}

const STATUS_ORDER: Record<ChecklistStatus, number> = {
  NEEDS_CLARIFICATION: 0,
  NEEDS_REREVIEW: 0,
  REJECTED: 1,
  IN_REVIEW: 2,
  PENDING: 3,
  VERIFIED: 4,
}

/** Urgent items first; original checklist order is kept within each group. */
export function sortChecklist(items: ChecklistItem[]): ChecklistItem[] {
  return items
    .map((item, index) => ({ item, index }))
    .sort((a, b) => STATUS_ORDER[a.item.status] - STATUS_ORDER[b.item.status] || a.index - b.index)
    .map(({ item }) => item)
}

export function needsAttention(item: ChecklistItem): boolean {
  return item.status !== 'VERIFIED' || item.needs_human_review
}

/** "4.2" -> "Clause 4.2"; labels that already read naturally are kept as-is. */
export function clauseLabel(clauseId: string): string {
  const id = clauseId.trim()
  return /^\d/.test(id) ? `Clause ${id}` : id
}

export function requiredAction(item: ChecklistItem): string {
  const latest = item.audit_trail.at(-1)
  return latest?.action_required || item.description
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

export function formatTimestamp(value: string): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
}

export function isReviewed(item: ChecklistItem): boolean {
  return (
    item.status === 'VERIFIED' &&
    item.verification_source === 'HUMAN_VERIFIED'
  ) || (!needsAttention(item) && item.audit_trail.at(-1)?.amendment_id === 'HUMAN-SIGNOFF')
}
