import { CircleCheck, Download, FilePlus2, FileText, LoaderCircle } from 'lucide-react'
import { useMemo, useRef, useState } from 'react'
import { exportChecklistCsv } from '../lib/csv'
import type {
  AmendmentImpact,
  AuditEventRecord,
  BidRiskSummary,
  ChecklistItem,
  DependencyGraphResponse,
  DocumentExtractionQuality,
  ExtractedTable,
  TenderClause,
  TenderVersionHistoryResponse,
} from '../types'
import { RISK_CATEGORY_LABEL, isReviewed, needsAttention } from '../lib/display'
import { ChangeCard } from './ChangeCard'
import { ChecklistView, type FocusRequest, type ReviewSubmission } from './ChecklistView'
import { DependencyGraphView } from './DependencyGraphView'
import { EvalDashboard } from './EvalDashboard'
import { ExtractionSummary } from './ExtractionSummary'
import { ReportPreviewView } from './ReportPreviewView'
import { RiskDashboard } from './RiskDashboard'
import { VersionHistoryView } from './VersionHistoryView'

type View = 'risk' | 'changes' | 'graph' | 'versions' | 'checklist' | 'report' | 'eval'

interface ResultsScreenProps {
  tenderId: string
  clauses: TenderClause[]
  tenderName: string
  corrigendumName: string | null
  impacts: AmendmentImpact[]
  checklist: ChecklistItem[]
  tenderQuality?: DocumentExtractionQuality | null
  corrigendumQuality?: DocumentExtractionQuality | null
  tenderTables?: ExtractedTable[]
  riskSummary?: BidRiskSummary | null
  versionHistory?: TenderVersionHistoryResponse | null
  dependencyGraph?: DependencyGraphResponse | null
  auditEvents?: AuditEventRecord[]
  defaultReviewerName?: string
  canAddCorrigendum?: boolean
  onAddCorrigendum?: (file: File) => Promise<void>
  onMarkDone: (itemId: string) => Promise<void>
  onReviewItem: (itemId: string, submission: ReviewSubmission) => Promise<void>
}

