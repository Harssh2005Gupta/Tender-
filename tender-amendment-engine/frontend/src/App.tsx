import { LoaderCircle } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import {
  ApiError,
  analyzeAmendment,
  compareFiles,
  getAuditEvents,
  getChecklist,
  getDashboardSummary,
  getDependencyGraph,
  getReport,
  getTenderVersions,
  ingestTender,
  isDemo,
  reviewChecklistItem,
  saveChecklist,
} from './api'
import { AppShell, type AppRoute } from './components/AppShell'
import type { ReviewSubmission } from './components/ChecklistView'
import { DashboardView } from './components/DashboardView'
import { ErrorBoundary } from './components/ErrorBoundary'
import { EvalDashboard } from './components/EvalDashboard'
import { Footer } from './components/Footer'
import { HelpView } from './components/HelpView'
import { ReportsHubView } from './components/ReportsHubView'
import { ResultsScreen } from './components/ResultsScreen'
import { ReviewQueueView } from './components/ReviewQueueView'
import { SettingsView } from './components/SettingsView'
import { UploadScreen, type FriendlyError, type LiveExtractionStats, type Progress } from './components/UploadScreen'
import { WorkspaceListView } from './components/WorkspaceListView'
import type {
  AmendmentImpact,
  AuditEventRecord,
  AuditTrailEntry,
  BidRiskSummary,
  ChecklistItem,
  DependencyGraphResponse,
  DocumentExtractionQuality,
  ExtractedTable,
  TenderClause,
  TenderVersionHistoryResponse,
} from './types'
import { useApiHealth } from './useApiHealth'

interface Results {
  tenderId: string
  tenderName: string
  corrigendumName: string | null
  clauses: TenderClause[]
  impacts: AmendmentImpact[]
  checklist: ChecklistItem[]
  tenderQuality?: DocumentExtractionQuality | null
  corrigendumQuality?: DocumentExtractionQuality | null
  tenderTables?: ExtractedTable[]
  riskSummary?: BidRiskSummary | null
  versionHistory?: TenderVersionHistoryResponse | null
  dependencyGraph?: DependencyGraphResponse | null
  auditEvents?: AuditEventRecord[]
}

interface SavedSession {
  tenderId: string
  corrigendumName: string | null
}

const SESSION_KEY = 'tender-amendment-checker:session'
const REVIEWER_KEY = 'tenderdelta:reviewer-name'

function readDemoResults(): Results | null {
  if (!isDemo) return null
  try {
    return JSON.parse(sessionStorage.getItem(SESSION_KEY) ?? 'null')
  } catch {
    return null
  }
}

function readSession(): SavedSession | null {
  try {
    const raw = localStorage.getItem(SESSION_KEY)
    return raw ? (JSON.parse(raw) as SavedSession) : null
  } catch {
    return null
  }
}

function readReviewerName(): string {
  try {
    return localStorage.getItem(REVIEWER_KEY) ?? ''
  } catch {
    return ''
  }
}

function toFriendlyError(stage: Progress, error: unknown): FriendlyError {
  if (error instanceof ApiError && (error.status === 0 || error.status >= 500)) {
    return {
      title: 'Couldn’t reach the checking service.',
      detail: 'Make sure the FastAPI backend is running on port 8000, then try again.',
    }
  }
  const detail = error instanceof Error ? error.message : undefined
  return stage === 'reading'
    ? { title: 'We couldn’t read the tender PDF.', detail }
    : { title: 'We couldn’t compare the corrigendum.', detail }
}

async function loadSample(name: string): Promise<File> {
  const response = await fetch(`/demo/${name}`)
  if (!response.ok) throw new Error('The sample files are missing.')
  return new File([await response.blob()], name, { type: 'application/pdf' })
}

