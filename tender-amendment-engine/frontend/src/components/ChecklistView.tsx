import { ChevronDown, CircleAlert, Download, LoaderCircle, MessageSquareText, PartyPopper, Search } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import type { ChecklistItem, ChecklistStatus } from '../types'
import {
  CHANGE_LABEL,
  STATUS_LABEL,
  clauseLabel,
  formatTimestamp,
  isReviewed,
  needsAttention,
  requiredAction,
  sortChecklist,
} from '../lib/display'
import { ProvenanceBadge, StatusPill } from './Badges'

export interface FocusRequest {
  itemId: string
  nonce: number
}

export interface ReviewSubmission {
  status: ChecklistStatus
  reviewerName: string
  reviewerNote: string
}

interface ChecklistViewProps {
  items: ChecklistItem[]
  focus: FocusRequest | null
  defaultReviewerName?: string
  onExportCsv?: () => void
  onReviewItem: (itemId: string, submission: ReviewSubmission) => Promise<void>
}

const REVIEW_STATUS_OPTIONS: ChecklistStatus[] = [
  'PENDING',
  'IN_REVIEW',
  'VERIFIED',
  'NEEDS_CLARIFICATION',
  'REJECTED',
]

function History({ item }: { item: ChecklistItem }) {
  if (item.audit_trail.length === 0) {
    return <p className="text-sm text-slate-500">No changes or human reviews recorded for this item yet.</p>
  }
  return (
    <ol className="space-y-4">
      {[...item.audit_trail].reverse().map((entry, index) => (
        <li key={`${entry.timestamp}-${entry.amendment_id}-${index}`} className="relative pl-5">
          <span className="absolute top-1.5 left-0 size-2 rounded-full bg-slate-300" aria-hidden />
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-slate-500">
            <time dateTime={entry.timestamp}>{formatTimestamp(entry.timestamp)}</time>
            <span aria-hidden>·</span>
            <ProvenanceBadge source={entry.verification_source} />
            {entry.reviewer_name && (
              <span className="font-medium text-slate-700">by {entry.reviewer_name}</span>
            )}
            <span aria-hidden>·</span>
            <span>
              {entry.amendment_id === 'HUMAN-REVIEW' || entry.amendment_id === 'HUMAN-SIGNOFF'
                ? 'Human review decision'
                : `${CHANGE_LABEL[entry.change_type]} in corrigendum, ${clauseLabel(entry.original_clause_ref.clause_id).toLowerCase()}`}
            </span>
          </div>
          <p className="mt-1 text-sm text-slate-900">{entry.delta_summary}</p>
          {entry.reviewer_note && (
            <p className="mt-1 text-xs text-slate-700">
              <span className="font-semibold text-slate-800">Reviewer note:</span> {entry.reviewer_note}
            </p>
          )}
          <p className="mt-1 text-sm text-slate-600">
            <span className="font-medium text-slate-700">Action:</span> {entry.action_required}
          </p>
          {entry.previous_status !== entry.new_status && (
            <p className="mt-1 text-xs text-slate-500">
              Status changed from {STATUS_LABEL[entry.previous_status]} to {STATUS_LABEL[entry.new_status]}
            </p>
          )}
          {entry.needs_human_review && entry.review_reason && (
            <p className="mt-1.5 text-xs text-amber-800">Review note: {entry.review_reason}</p>
          )}
        </li>
      ))}
    </ol>
  )
}

interface RowProps {
  item: ChecklistItem
  expanded: boolean
  flash: boolean
  saving: boolean
  savingAny: boolean
  error: string | null
  defaultReviewer: string
  onToggle: () => void
  onSubmitReview: (submission: ReviewSubmission) => void
}

