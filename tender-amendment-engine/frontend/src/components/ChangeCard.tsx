import { ArrowRight, CheckCircle2, ShieldAlert, Shuffle, TriangleAlert } from 'lucide-react'
import type { AmendmentImpact, ChangeCategory, ChecklistItem, DiffSegment } from '../types'
import { RISK_CATEGORY_LABEL, RISK_LEVEL_STYLE, clauseLabel, needsAttention } from '../lib/display'
import { ChangeBadge, ProvenanceBadge, StatusPill } from './Badges'

interface ChangeCardProps {
  originalText?: string
  saving: boolean
  onReview: (itemId: string) => Promise<void>
  impact: AmendmentImpact
  checklistById: Map<string, ChecklistItem>
  onOpenItem: (itemId: string) => void
}

const CATEGORY_LABEL: Record<ChangeCategory, string> = {
  ADDED: 'Added clause',
  DELETED: 'Deleted clause',
  MODIFIED: 'Modified',
  REPLACED: 'Replaced',
  CLARIFIED: 'Clarified',
  NUMERICAL_CHANGE: 'Numerical change',
  DEADLINE_CHANGE: 'Deadline change',
  ELIGIBILITY_CHANGE: 'Eligibility change',
  FINANCIAL_CHANGE: 'Financial change',
  TECHNICAL_CHANGE: 'Technical change',
  UNCHANGED: 'Unchanged',
}

const CATEGORY_STYLE: Record<ChangeCategory, string> = {
  DEADLINE_CHANGE: 'border-red-200 bg-red-50 text-red-800',
  FINANCIAL_CHANGE: 'border-amber-200 bg-amber-50 text-amber-900',
  ELIGIBILITY_CHANGE: 'border-amber-200 bg-amber-50 text-amber-900',
  TECHNICAL_CHANGE: 'border-teal-200 bg-teal-50 text-teal-900',
  NUMERICAL_CHANGE: 'border-teal-200 bg-teal-50 text-teal-900',
  ADDED: 'border-emerald-200 bg-emerald-50 text-emerald-800',
  DELETED: 'border-red-200 bg-red-50 text-red-800',
  REPLACED: 'border-slate-300 bg-slate-100 text-slate-800',
  CLARIFIED: 'border-slate-200 bg-slate-50 text-slate-700',
  MODIFIED: 'border-slate-200 bg-slate-50 text-slate-800',
  UNCHANGED: 'border-emerald-200 bg-emerald-50 text-emerald-800',
}

function renderSegments(segments: DiffSegment[], fallback: string) {
  if (!segments || segments.length === 0) {
    return fallback.trim() || 'No text'
  }
  return segments.map((seg, idx) => {
    if (seg.op === 'delete') {
      return (
        <del key={idx} className="rounded bg-red-50 px-0.5 text-red-800 line-through decoration-red-600/70">
          {seg.text}{' '}
        </del>
      )
    }
    if (seg.op === 'insert') {
      return (
        <mark key={idx} className="rounded bg-teal-100 px-0.5 font-medium text-teal-950">
          {seg.text}{' '}
        </mark>
      )
    }
    return <span key={idx}>{seg.text} </span>
  })
}