export function ResultsScreen({
  tenderId,
  clauses,
  tenderName,
  corrigendumName,
  impacts,
  checklist,
  tenderQuality,
  corrigendumQuality,
  tenderTables,
  riskSummary,
  versionHistory,
  dependencyGraph,
  auditEvents,
  defaultReviewerName,
  canAddCorrigendum,
  onAddCorrigendum,
  onMarkDone,
  onReviewItem,
}: ResultsScreenProps) {
  const [view, setView] = useState<View>(() => {
    try {
      return sessionStorage.getItem('checklist-tender') === tenderId ? 'checklist' : 'changes'
    } catch {
      return 'changes'
    }
  })
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState('')
  const [focus, setFocus] = useState<FocusRequest | null>(null)
  const [categoryFilter, setCategoryFilter] = useState<string>('ALL')
  const [riskCategoryFilter, setRiskCategoryFilter] = useState<string>('ALL')
  const [riskLevelFilter, setRiskLevelFilter] = useState<string>('ALL')
  const [uploadingNext, setUploadingNext] = useState(false)
  const [uploadError, setUploadError] = useState<string | null>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)

  const checklistById = useMemo(() => new Map(checklist.map((item) => [item.item_id, item])), [checklist])
  const reviewCount = checklist.filter(needsAttention).length
  const reviewedCount = checklist.filter(isReviewed).length
  const clauseText = useMemo(() => new Map(clauses.map((c) => [c.clause_id, c.text])), [clauses])

  const availableCategories = useMemo(() => {
    const counts = new Map<string, number>()
    for (const imp of impacts) {
      const cat = imp.change_category || imp.change_type
      counts.set(cat, (counts.get(cat) ?? 0) + 1)
    }
    return [...counts.entries()].sort((a, b) => b[1] - a[1])
  }, [impacts])

  const needsReviewImpactsCount = useMemo(
    () => impacts.filter((imp) => imp.needs_human_review).length,
    [impacts],
  )

  const filteredImpacts = useMemo(() => {
    return impacts.filter((imp) => {
      if (categoryFilter === 'NEEDS_REVIEW' && !imp.needs_human_review) return false
      if (categoryFilter !== 'ALL' && categoryFilter !== 'NEEDS_REVIEW' && (imp.change_category || imp.change_type) !== categoryFilter) {
        return false
      }
      if (riskCategoryFilter !== 'ALL' && imp.risk_assessment?.risk_category !== riskCategoryFilter) return false
      if (riskLevelFilter !== 'ALL' && imp.risk_assessment?.risk_level !== riskLevelFilter) return false
      return true
    })
  }, [impacts, categoryFilter, riskCategoryFilter, riskLevelFilter])

  function selectView(next: View) {
    setView(next)
    setFocus(null)
    setMessage('')
    try {
      sessionStorage.setItem('checklist-tender', next === 'checklist' ? tenderId : '')
    } catch {
      // View switching also works when storage is unavailable.
    }
  }

  async function review(itemId: string) {
    setMessage('')
    setSaving(true)
    try {
      await onMarkDone(itemId)
      setMessage(`Review saved · ${checklistById.get(itemId)?.title ?? 'Checklist item'}`)
    } finally {
      setSaving(false)
    }
  }

  async function reviewItem(itemId: string, submission: ReviewSubmission) {
    setMessage('')
    setSaving(true)
    try {
      await onReviewItem(itemId, submission)
      setMessage(`Human review saved (${submission.status}) · ${checklistById.get(itemId)?.title ?? itemId}`)
    } finally {
      setSaving(false)
    }
  }

  function openItem(itemId: string) {
    selectView('checklist')
    setFocus({ itemId, nonce: Date.now() })
  }

  function handleRiskFilter(opts: { category?: string; level?: string; reviewOnly?: boolean }) {
    setCategoryFilter(opts.reviewOnly ? 'NEEDS_REVIEW' : 'ALL')
    setRiskCategoryFilter(opts.category ?? 'ALL')
    setRiskLevelFilter(opts.level ?? 'ALL')
    selectView('changes')
  }

  const tabs: { key: View; label: string; count: number }[] = [
    { key: 'risk', label: 'Bid Risk', count: riskSummary?.overall_score ?? 0 },
    { key: 'changes', label: 'Comparison', count: impacts.length },
    { key: 'graph', label: 'Dependencies', count: dependencyGraph?.total_edges ?? 0 },
    { key: 'versions', label: 'Versions', count: versionHistory?.total_versions ?? 0 },
    { key: 'checklist', label: 'Compliance', count: reviewCount },
    { key: 'report', label: 'Reports', count: impacts.length },
    { key: 'eval', label: 'Evaluation', count: 0 },
  ]

  async function handleAddCorrigendum(file: File | undefined) {
    if (!file || !onAddCorrigendum) return
    setUploadError(null)
    setUploadingNext(true)
    try {
      await onAddCorrigendum(file)
      setMessage(`Added corrigendum · ${file.name}`)
      selectView('versions')
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : 'Could not analyze corrigendum.')
    } finally {
      setUploadingNext(false)
      if (fileInputRef.current) fileInputRef.current.value = ''
    }
  }

  return (
    <main className="mx-auto w-full max-w-7xl px-4 pt-6 pb-16 sm:px-6">
      <div className="td-card-lg mb-6 flex flex-wrap items-start justify-between gap-4 p-5 sm:p-6">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="td-tag-pink">Tender Impact</span>
            <span className="border-2 border-black bg-[#f6f6f4] px-2 py-0.5 font-mono text-[10px] font-bold text-black uppercase">
              {tenderId}
            </span>
            {riskSummary && (
              <span className="border-2 border-black bg-[#ffe14d] px-2 py-0.5 font-mono text-[10px] font-bold text-black uppercase">
                Risk {riskSummary.overall_score}/100 ({riskSummary.overall_level})
              </span>
            )}
          </div>
          <h1 className="display-title mt-3 !text-2xl sm:!text-3xl">Amendment Impact Dashboard</h1>
          <p className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs font-medium text-slate-700 sm:text-sm">
            <span className="inline-flex min-w-0 items-center gap-1.5 font-bold text-black">
              <FileText className="size-4 shrink-0" aria-hidden />
              <span className="truncate">{tenderName}</span>
            </span>
            {corrigendumName && (
              <>
                <span className="font-mono text-[11px] text-slate-500 uppercase">vs.</span>
                <span className="inline-flex min-w-0 items-center gap-1.5 font-bold text-black">
                  <FileText className="size-4 shrink-0" aria-hidden />
                  <span className="truncate">{corrigendumName}</span>
                </span>
              </>
            )}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={checklist.length === 0}
            onClick={() =>
              exportChecklistCsv({ tenderId, tenderName, checklist, impacts })
            }
            className="td-btn-outline inline-flex items-center gap-1.5 px-3.5 py-2 text-xs uppercase disabled:opacity-50"
          >
            <Download className="size-3.5" aria-hidden />
            Export CSV
          </button>

          {canAddCorrigendum && onAddCorrigendum && (
            <div className="flex flex-col items-end gap-1.5">
              <input
                ref={fileInputRef}
                type="file"
                accept="application/pdf,.pdf"
                className="sr-only"
                onChange={(e) => void handleAddCorrigendum(e.target.files?.[0])}
              />
              <button
                type="button"
                disabled={uploadingNext}
                onClick={() => fileInputRef.current?.click()}
                className="td-btn-primary inline-flex items-center gap-2 px-4 py-2 text-xs uppercase disabled:opacity-60"
              >
                {uploadingNext ? (
                  <LoaderCircle className="size-4 animate-spin" aria-hidden />
                ) : (
                  <FilePlus2 className="size-4" aria-hidden />
                )}
                {uploadingNext ? 'Analyzing…' : '+ Add Corrigendum'}
              </button>
              {uploadError && (
                <p role="alert" className="max-w-xs text-right text-xs font-bold text-[#881337]">
                  {uploadError}
                </p>
              )}
            </div>
          )}
        </div>
      </div>

      <ExtractionSummary
        tenderQuality={tenderQuality}
        corrigendumQuality={corrigendumQuality}
        tenderTables={tenderTables}
      />

      <div className="sticky top-16 z-10 mb-5 flex flex-wrap items-center justify-between gap-3 border-2 border-black bg-white p-2 shadow-[4px_4px_0_#0a0a0a]">
        <div
          className="flex flex-wrap gap-1.5"
          role="group"
          aria-label="Results view"
        >
          {tabs.map(({ key, label, count }) => (
            <button
              key={key}
              disabled={saving}
              aria-pressed={view === key}
              onClick={() => selectView(key)}
              className="border-2 border-transparent px-3 py-1.5 font-heading text-xs font-bold tracking-wide text-black uppercase hover:border-black hover:bg-[#fff8cc] aria-pressed:border-black aria-pressed:bg-[#ff5ca8] aria-pressed:text-black aria-pressed:shadow-[2px_2px_0_#0a0a0a]"
            >
              {label}{' '}
              <span className="ml-1 font-mono text-[10px] tabular-nums">{count}</span>
            </button>
          ))}
        </div>
        <div className="flex items-center gap-3 pr-2 font-mono text-[11px] font-bold text-black">
          {reviewedCount + reviewCount > 0 && (
            <progress
              className="h-3 w-24"
              aria-label="Checklist review progress"
              value={reviewedCount}
              max={reviewedCount + reviewCount}
            />
          )}
          {reviewedCount + reviewCount > 0
            ? `${reviewedCount}/${reviewedCount + reviewCount} reviewed`
            : '0 actions due'}
        </div>
      </div>
      <p role="status" className="mb-3 border-2 border-black bg-[#2ee6a6] px-3 py-1.5 font-mono text-xs font-bold text-black empty:hidden">
        {message}
      </p>

      {view === 'risk' ? (
        <RiskDashboard summary={riskSummary} onFilterChanges={handleRiskFilter} />
      ) : view === 'graph' ? (
        <DependencyGraphView graph={dependencyGraph} />
      ) : view === 'versions' ? (
        <VersionHistoryView history={versionHistory} />
      ) : view === 'eval' ? (
        <EvalDashboard />
      ) : view === 'report' ? (
        <ReportPreviewView
          tenderId={tenderId}
          tenderName={tenderName}
          totalClauses={clauses.length}
          impacts={impacts}
          checklist={checklist}
          riskSummary={riskSummary}
          versionHistory={versionHistory}
          auditEvents={auditEvents}
        />
      ) : view === 'changes' ? (
        impacts.length === 0 ? (
          <div className="flex flex-col items-center rounded-xl border border-slate-200 bg-white px-6 py-14 text-center">
            <CircleCheck className="size-8 text-emerald-600" aria-hidden />
            <p className="mt-3 font-semibold text-slate-900">No changes found</p>
            <p className="mt-1 text-sm text-slate-600">The corrigendum doesn’t appear to change any tender clauses.</p>
          </div>
        ) : (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center gap-2">
              <div className="flex flex-wrap gap-1.5" role="group" aria-label="Filter changes by category">
                <button
                  type="button"
                  onClick={() => {
                    setCategoryFilter('ALL')
                    setRiskCategoryFilter('ALL')
                    setRiskLevelFilter('ALL')
                  }}
                  aria-pressed={categoryFilter === 'ALL' && riskCategoryFilter === 'ALL' && riskLevelFilter === 'ALL'}
                  className="rounded-full border border-slate-200 bg-white px-3 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50 aria-pressed:border-teal-600 aria-pressed:bg-teal-50 aria-pressed:text-teal-900"
                >
                  All ({impacts.length})
                </button>
                {needsReviewImpactsCount > 0 && (
                  <button
                    type="button"
                    onClick={() => setCategoryFilter(categoryFilter === 'NEEDS_REVIEW' ? 'ALL' : 'NEEDS_REVIEW')}
                    aria-pressed={categoryFilter === 'NEEDS_REVIEW'}
                    className="rounded-full border border-amber-200 bg-amber-50 px-3 py-1 text-xs font-medium text-amber-900 hover:bg-amber-100 aria-pressed:ring-2 aria-pressed:ring-amber-400"
                  >
                    Needs review ({needsReviewImpactsCount})
                  </button>
                )}
                {availableCategories.map(([cat, count]) => (
                  <button
                    key={cat}
                    type="button"
                    onClick={() => setCategoryFilter(categoryFilter === cat ? 'ALL' : cat)}
                    aria-pressed={categoryFilter === cat}
                    className="rounded-full border border-slate-200 bg-white px-3 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50 aria-pressed:border-teal-600 aria-pressed:bg-teal-50 aria-pressed:text-teal-900"
                  >
                    {cat.replace('_', ' ')} ({count})
                  </button>
                ))}
              </div>

              <div className="ml-auto flex flex-wrap gap-2">
                <select
                  aria-label="Filter by risk category"
                  value={riskCategoryFilter}
                  onChange={(e) => setRiskCategoryFilter(e.target.value)}
                  className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium text-slate-700"
                >
                  <option value="ALL">All risk categories</option>
                  {Object.entries(RISK_CATEGORY_LABEL).map(([k, lbl]) => (
                    <option key={k} value={k}>
                      {lbl}
                    </option>
                  ))}
                </select>
                <select
                  aria-label="Filter by risk severity"
                  value={riskLevelFilter}
                  onChange={(e) => setRiskLevelFilter(e.target.value)}
                  className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium text-slate-700"
                >
                  <option value="ALL">All severities</option>
                  <option value="CRITICAL">CRITICAL</option>
                  <option value="HIGH">HIGH</option>
                  <option value="MEDIUM">MEDIUM</option>
                  <option value="LOW">LOW</option>
                </select>
              </div>
            </div>

            {filteredImpacts.length === 0 ? (
              <div className="rounded-xl border border-slate-200 bg-white px-6 py-10 text-center text-sm text-slate-600">
                No changes match the selected filters.
              </div>
            ) : (
              <div className="space-y-6">
                {filteredImpacts.map((impact, index) => (
                  <ChangeCard
                    key={impact.change_id || `${impact.amendment_ref.amendment_id}-${index}`}
                    impact={impact}
                    originalText={clauseText.get(impact.original_clause_ref.clause_id)}
                    saving={saving}
                    onReview={review}
                    checklistById={checklistById}
                    onOpenItem={openItem}
                  />
                ))}
              </div>
            )}
          </div>
        )
      ) : (
        <ChecklistView
          items={checklist}
          focus={focus}
          defaultReviewerName={defaultReviewerName}
          onExportCsv={() => exportChecklistCsv({ tenderId, tenderName, checklist, impacts })}
          onReviewItem={reviewItem}
        />
      )}
    </main>
  )
}