function ChecklistRow({
  item,
  expanded,
  flash,
  saving,
  savingAny,
  error,
  defaultReviewer,
  onToggle,
  onSubmitReview,
}: RowProps) {
  const panelId = `history-${item.item_id}`
  const urgent = needsAttention(item)
  const [reviewOpen, setReviewOpen] = useState(false)
  const [status, setStatus] = useState<ChecklistStatus>(
    item.status === 'VERIFIED' ? 'VERIFIED' : 'VERIFIED',
  )
  const [reviewerName, setReviewerName] = useState(item.reviewer_name || defaultReviewer)
  const [reviewerNote, setReviewerNote] = useState(item.reviewer_note || '')

  return (
    <li
      id={`checklist-${item.item_id}`}
      className={`scroll-mt-44 rounded-2xl border bg-white shadow-sm ${
        urgent ? 'border-slate-200' : 'border-slate-200/80'
      } ${flash ? 'focus-flash' : ''}`}
    >
      <div className="flex flex-col gap-3 p-4 sm:flex-row sm:items-start sm:gap-4 sm:p-5">
        <button
          type="button"
          onClick={onToggle}
          aria-expanded={expanded}
          aria-controls={panelId}
          className="group flex min-w-0 flex-1 gap-3 rounded-lg text-left focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-teal-600"
        >
          <ChevronDown
            className={`mt-0.5 size-5 shrink-0 text-slate-400 transition-transform group-hover:text-slate-600 ${
              expanded ? '' : '-rotate-90'
            }`}
            aria-hidden
          />
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <StatusPill item={item} />
              <ProvenanceBadge source={item.verification_source} />
              {item.linked_clause_ids.length > 0 && (
                <span className="text-xs text-slate-500">{item.linked_clause_ids.map(clauseLabel).join(', ')}</span>
              )}
            </div>
            <h3 className={`mt-2 text-[15px] font-semibold ${urgent ? 'text-slate-900' : 'text-slate-700'}`}>
              {item.title}
            </h3>
            <p className="mt-1 text-sm leading-relaxed text-slate-600">
              <span className="font-medium text-slate-700">
                {urgent ? 'Required action' : isReviewed(item) ? 'Reviewed action' : 'Requirement'} ·
              </span>{' '}
              {requiredAction(item)}
            </p>
            {(item.reviewer_name || item.reviewer_note) && (
              <p className="mt-1.5 text-xs text-slate-500">
                {item.reviewer_name && (
                  <>
                    Reviewed by <strong className="text-slate-700">{item.reviewer_name}</strong>
                    {item.last_reviewed_at ? ` on ${formatTimestamp(item.last_reviewed_at)}` : ''}
                  </>
                )}
                {item.reviewer_note ? ` — “${item.reviewer_note}”` : ''}
              </p>
            )}
          </div>
        </button>

        <div className="flex flex-col items-stretch gap-1.5 pl-8 sm:items-end sm:pl-0">
          <button
            type="button"
            onClick={() => setReviewOpen((o) => !o)}
            disabled={savingAny}
            className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-teal-200 bg-teal-50 px-3.5 py-2 text-xs font-semibold text-teal-900 hover:bg-teal-100 disabled:opacity-60"
          >
            <MessageSquareText className="size-3.5" aria-hidden />
            {reviewOpen ? 'Close review' : 'Review item'}
          </button>
          {error && (
            <p role="alert" className="text-xs text-red-600">
              {error}
            </p>
          )}
        </div>
      </div>

      {reviewOpen && (
        <form
          onSubmit={(e) => {
            e.preventDefault()
            if (!reviewerName.trim()) return
            onSubmitReview({ status, reviewerName: reviewerName.trim(), reviewerNote: reviewerNote.trim() })
            setReviewOpen(false)
          }}
          className="space-y-3 border-t border-slate-200 bg-slate-50 px-4 py-4 sm:px-5"
        >
          <p className="text-xs text-slate-600">
            Human verification required — automated AI analysis never marks items as <strong>VERIFIED</strong>.
          </p>
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="block text-xs">
              <span className="mb-1 block font-semibold text-slate-700">New status</span>
              <select
                value={status}
                onChange={(e) => setStatus(e.target.value as ChecklistStatus)}
                className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-2 text-xs text-slate-900"
              >
                {REVIEW_STATUS_OPTIONS.map((opt) => (
                  <option key={opt} value={opt}>
                    {STATUS_LABEL[opt]} ({opt})
                  </option>
                ))}
              </select>
            </label>
            <label className="block text-xs">
              <span className="mb-1 block font-semibold text-slate-700">Reviewer name (required)</span>
              <input
                type="text"
                required
                placeholder="e.g. Harsh Gupta"
                value={reviewerName}
                onChange={(e) => setReviewerName(e.target.value)}
                className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-2 text-xs text-slate-900"
              />
            </label>
          </div>
          <label className="block text-xs">
            <span className="mb-1 block font-semibold text-slate-700">Reviewer note / evidence checked</span>
            <textarea
              rows={2}
              placeholder="Document what was verified, updated, or why clarification is needed..."
              value={reviewerNote}
              onChange={(e) => setReviewerNote(e.target.value)}
              className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-2 text-xs text-slate-900"
            />
          </label>
          <div className="flex items-center gap-2">
            <button
              type="submit"
              disabled={savingAny || !reviewerName.trim()}
              className="primary inline-flex items-center gap-1.5 rounded-lg px-4 py-2 text-xs font-semibold disabled:opacity-60"
            >
              {saving && <LoaderCircle className="size-3.5 animate-spin" aria-hidden />}
              Save human decision
            </button>
            <button
              type="button"
              onClick={() => setReviewOpen(false)}
              className="rounded-lg px-3 py-2 text-xs text-slate-600 hover:bg-slate-200"
            >
              Cancel
            </button>
          </div>
        </form>
      )}

      {expanded && (
        <div id={panelId} className="rounded-b-xl border-t border-slate-200 bg-slate-50/60 px-4 py-4 sm:px-5 sm:pl-13">
          <h4 className="mb-3 text-sm font-semibold text-slate-700">Audit &amp; change history</h4>
          <History item={item} />
        </div>
      )}
    </li>
  )
}