function StructuredValueTable({ impact }: { impact: AmendmentImpact }) {
  const hasFyShift =
    (impact.financial_years_old?.length ?? 0) > 0 &&
    (impact.financial_years_new?.length ?? 0) > 0 &&
    impact.financial_years_old?.join(',') !== impact.financial_years_new?.join(',')

  const oldVal = impact.old_value || impact.old_date
  const newVal = impact.new_value || impact.new_date
  const hasExplicitValues = Boolean(oldVal || newVal || hasFyShift)

  if (!hasExplicitValues) {
    return <p className="leading-relaxed text-slate-800">{impact.delta_summary}</p>
  }

  return (
    <div className="overflow-hidden rounded-lg border border-slate-200">
      <table className="revision-table w-full table-fixed text-left text-sm">
        <thead className="text-xs font-semibold">
          <tr>
            <th scope="col" className="w-[26%] bg-slate-100 px-3 py-2 text-slate-700">
              Parameter
            </th>
            <th scope="col" className="w-[30%] bg-slate-100 px-3 py-2 text-slate-600">
              Original value
            </th>
            <th scope="col" className="w-[30%] bg-teal-100 px-3 py-2 text-teal-900">
              Revised value
            </th>
            <th scope="col" className="w-[14%] bg-slate-100 px-3 py-2 text-slate-600">
              Direction
            </th>
          </tr>
        </thead>
        <tbody>
          {(oldVal || newVal) && (
            <tr className="border-t border-slate-200 align-top">
              <td className="bg-white px-3 py-2.5 font-medium text-slate-900">
                {impact.changed_parameter || 'Requirement'}
                {impact.unit && <span className="ml-1 text-xs font-normal text-slate-500">({impact.unit})</span>}
              </td>
              <td className="bg-slate-50 px-3 py-2.5 text-slate-600">
                {oldVal ? <del className="decoration-red-600/60">{oldVal}</del> : <span className="text-slate-400">—</span>}
              </td>
              <td className="bg-teal-50 px-3 py-2.5 font-semibold text-teal-950">
                {newVal ? <mark className="bg-transparent text-inherit">{newVal}</mark> : <span className="text-slate-400">—</span>}
              </td>
              <td className="bg-white px-3 py-2.5 text-xs font-semibold text-slate-700">
                {impact.change_direction && impact.change_direction !== 'UNKNOWN'
                  ? impact.change_direction.replace('_', ' ')
                  : '—'}
              </td>
            </tr>
          )}
          {hasFyShift && (
            <tr className="border-t border-slate-200 align-top">
              <td className="bg-white px-3 py-2.5 font-medium text-slate-900">Financial year window</td>
              <td className="bg-slate-50 px-3 py-2.5 text-slate-600">
                <del>{impact.financial_years_old?.join(', ')}</del>
              </td>
              <td className="bg-teal-50 px-3 py-2.5 font-semibold text-teal-950">
                {impact.financial_years_new?.join(', ')}
              </td>
              <td className="bg-white px-3 py-2.5 text-xs font-semibold text-slate-700">SHIFTED</td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  )
}

function ConfidenceBar({ impact }: { impact: AmendmentImpact }) {
  const pct = Math.round(impact.confidence_score * 100)
  const barColor = pct >= 75 ? 'bg-emerald-500' : pct >= 55 ? 'bg-amber-500' : 'bg-red-500'
  const bd = impact.confidence_breakdown

  return (
    <details className="text-xs">
      <summary className="flex cursor-pointer flex-wrap items-center gap-2 text-slate-600">
        <span className="font-medium text-slate-800">Confidence</span>
        <span className="inline-block h-2 w-20 overflow-hidden rounded-full bg-slate-200 align-middle">
          <span className={`block h-full ${barColor}`} style={{ width: `${Math.max(4, pct)}%` }} />
        </span>
        <span className="tabular-nums font-semibold text-slate-900">{pct}%</span>
        {impact.match_method && (
          <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] text-slate-600">
            {impact.match_method.replace('_', ' ')}
          </span>
        )}
        <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] text-slate-600">
          {impact.llm_provider_used}
        </span>
      </summary>
      {bd && (
        <div className="mt-2 grid grid-cols-2 gap-2 rounded-lg border border-slate-200 bg-slate-50 p-2.5 sm:grid-cols-5">
          <div>
            <span className="text-slate-500">Retrieval</span>
            <p className="font-semibold tabular-nums text-slate-900">{Math.round((bd.retrieval ?? 0) * 100)}%</p>
          </div>
          <div>
            <span className="text-slate-500">Evidence</span>
            <p className="font-semibold tabular-nums text-slate-900">{Math.round((bd.evidence_grounding ?? 0) * 100)}%</p>
          </div>
          <div>
            <span className="text-slate-500">Extraction</span>
            <p className="font-semibold tabular-nums text-slate-900">{Math.round((bd.extraction_quality ?? 0) * 100)}%</p>
          </div>
          <div>
            <span className="text-slate-500">Validation</span>
            <p className="font-semibold tabular-nums text-slate-900">{Math.round((bd.validation ?? 0) * 100)}%</p>
          </div>
          <div>
            <span className="text-slate-500">LLM adjust</span>
            <p className="font-semibold tabular-nums text-slate-900">
              {bd.llm_adjustment >= 0 ? '+' : ''}
              {Math.round((bd.llm_adjustment ?? 0) * 100)}%
            </p>
          </div>
        </div>
      )}
    </details>
  )
}