export default function App() {
  const health = useApiHealth()
  const initialDemo = readDemoResults()
  const initialSaved = !isDemo ? readSession() : null

  const [route, setRoute] = useState<AppRoute>(() => {
    if (isDemo) return initialDemo ? 'tender' : 'upload'
    return initialSaved ? 'tender' : 'dashboard'
  })
  const [results, setResults] = useState<Results | null>(initialDemo)
  const [restoring, setRestoring] = useState(() => Boolean(initialSaved))
  const [progress, setProgress] = useState<Progress | null>(null)
  const [liveStats, setLiveStats] = useState<LiveExtractionStats | null>(null)
  const [error, setError] = useState<FriendlyError | null>(null)
  const [restoreFailed, setRestoreFailed] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const [pendingReviewTotal, setPendingReviewTotal] = useState(0)
  const [reviewerName, setReviewerName] = useState(readReviewerName)
  const runId = useRef(0)

  function refreshPendingBadge() {
    if (isDemo) return
    getDashboardSummary()
      .then((s) => setPendingReviewTotal(s.pending_reviews))
      .catch(() => {
        // Ignore badge refresh failures
      })
  }

  useEffect(() => {
    if (isDemo) return
    const controller = new AbortController()
    getDashboardSummary(controller.signal)
      .then((s) => {
        if (!controller.signal.aborted) setPendingReviewTotal(s.pending_reviews)
      })
      .catch(() => {
        // Ignore badge fetch errors
      })
    return () => controller.abort()
  }, [route])

  useEffect(() => {
    if (isDemo || !initialSaved) return
    const controller = new AbortController()
    loadTenderWorkspace(initialSaved.tenderId, initialSaved.corrigendumName, controller.signal)
      .then((loaded) => {
        if (!controller.signal.aborted) setResults(loaded)
      })
      .catch(() => {
        if (!controller.signal.aborted) setRestoreFailed(true)
      })
      .finally(() => {
        if (!controller.signal.aborted) setRestoring(false)
      })
    return () => controller.abort()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [attempt])

  function handleSaveReviewerName(next: string) {
    setReviewerName(next)
    try {
      localStorage.setItem(REVIEWER_KEY, next)
    } catch {
      // Ignore storage restrictions.
    }
  }

  async function loadTenderWorkspace(
    tenderId: string,
    corrigendumName: string | null,
    signal?: AbortSignal,
  ): Promise<Results> {
    const [report, state, versionHistory, dependencyGraph, auditEvents] = await Promise.all([
      getReport(tenderId, signal),
      getChecklist(tenderId, signal),
      getTenderVersions(tenderId, signal).catch(() => null),
      getDependencyGraph(tenderId, false, signal).catch(() => null),
      getAuditEvents(tenderId, signal).catch(() => []),
    ])
    const latestReportFile =
      typeof state.amendment_reports?.[0]?.filename === 'string'
        ? state.amendment_reports[0].filename
        : null
    const derivedCorrigendumName =
      corrigendumName ??
      versionHistory?.versions
        .filter((v) => v.doc_role === 'amendment')
        .at(-1)?.filename ??
      latestReportFile
    return {
      tenderId,
      tenderName: state.filename,
      corrigendumName: derivedCorrigendumName,
      clauses: state.clauses,
      impacts: report.impacts,
      checklist: state.checklist,
      riskSummary: report.risk_summary,
      versionHistory,
      dependencyGraph,
      auditEvents,
    }
  }

  async function openSavedTender(tenderId: string) {
    setRestoreFailed(false)
    setRestoring(true)
    setRoute('tender')
    try {
      const loaded = await loadTenderWorkspace(tenderId, null)
      try {
        localStorage.setItem(
          SESSION_KEY,
          JSON.stringify({ tenderId, corrigendumName: loaded.corrigendumName } satisfies SavedSession),
        )
      } catch {
        // Ignore storage restrictions.
      }
      setResults(loaded)
      window.scrollTo({ top: 0 })
    } catch {
      setRestoreFailed(true)
    } finally {
      setRestoring(false)
    }
  }

  async function compare(getFiles: () => Promise<[File, File]>) {
    const id = ++runId.current
    setError(null)
    setLiveStats({ uploadPercent: 0 })
    setProgress('reading')
    let stage: Progress = 'reading'
    try {
      const [tenderFile, corrigendumFile] = await getFiles()
      if (isDemo) {
        if (tenderFile.size + corrigendumFile.size > 4000000) {
          throw new Error('Choose PDFs smaller than 4 MB combined.')
        }
        stage = 'comparing'
        setProgress(stage)
        const comparison = await compareFiles<Results>(tenderFile, corrigendumFile, (pct) => {
          if (id === runId.current) setLiveStats((prev) => ({ ...(prev ?? {}), uploadPercent: pct }))
        })
        if (id !== runId.current) return
        try {
          sessionStorage.setItem(SESSION_KEY, JSON.stringify(comparison))
        } catch {
          throw new Error('Allow tab storage or try smaller files to save the review.')
        }
        setResults(comparison)
        setRoute('tender')
        window.scrollTo({ top: 0 })
        return
      }
      const tender = await ingestTender(tenderFile, (pct) => {
        if (id === runId.current) setLiveStats({ uploadPercent: pct })
      })
      if (id !== runId.current) return
      stage = 'comparing'
      setProgress('comparing')
      setLiveStats({
        uploadPercent: 0,
        pagesProcessed: tender.extraction_quality?.total_pages,
        clausesExtracted: tender.clauses_extracted,
        ocrStatus: tender.extraction_quality?.ocr_status,
        warningCount: tender.warnings?.filter((w) => w.severity !== 'info').length ?? 0,
      })
      const analysis = await analyzeAmendment(tender.tender_id, corrigendumFile, (pct) => {
        if (id === runId.current) {
          setLiveStats((prev) => ({
            ...(prev ?? { uploadPercent: pct }),
            uploadPercent: pct,
          }))
        }
      })
      if (id !== runId.current) return
      const auditEvents = await getAuditEvents(tender.tender_id).catch(() => [])
      try {
        localStorage.setItem(
          SESSION_KEY,
          JSON.stringify({ tenderId: tender.tender_id, corrigendumName: analysis.filename } satisfies SavedSession),
        )
      } catch {
        // Ignore storage restrictions.
      }
      setResults({
        tenderId: tender.tender_id,
        tenderName: tender.filename,
        corrigendumName: analysis.filename,
        clauses: tender.clauses,
        impacts: analysis.impacts,
        checklist: analysis.updated_checklist,
        tenderQuality: tender.extraction_quality,
        corrigendumQuality: analysis.extraction_quality,
        tenderTables: tender.tables,
        riskSummary: analysis.risk_summary,
        versionHistory: analysis.version_history,
        dependencyGraph: analysis.dependency_graph,
        auditEvents,
      })
      refreshPendingBadge()
      setRoute('tender')
      window.scrollTo({ top: 0 })
    } catch (err) {
      if (id === runId.current) setError(toFriendlyError(stage, err))
    } finally {
      if (id === runId.current) {
        setProgress(null)
        setLiveStats(null)
      }
    }
  }

  async function submitHumanReview(itemId: string, submission: ReviewSubmission) {
    if (!results) return
    if (isDemo) {
      const now = new Date().toISOString()
      const next = results.checklist.map((item) => {
        if (item.item_id !== itemId) return item
        const prev = item.audit_trail.at(-1)
        return {
          ...item,
          status: submission.status,
          reviewer_name: submission.reviewerName,
          reviewer_note: submission.reviewerNote || null,
          last_reviewed_at: now,
          verification_source: 'HUMAN_VERIFIED' as const,
          needs_human_review: submission.status === 'NEEDS_CLARIFICATION' || submission.status === 'NEEDS_REREVIEW',
          audit_trail: [
            ...item.audit_trail,
            {
              timestamp: now,
              amendment_id: 'HUMAN-REVIEW',
              change_type: 'CLARIFIED' as const,
              previous_status: item.status,
              new_status: submission.status,
              delta_summary: `Human reviewer '${submission.reviewerName}' updated status from ${item.status} to ${submission.status}.`,
              action_required: submission.reviewerNote || prev?.action_required || item.description,
              confidence_score: 1.0,
              needs_human_review: submission.status === 'NEEDS_CLARIFICATION',
              review_reason: submission.reviewerNote || null,
              original_clause_ref: prev?.original_clause_ref ?? {
                clause_id: item.linked_clause_ids[0] ?? 'MANUAL',
                page_number: 0,
                excerpt: item.description.slice(0, 200),
              },
              amendment_ref: {
                amendment_id: 'HUMAN-REVIEW',
                page_number: prev?.amendment_ref.page_number ?? 0,
                excerpt: submission.reviewerNote || `Reviewed by ${submission.reviewerName}`,
              },
              reviewer_name: submission.reviewerName,
              reviewer_note: submission.reviewerNote || null,
              verification_source: 'HUMAN_VERIFIED' as const,
            },
          ],
        }
      })
      const updated = { ...results, checklist: next }
      sessionStorage.setItem(SESSION_KEY, JSON.stringify(updated))
      setResults(updated)
      return
    }
    const savedItem = await reviewChecklistItem(results.tenderId, itemId, {
      status: submission.status,
      reviewer_name: submission.reviewerName,
      reviewer_note: submission.reviewerNote || undefined,
    })
    const events = await getAuditEvents(results.tenderId).catch(() => results.auditEvents ?? [])
    setResults((current) =>
      current && current.tenderId === results.tenderId
        ? {
            ...current,
            checklist: current.checklist.map((i) => (i.item_id === itemId ? savedItem : i)),
            auditEvents: events,
          }
        : current,
    )
    refreshPendingBadge()
  }

  async function markDone(itemId: string) {
    if (!results) return
    const now = new Date().toISOString()
    const next = results.checklist.map((item) => {
      if (item.item_id !== itemId) return item
      const previous = item.audit_trail.at(-1)
      const clause = results.clauses.find((entry) => entry.clause_id === item.linked_clause_ids[0])
      const signoffEntry: AuditTrailEntry = {
        timestamp: now,
        amendment_id: 'HUMAN-SIGNOFF',
        change_type: 'CLARIFIED',
        previous_status: item.status,
        new_status: 'VERIFIED',
        delta_summary: 'Reviewed and marked verified after addressing corrigendum changes.',
        action_required: previous?.action_required || item.description,
        confidence_score: 1.0,
        needs_human_review: false,
        review_reason: null,
        original_clause_ref: previous?.original_clause_ref ?? {
          clause_id: item.linked_clause_ids[0] ?? 'MANUAL',
          page_number: clause?.page_number ?? 0,
          excerpt: item.description.slice(0, 200),
        },
        amendment_ref: {
          amendment_id: 'HUMAN-SIGNOFF',
          page_number: previous?.amendment_ref.page_number ?? 0,
          excerpt: 'Signed off in TenderDelta.',
        },
      }
      return {
        ...item,
        status: 'VERIFIED' as const,
        needs_human_review: false,
        audit_trail: [...item.audit_trail, signoffEntry],
      }
    })
    if (isDemo) {
      const updated = { ...results, checklist: next }
      sessionStorage.setItem(SESSION_KEY, JSON.stringify(updated))
      setResults(updated)
      return
    }
    const saved = await saveChecklist(results.tenderId, next)
    setResults((current) =>
      current && current.tenderId === results.tenderId ? { ...current, checklist: saved } : current,
    )
    refreshPendingBadge()
  }

  async function addCorrigendum(file: File) {
    if (!results || isDemo) return
    const analysis = await analyzeAmendment(results.tenderId, file)
    const [report, events] = await Promise.all([
      getReport(results.tenderId),
      getAuditEvents(results.tenderId).catch(() => results.auditEvents ?? []),
    ])
    setResults((current) =>
      current && current.tenderId === results.tenderId
        ? {
            ...current,
            corrigendumName: analysis.filename,
            impacts: report.impacts,
            checklist: analysis.updated_checklist,
            corrigendumQuality: analysis.extraction_quality,
            riskSummary: report.risk_summary ?? analysis.risk_summary,
            versionHistory: analysis.version_history,
            dependencyGraph: analysis.dependency_graph,
            auditEvents: events,
          }
        : current,
    )
    refreshPendingBadge()
  }

  function handleNavigate(next: AppRoute) {
    setError(null)
    setRestoreFailed(false)
    setRoute(next)
    window.scrollTo({ top: 0 })
  }

  function resetToUpload() {
    runId.current++
    setRestoreFailed(false)
    try {
      const storage = isDemo ? sessionStorage : localStorage
      storage.removeItem(SESSION_KEY)
    } catch {
      // Ignore storage restrictions.
    }
    setResults(null)
    setProgress(null)
    setError(null)
    setRoute('upload')
    window.scrollTo({ top: 0 })
  }

  return (
    <ErrorBoundary>
      <AppShell
        route={route}
        health={health}
        isDemo={isDemo}
        hasActiveTender={Boolean(results)}
        activeTenderName={results?.tenderName}
        pendingReviewTotal={pendingReviewTotal}
        reviewerName={reviewerName}
        onNavigate={handleNavigate}
        onOpenTender={(tid) => void openSavedTender(tid)}
      >
        {isDemo && (
          <p className="border-b-2 border-black bg-[#ffe14d] px-4 py-1.5 text-center font-mono text-[11px] font-bold text-black uppercase">
            Demo Mode · Use public PDFs only (4 MB combined). Reviews remain inside this browser tab.
          </p>
        )}

        {route === 'dashboard' ? (
          <DashboardView
            onNewTender={() => handleNavigate('upload')}
            onOpenWorkspace={() => handleNavigate('workspace')}
            onOpenTender={(tid) => void openSavedTender(tid)}
            onOpenReview={() => handleNavigate('review')}
            onOpenEval={() => handleNavigate('eval')}
          />
        ) : route === 'workspace' ? (
          <WorkspaceListView
            mode="workspace"
            onNewTender={() => handleNavigate('upload')}
            onOpenTender={(tid) => void openSavedTender(tid)}
          />
        ) : route === 'history' ? (
          <WorkspaceListView
            mode="history"
            onNewTender={() => handleNavigate('upload')}
            onOpenTender={(tid) => void openSavedTender(tid)}
          />
        ) : route === 'review' ? (
          <ReviewQueueView
            defaultReviewerName={reviewerName}
            onOpenTender={(tid) => void openSavedTender(tid)}
            onQueueChanged={refreshPendingBadge}
          />
        ) : route === 'reports' ? (
          <ReportsHubView onOpenTender={(tid) => void openSavedTender(tid)} />
        ) : route === 'settings' ? (
          <SettingsView reviewerName={reviewerName} onSaveReviewerName={handleSaveReviewerName} />
        ) : route === 'help' ? (
          <HelpView onNewAnalysis={() => handleNavigate('upload')} />
        ) : route === 'eval' ? (
          <main className="mx-auto w-full max-w-7xl px-4 pt-8 pb-16 sm:px-6">
            <EvalDashboard />
          </main>
        ) : route === 'tender' && restoring ? (
          <div className="flex justify-center pt-24 text-black" role="status" aria-label="Loading your results">
            <LoaderCircle className="size-7 animate-spin text-[#ff5ca8]" aria-hidden />
          </div>
        ) : route === 'tender' && restoreFailed ? (
          <main className="mx-auto max-w-xl p-8">
            <div className="td-card p-6">
              <h1 className="display-title !text-xl">Couldn’t Reopen Comparison</h1>
              <p role="alert" className="my-4 text-sm text-slate-700">
                Check the backend connection and try again, or start a new tender analysis.
              </p>
              <div className="flex flex-wrap gap-3">
                <button
                  type="button"
                  className="td-btn-primary px-4 py-2 text-xs uppercase"
                  onClick={() => {
                    setRestoreFailed(false)
                    setRestoring(true)
                    setAttempt((a) => a + 1)
                  }}
                >
                  Retry
                </button>
                <button
                  type="button"
                  className="td-btn-outline px-4 py-2 text-xs uppercase"
                  onClick={resetToUpload}
                >
                  New Tender
                </button>
              </div>
            </div>
          </main>
        ) : route === 'tender' && results ? (
          <ResultsScreen
            key={results.tenderId}
            tenderId={results.tenderId}
            clauses={results.clauses}
            tenderName={results.tenderName}
            corrigendumName={results.corrigendumName}
            impacts={results.impacts}
            checklist={results.checklist}
            tenderQuality={results.tenderQuality}
            corrigendumQuality={results.corrigendumQuality}
            tenderTables={results.tenderTables}
            riskSummary={results.riskSummary}
            versionHistory={results.versionHistory}
            dependencyGraph={results.dependencyGraph}
            auditEvents={results.auditEvents}
            defaultReviewerName={reviewerName}
            canAddCorrigendum={!isDemo}
            onAddCorrigendum={addCorrigendum}
            onMarkDone={markDone}
            onReviewItem={submitHumanReview}
          />
        ) : (
          <UploadScreen
            progress={progress}
            liveStats={liveStats}
            error={error}
            offline={health === 'offline'}
            onCompare={(tender, corrigendum) => void compare(async () => [tender, corrigendum])}
            onTrySample={() =>
              void compare(() => Promise.all([loadSample('sample_tender.pdf'), loadSample('sample_corrigendum.pdf')]))
            }
          />
        )}
        <Footer />
      </AppShell>
    </ErrorBoundary>
  )
}