export function ChecklistView({
  items,
  focus,
  defaultReviewerName = '',
  onExportCsv,
  onReviewItem,
}: ChecklistViewProps) {
  const [expanded, setExpanded] = useState<Set<string>>(() => new Set())
  const [flashId, setFlashId] = useState<string | null>(null)
  const [savingId, setSavingId] = useState<string | null>(null)
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [lastReviewer, setLastReviewer] = useState(defaultReviewerName)
  const [query, setQuery] = useState('')
  const [statusFilter, setStatusFilter] = useState<string>('ALL')
  const lastFocus = useRef<number | null>(null)

  const filteredItems = useMemo(() => {
    const q = query.trim().toLowerCase()
    return items.filter((item) => {
      if (statusFilter !== 'ALL' && item.status !== statusFilter) return false
      if (!q) return true
      return (
        item.title.toLowerCase().includes(q) ||
        item.description.toLowerCase().includes(q) ||
        item.item_id.toLowerCase().includes(q) ||
        item.linked_clause_ids.some((c) => c.toLowerCase().includes(q))
      )
    })
  }, [items, query, statusFilter])

  const sorted = sortChecklist(filteredItems)
  const urgent = sorted.filter(needsAttention)
  const verified = sorted.filter(isReviewed)

  useEffect(() => {
    if (!focus || lastFocus.current === focus.nonce) return
    lastFocus.current = focus.nonce
    setExpanded((prev) => new Set(prev).add(focus.itemId))
    setFlashId(focus.itemId)
    const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    requestAnimationFrame(() => {
      const row = document.getElementById(`checklist-${focus.itemId}`)
      row?.querySelector('button')?.focus({ preventScroll: true })
      row?.scrollIntoView({ block: 'center', behavior: reduceMotion ? 'auto' : 'smooth' })
    })
    const timer = window.setTimeout(() => setFlashId(null), 2600)
    return () => window.clearTimeout(timer)
  }, [focus])

  function toggle(itemId: string) {
    setExpanded((prev) => {
      const next = new Set(prev)
      if (next.has(itemId)) next.delete(itemId)
      else next.add(itemId)
      return next
    })
  }

  async function submitReview(itemId: string, submission: ReviewSubmission) {
    setSavingId(itemId)
    setLastReviewer(submission.reviewerName)
    setErrors(({ [itemId]: _cleared, ...rest }) => rest)
    try {
      await onReviewItem(itemId, submission)
    } catch (error) {
      setErrors((prev) => ({
        ...prev,
        [itemId]: error instanceof Error ? `Couldn’t save: ${error.message}` : 'Couldn’t save. Please try again.',
      }))
    } finally {
      setSavingId(null)
    }
  }

  const renderRow = (item: ChecklistItem) => (
    <ChecklistRow
      key={item.item_id}
      item={item}
      expanded={expanded.has(item.item_id)}
      flash={flashId === item.item_id}
      saving={savingId === item.item_id}
      savingAny={savingId !== null}
      error={errors[item.item_id] ?? null}
      defaultReviewer={lastReviewer}
      onToggle={() => toggle(item.item_id)}
      onSubmitReview={(sub) => void submitReview(item.item_id, sub)}
    />
  )

  if (items.length === 0) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white px-6 py-12 text-center text-sm text-slate-500">
        This tender has no checklist items.
      </div>
    )
  }

  return (
    <div className="space-y-6">
      {/* Search, Filter & CSV Export Toolbar */}
      <div className="td-card flex flex-wrap items-center gap-3 p-3.5">
        <div className="relative min-w-[220px] flex-1 max-w-sm">
          <Search
            className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-black"
            aria-hidden
          />
          <input
            type="search"
            placeholder="Search requirement, item ID, or clause…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            className="w-full border-2 border-black bg-[#f6f6f4] py-1.5 pr-3 pl-8 text-xs font-medium text-black focus:bg-white"
          />
        </div>
        <select
          aria-label="Filter checklist by status"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="border-2 border-black bg-white px-2.5 py-1.5 font-mono text-xs font-bold text-black uppercase"
        >
          <option value="ALL">All Statuses ({items.length})</option>
          <option value="PENDING">Pending</option>
          <option value="IN_REVIEW">In Review</option>
          <option value="NEEDS_REREVIEW">Needs Re-Review</option>
          <option value="NEEDS_CLARIFICATION">Needs Clarification</option>
          <option value="VERIFIED">Verified</option>
          <option value="REJECTED">Rejected</option>
        </select>
        {onExportCsv && (
          <button
            type="button"
            onClick={onExportCsv}
            className="td-btn-outline ml-auto inline-flex items-center gap-1.5 px-3 py-1.5 text-xs uppercase"
          >
            <Download className="size-3.5" aria-hidden />
            Export CSV
          </button>
        )}
      </div>

      <section>
        <div className="mb-3 flex items-center gap-2">
          <CircleAlert className="size-4 text-amber-600" aria-hidden />
          <h2 className="text-base font-semibold tracking-tight text-slate-900">Pending / Needs human review</h2>
          <span className="text-sm text-slate-500">{urgent.length}</span>
        </div>
        {urgent.length === 0 ? (
          <div className="flex items-center gap-3 rounded-xl border border-emerald-200 bg-emerald-50 px-5 py-4 text-sm text-emerald-800">
            <PartyPopper className="size-5 shrink-0 text-emerald-600" aria-hidden />
            All checklist items have been verified by a human reviewer.
          </div>
        ) : (
          <ul className="space-y-3">{urgent.map(renderRow)}</ul>
        )}
      </section>

      {verified.length > 0 && (
        <section>
          <div className="mb-3 flex items-center gap-2">
            <h2 className="text-base font-semibold tracking-tight text-slate-900">Human-verified</h2>
            <span className="text-sm text-slate-500">{verified.length}</span>
          </div>
          <ul className="space-y-3">{verified.map(renderRow)}</ul>
        </section>
      )}
    </div>
  )
}