export function ChangeCard({ impact, originalText, saving, checklistById, onOpenItem }: ChangeCardProps) {
  const items = impact.affected_checklist_items.map((action) => checklistById.get(action.item_id))
  const resolved = items.length > 0 && items.every((item) => item && !needsAttention(item))
  const clause = impact.original_clause_ref
  const isAddition = impact.change_type === 'ADDED' || impact.change_category === 'ADDED'
  const category = impact.change_category
  const origVerified = impact.evidence_details?.original_quote_verified
  const amdVerified = impact.evidence_details?.amendment_quote_verified

  return (
    <article className="workspace change-card rounded-xl bg-white [overflow-wrap:anywhere]">
      <header className="flex flex-wrap items-center gap-x-2.5 gap-y-2 px-5 pt-5 sm:px-6">
        {category ? (
          <span
            className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-xs font-semibold ${CATEGORY_STYLE[category]}`}
          >
            {CATEGORY_LABEL[category]}
          </span>
        ) : (
          <ChangeBadge type={impact.change_type} />
        )}
        <h3 className="text-sm font-semibold text-slate-900">{clauseLabel(clause.clause_id)}</h3>
        {impact.risk_assessment && (
          <span
            className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-xs font-semibold ${RISK_LEVEL_STYLE[impact.risk_assessment.risk_level]}`}
          >
            {RISK_CATEGORY_LABEL[impact.risk_assessment.risk_category]} · {impact.risk_assessment.risk_level} (
            {impact.risk_assessment.risk_score})
          </span>
        )}
        {impact.moved_or_renamed && (
          <span className="inline-flex items-center gap-1 rounded-md border border-amber-200 bg-amber-50 px-2 py-0.5 text-[11px] font-medium text-amber-900">
            <Shuffle className="size-3" aria-hidden />
            Moved / renamed
          </span>
        )}
        {impact.evidence_verified ? (
          <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 text-[11px] font-medium text-emerald-800 ring-1 ring-inset ring-emerald-200">
            <CheckCircle2 className="size-3" aria-hidden />
            Verified source
          </span>
        ) : (
          impact.evidence_details && (
            <span className="inline-flex items-center gap-1 rounded-full bg-amber-50 px-2 py-0.5 text-[11px] font-medium text-amber-800 ring-1 ring-inset ring-amber-200">
              <ShieldAlert className="size-3" aria-hidden />
              Partial evidence
            </span>
          )
        )}
        {items.length === 1 && items[0] && <StatusPill item={items[0]} />}
        <ProvenanceBadge source={impact.verification_source} />
        {impact.change_id && <span className="ml-auto font-mono text-[11px] text-slate-400">{impact.change_id}</span>}
      </header>

      <div className="space-y-4 px-5 pt-4 pb-5 sm:px-6">
        {impact.needs_human_review && !resolved && (
          <div className="flex gap-3 rounded-lg border border-amber-200 bg-amber-50 p-3.5">
            <TriangleAlert className="mt-0.5 size-4 shrink-0 text-amber-600" aria-hidden />
            <div className="text-sm">
              <p className="font-semibold text-amber-900">Human review required</p>
              <p className="mt-0.5 text-amber-800">
                {impact.review_reason || 'Please confirm this change against the original documents.'}
              </p>
            </div>
          </div>
        )}

        {items.length === 1 && items[0] && <h2 className="text-lg font-semibold tracking-tight">{items[0].title}</h2>}

        <StructuredValueTable impact={impact} />

        {impact.impact_explanation && (
          <p className="rounded-lg border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-sm leading-relaxed text-slate-700">
            <span className="font-semibold text-slate-900">Business impact:</span> {impact.impact_explanation}
          </p>
        )}

        {/* Side-by-side Evidence Panel with complete 8-field source references */}
        <div className="grid gap-3 md:grid-cols-2">
          <div className="evidence-paper flex min-w-0 flex-col rounded-lg border border-slate-200 bg-slate-50 p-4">
            <div className="mb-1.5 flex items-baseline justify-between gap-2">
              <h4 className="text-xs font-semibold text-slate-700">Original tender evidence</h4>
              <span className="shrink-0 text-xs text-slate-500">
                {clause.page_number > 0 ? `Page ${clause.page_number}` : 'Not found'}
                {origVerified === true && ' · verified'}
              </span>
            </div>
            <div className="mb-2 flex flex-wrap gap-1.5 text-[11px] text-slate-500">
              {impact.evidence_details?.original_document_name && (
                <span>Doc: <strong className="text-slate-700">{impact.evidence_details.original_document_name}</strong></span>
              )}
              <span>
                · Clause:{' '}
                <strong className="text-slate-700">
                  {impact.evidence_details?.original_clause_number || clauseLabel(clause.clause_id)}
                </strong>
              </span>
            </div>
            <p className="text-sm leading-relaxed break-words whitespace-pre-line text-slate-700">
              {isAddition
                ? 'Not present in the original tender.'
                : renderSegments(impact.original_diff_segments ?? [], originalText || clause.excerpt)}
            </p>
          </div>

          <div className="evidence-paper flex min-w-0 flex-col rounded-lg border border-slate-300 bg-white p-4">
            <div className="mb-1.5 flex items-baseline justify-between gap-2">
              <h4 className="text-xs font-semibold text-slate-900">Amendment evidence</h4>
              <span className="shrink-0 text-xs text-slate-600">
                Page {impact.amendment_ref.page_number}
                {amdVerified === true && ' · verified'}
              </span>
            </div>
            <div className="mb-2 flex flex-wrap gap-1.5 text-[11px] text-slate-500">
              {impact.evidence_details?.amendment_document_name && (
                <span>Doc: <strong className="text-slate-800">{impact.evidence_details.amendment_document_name}</strong></span>
              )}
              <span>
                · Clause:{' '}
                <strong className="text-slate-800">
                  {impact.evidence_details?.amendment_clause_number || impact.amendment_clause_id || impact.amendment_ref.amendment_id}
                </strong>
              </span>
            </div>
            <p className="text-sm leading-relaxed break-words whitespace-pre-line text-slate-900">
              {renderSegments(impact.amendment_diff_segments ?? [], impact.amendment_ref.excerpt)}
            </p>
          </div>
        </div>

        <ConfidenceBar impact={impact} />

        {impact.risk_assessment && (
          <details className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs">
            <summary className="cursor-pointer font-semibold text-slate-800">
              Bid risk assessment · {impact.risk_assessment.risk_level} ({impact.risk_assessment.risk_score}/100) —{' '}
              {RISK_CATEGORY_LABEL[impact.risk_assessment.risk_category]}
            </summary>
            <div className="mt-2.5 space-y-1.5 text-slate-700">
              <p>
                <span className="font-semibold text-slate-900">Reason:</span> {impact.risk_assessment.reason}
              </p>
              <p>
                <span className="font-semibold text-slate-900">Potential impact:</span>{' '}
                {impact.risk_assessment.potential_impact}
              </p>
              <p>
                <span className="font-semibold text-slate-900">Recommended action:</span>{' '}
                {impact.risk_assessment.recommended_action}
              </p>
              <p className="pt-1 font-mono text-[11px] text-slate-500">
                {impact.risk_assessment.scoring_explanation}
              </p>
              <p className="text-[11px] text-slate-500 italic">{impact.risk_assessment.disclaimer}</p>
            </div>
          </details>
        )}
      </div>

      <footer className="rounded-b-xl border-t border-slate-200 bg-slate-50/60 px-5 py-4 sm:px-6">
        <h4 className="text-sm font-semibold text-slate-700">
          Checklist action{impact.affected_checklist_items.length === 1 ? '' : 's'}
        </h4>
        {impact.affected_checklist_items.length === 0 ? (
          <p className="mt-2 text-sm text-slate-500">
            {impact.is_unchanged
              ? 'No update required — requirement appears unchanged.'
              : 'No checklist action linked. Check the source documents.'}
          </p>
        ) : (
          <ul className="mt-3 space-y-2">
            {impact.affected_checklist_items.map((action) => {
              const item = checklistById.get(action.item_id)
              return (
                <li
                  key={action.item_id}
                  className="flex flex-col gap-3 border-slate-200 [&:not(:first-child)]:border-t [&:not(:first-child)]:pt-3 sm:flex-row sm:items-center"
                >
                  <div className="min-w-0 flex-1">
                    {items.length > 1 && (
                      <div className="flex flex-wrap items-center gap-2">
                        <p className="text-sm font-medium text-slate-900">{item?.title ?? 'Checklist item'}</p>
                        {item && <StatusPill item={item} size="sm" />}
                      </div>
                    )}
                    <p className="mt-1 text-sm text-slate-600">{action.action_required}</p>
                  </div>
                  {item && needsAttention(item) && (
                    <button
                      type="button"
                      disabled={saving}
                      onClick={() => onOpenItem(action.item_id)}
                      className="primary shrink-0 rounded-lg px-4 py-2 text-sm font-semibold"
                    >
                      Review in checklist
                    </button>
                  )}
                  {item && (
                    <button
                      type="button"
                      disabled={saving}
                      onClick={() => onOpenItem(action.item_id)}
                      className="inline-flex shrink-0 items-center gap-1.5 self-start rounded-lg px-2.5 py-1.5 text-sm font-medium text-teal-700 hover:bg-teal-50 sm:self-center"
                    >
                      Checklist
                      <ArrowRight className="size-4" aria-hidden />
                    </button>
                  )}
                </li>
              )
            })}
          </ul>
        )}
      </footer>
    </article>
  )
}
