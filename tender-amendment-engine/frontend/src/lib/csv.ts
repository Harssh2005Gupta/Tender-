import type { AmendmentImpact, ChecklistItem } from '../types'

function escapeCsvCell(value: unknown): string {
  const str = value == null ? '' : String(value)
  if (/[",\r\n]/.test(str)) {
    return `"${str.replace(/"/g, '""')}"`
  }
  return str
}

/**
 * Generate and download a real RFC-4180 CSV export of the revised bidder checklist
 * enriched with detected old/new values and source page evidence.
 */
export function exportChecklistCsv(options: {
  tenderId: string
  tenderName: string
  checklist: ChecklistItem[]
  impacts?: AmendmentImpact[]
}): void {
  const { tenderId, tenderName, checklist, impacts = [] } = options

  // Map checklist item_id -> latest related impact for original/amended values
  const impactByItem = new Map<string, AmendmentImpact>()
  for (const imp of impacts) {
    for (const action of imp.affected_checklist_items) {
      impactByItem.set(action.item_id, imp)
    }
  }

  const headers = [
    'Item ID',
    'Tender ID',
    'Tender Document',
    'Requirement',
    'Linked Clauses',
    'Original Value',
    'Amended Value',
    'Impact Status',
    'Priority',
    'Evidence Source & Page',
    'Review Status',
    'Verification Source',
    'Reviewer Name',
    'Reviewer Note',
    'Last Reviewed At',
  ]

  const rows = checklist.map((item) => {
    const imp = impactByItem.get(item.item_id)
    const lastAudit = item.audit_trail.at(-1)
    const origVal = imp?.old_value || imp?.old_date || imp?.old_requirement || ''
    const newVal = imp?.new_value || imp?.new_date || imp?.new_requirement || ''
    const impactStatus = imp
      ? imp.needs_human_review
        ? 'Review Required'
        : imp.is_unchanged
          ? 'No Change'
          : 'Update Required'
      : item.status === 'NEEDS_REREVIEW' || item.status === 'NEEDS_CLARIFICATION'
        ? 'Review Required'
        : 'No Change'
    const priority = imp?.risk_assessment?.risk_level ?? (item.needs_human_review ? 'HIGH' : 'MEDIUM')
    const evidence = imp
      ? `Orig p.${imp.original_clause_ref.page_number} / Amd p.${imp.amendment_ref.page_number} (${imp.original_clause_ref.clause_id})`
      : lastAudit
        ? `Orig p.${lastAudit.original_clause_ref.page_number} / Amd p.${lastAudit.amendment_ref.page_number}`
        : item.linked_clause_ids.join('; ')

    return [
      item.item_id,
      tenderId,
      tenderName,
      item.title,
      item.linked_clause_ids.join('; '),
      origVal,
      newVal,
      impactStatus,
      priority,
      evidence,
      item.status,
      item.verification_source ?? 'AI_GENERATED',
      item.reviewer_name ?? '',
      item.reviewer_note ?? '',
      item.last_reviewed_at ?? '',
    ]
  })

  const csv = [headers, ...rows].map((row) => row.map(escapeCsvCell).join(',')).join('\r\n')
  const blob = new Blob([`\uFEFF${csv}`], { type: 'text/csv;charset=utf-8;' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  const safeId = tenderId.replace(/[^A-Za-z0-9._-]/g, '_')
  link.href = url
  link.download = `tenderdelta_checklist_${safeId}.csv`
  document.body.appendChild(link)
  link.click()
  link.remove()
  URL.revokeObjectURL(url)
}
