import { useEffect, useState } from 'react'
import {
  Activity,
  AlertOctagon,
  ArrowRight,
  BarChart3,
  FilePlus2,
  FolderKanban,
  GitCompareArrows,
  LoaderCircle,
  UserCheck,
} from 'lucide-react'
import { getDashboardSummary, isDemo } from '../api'
import type { PlatformDashboardSummary, RiskLevel } from '../types'
import { RISK_LEVEL_STYLE, formatTimestamp } from '../lib/display'
import { ProvenanceBadge } from './Badges'

const LEVEL_ORDER: RiskLevel[] = ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW']
const BAR_COLORS: Record<RiskLevel, string> = {
  CRITICAL: 'bg-red-500',
  HIGH: 'bg-amber-500',
  MEDIUM: 'bg-teal-500',
  LOW: 'bg-emerald-500',
}

export function DashboardView({
  onNewTender,
  onOpenWorkspace,
  onOpenTender,
  onOpenEval,
}: {
  onNewTender: () => void
  onOpenWorkspace: () => void
  onOpenTender: (tenderId: string, filename: string) => void
  onOpenEval: () => void
}) {
  const [summary, setSummary] = useState<PlatformDashboardSummary | null>(null)
  const [loading, setLoading] = useState(!isDemo)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (isDemo) return
    const controller = new AbortController()
    getDashboardSummary(controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) setSummary(data)
      })
      .catch((err) => {
        if (!controller.signal.aborted) {
          setError(err instanceof Error ? err.message : 'Unable to load dashboard summary.')
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false)
      })
    return () => controller.abort()
  }, [])

  if (isDemo) {
    return (
      <main className="mx-auto w-full max-w-5xl px-4 py-12 sm:px-6">
        <div className="rounded-2xl border border-slate-200 bg-white p-8 text-center">
          <h1 className="text-xl font-semibold text-slate-900">Portfolio Dashboard</h1>
          <p className="mt-2 text-sm text-slate-600">
            The portfolio dashboard reads persistent records from the FastAPI SQLite backend. In stateless demo mode,
            start a comparison to analyze documents inside this browser tab.
          </p>
          <button
            type="button"
            onClick={onNewTender}
            className="primary mt-5 inline-flex items-center gap-2 rounded-lg px-4 py-2.5 text-sm font-semibold"
          >
            <FilePlus2 className="size-4" aria-hidden />
            Compare documents
          </button>
        </div>
      </main>
    )
  }

  if (loading) {
    return (
      <main className="mx-auto flex w-full max-w-6xl items-center justify-center gap-2 px-4 py-24 text-sm text-slate-500">
        <LoaderCircle className="size-5 animate-spin text-teal-600" aria-hidden />
        Loading live platform metrics…
      </main>
    )
  }

  if (error || !summary) {
    return (
      <main className="mx-auto w-full max-w-5xl px-4 py-12 sm:px-6">
        <div role="alert" className="rounded-xl border border-red-200 bg-red-50 p-6 text-sm text-red-900">
          <p className="font-semibold">Couldn’t load dashboard metrics</p>
          <p className="mt-1">{error || 'Backend did not return a valid summary.'}</p>
          <button
            type="button"
            onClick={onNewTender}
            className="primary mt-4 inline-flex items-center gap-2 rounded-lg px-4 py-2 text-xs font-semibold"
          >
            Go to upload &amp; compare
          </button>
        </div>
      </main>
    )
  }

  const maxRiskCount = Math.max(1, ...LEVEL_ORDER.map((l) => summary.risk_distribution[l] ?? 0))

  return (
    <main className="mx-auto w-full max-w-6xl space-y-6 px-4 pt-8 pb-16 sm:px-6">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-xs font-semibold tracking-wider text-teal-700 uppercase">Tender Intelligence Platform</p>
          <h1 className="display-title mt-1">Portfolio Dashboard</h1>
          <p className="mt-1 text-sm text-slate-600">
            Live metrics aggregated directly from stored tenders, corrigenda, risk assessments, and audit events.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={onOpenEval}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
          >
            <BarChart3 className="size-4 text-teal-700" aria-hidden />
            Evaluation
          </button>
          <button
            type="button"
            onClick={onNewTender}
            className="primary inline-flex items-center gap-2 rounded-lg px-4 py-2 text-sm font-semibold"
          >
            <FilePlus2 className="size-4" aria-hidden />
            New Tender Analysis
          </button>
        </div>
      </header>

      {/* Live KPI Cards */}
      <section className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5" aria-label="Platform metrics">
        {[
          { label: 'Total tenders', value: summary.total_tenders, icon: FolderKanban, tone: 'text-teal-700' },
          { label: 'Amendments analyzed', value: summary.amendments_analyzed, icon: GitCompareArrows, tone: 'text-teal-700' },
          { label: 'Detected changes', value: summary.detected_changes, icon: Activity, tone: 'text-slate-700' },
          { label: 'High-risk changes', value: summary.high_risk_changes, icon: AlertOctagon, tone: 'text-red-600' },
          { label: 'Pending reviews', value: summary.pending_reviews, icon: UserCheck, tone: 'text-amber-600' },
        ].map(({ label, value, icon: Icon, tone }) => (
          <div key={label} className="rounded-xl border border-slate-200 bg-white p-4">
            <span className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-500">
              <Icon className={`size-4 ${tone}`} aria-hidden />
              {label}
            </span>
            <p className="mt-2 text-2xl font-bold tabular-nums text-slate-900">{value}</p>
          </div>
        ))}
      </section>

      <div className="grid gap-4 lg:grid-cols-[1.2fr_1fr]">
        {/* Recent Tenders */}
        <section className="rounded-xl border border-slate-200 bg-white p-5">
          <div className="mb-4 flex items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-slate-900">Active Tender Workspaces</h2>
            <button
              type="button"
              onClick={onOpenWorkspace}
              className="inline-flex items-center gap-1 text-xs font-semibold text-teal-700 hover:underline"
            >
              Manage all
              <ArrowRight className="size-3.5" aria-hidden />
            </button>
          </div>
          {summary.tenders.length === 0 ? (
            <div className="rounded-lg border border-dashed border-slate-200 bg-slate-50 px-5 py-8 text-center text-xs text-slate-600">
              <p>No tenders uploaded yet.</p>
              <button
                type="button"
                onClick={onNewTender}
                className="primary mt-3 inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-semibold"
              >
                <FilePlus2 className="size-3.5" aria-hidden />
                Upload your first tender
              </button>
            </div>
          ) : (
            <ul className="space-y-2.5">
              {summary.tenders.slice(0, 6).map((t) => (
                <li key={t.tender_id}>
                  <button
                    type="button"
                    onClick={() => onOpenTender(t.tender_id, t.filename)}
                    className="flex w-full items-center justify-between gap-3 rounded-lg border border-slate-200 bg-slate-50 p-3 text-left text-xs hover:border-teal-200 hover:bg-teal-50/40"
                  >
                    <div className="min-w-0 flex-1">
                      <p className="truncate font-semibold text-slate-900">{t.filename}</p>
                      <p className="mt-0.5 text-slate-500">
                        {t.clause_count} clauses · {t.corrigenda_count} corrigend{t.corrigenda_count === 1 ? 'um' : 'a'} ·{' '}
                        {t.pending_reviews_count} pending review{t.pending_reviews_count === 1 ? '' : 's'}
                      </p>
                    </div>
                    <span
                      className={`shrink-0 rounded-full border px-2 py-0.5 text-[11px] font-semibold ${RISK_LEVEL_STYLE[t.overall_risk_level]}`}
                    >
                      {t.overall_risk_level} ({t.overall_risk_score})
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>

        {/* Risk Distribution + Recent Activity */}
        <div className="space-y-4">
          <section className="rounded-xl border border-slate-200 bg-white p-5">
            <h2 className="mb-3 text-sm font-semibold text-slate-900">Portfolio Risk Distribution</h2>
            <div className="space-y-2.5">
              {LEVEL_ORDER.map((lvl) => {
                const count = summary.risk_distribution[lvl] ?? 0
                const width = count > 0 ? Math.max(8, Math.round((count / maxRiskCount) * 100)) : 0
                return (
                  <div key={lvl} className="flex items-center gap-3 text-xs">
                    <span className="w-20 font-semibold text-slate-700">{lvl}</span>
                    <div className="h-2.5 flex-1 overflow-hidden rounded-full bg-slate-100">
                      <div className={`h-full rounded-full ${BAR_COLORS[lvl]}`} style={{ width: `${width}%` }} />
                    </div>
                    <span className="w-6 text-right font-semibold tabular-nums text-slate-900">{count}</span>
                  </div>
                )
              })}
            </div>
          </section>

          <section className="rounded-xl border border-slate-200 bg-white p-5">
            <h2 className="mb-3 text-sm font-semibold text-slate-900">Recent Activity</h2>
            {summary.recent_activity.length === 0 ? (
              <p className="text-xs text-slate-500">No audit events recorded yet.</p>
            ) : (
              <ol className="space-y-2.5 text-xs">
                {summary.recent_activity.slice(0, 6).map((evt) => (
                  <li key={evt.event_id} className="rounded-lg border border-slate-200 bg-slate-50 p-2.5">
                    <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-slate-500">
                      <span className="font-semibold text-slate-800">{evt.action}</span>
                      <ProvenanceBadge source={evt.verification_source} />
                      <span className="ml-auto">{formatTimestamp(evt.timestamp)}</span>
                    </div>
                    <p className="mt-1 text-slate-700">
                      <span className="font-medium">{evt.actor}</span> · {evt.entity_type}:{evt.entity_id}
                      {evt.new_value ? ` → ${evt.new_value}` : ''}
                    </p>
                  </li>
                ))}
              </ol>
            )}
          </section>
        </div>
      </div>
    </main>
  )
}
