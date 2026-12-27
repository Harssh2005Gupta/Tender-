import {
  AlertOctagon,
  AlertTriangle,
  Banknote,
  ClipboardCheck,
  Cpu,
  Scale,
  ShieldAlert,
  UserCheck,
} from 'lucide-react'
import type { BidRiskSummary, RiskCategory, RiskLevel } from '../types'
import { RISK_CATEGORY_LABEL, RISK_LEVEL_STYLE } from '../lib/display'

const RISK_BAR_COLOR: Record<RiskLevel, string> = {
  CRITICAL: 'bg-red-500',
  HIGH: 'bg-amber-500',
  MEDIUM: 'bg-teal-500',
  LOW: 'bg-emerald-500',
}

const LEVEL_ORDER: RiskLevel[] = ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW']
const CATEGORY_ORDER: RiskCategory[] = [
  'ELIGIBILITY_RISK',
  'FINANCIAL_RISK',
  'TECHNICAL_RISK',
  'DEADLINE_RISK',
  'DOCUMENTATION_RISK',
  'CONTRACTUAL_RISK',
  'OPERATIONAL_RISK',
]

function ScoreGauge({ score, level }: { score: number; level: RiskLevel }) {
  const radius = 44
  const circ = 2 * Math.PI * radius
  const dash = Math.max(0, Math.min(100, score)) / 100
  const strokeColor =
    level === 'CRITICAL'
      ? '#ef4444'
      : level === 'HIGH'
        ? '#f59e0b'
        : level === 'MEDIUM'
          ? '#14b8a6'
          : '#10b981'

  return (
    <div className="relative flex size-28 shrink-0 items-center justify-center">
      <svg className="size-28 -rotate-90" viewBox="0 0 100 100" aria-hidden>
        <circle cx="50" cy="50" r={radius} fill="none" stroke="currentColor" strokeWidth="9" className="text-slate-200" />
        <circle
          cx="50"
          cy="50"
          r={radius}
          fill="none"
          stroke={strokeColor}
          strokeWidth="9"
          strokeLinecap="round"
          strokeDasharray={circ}
          strokeDashoffset={circ * (1 - dash)}
        />
      </svg>
      <div className="absolute text-center">
        <div className="text-2xl font-bold tabular-nums text-slate-900">{score}</div>
        <div className="text-[10px] font-semibold tracking-wider text-slate-500 uppercase">/ 100</div>
      </div>
    </div>
  )
}

export function RiskDashboard({
  summary,
  onFilterChanges,
}: {
  summary?: BidRiskSummary | null
  onFilterChanges: (opts: { category?: string; level?: string; reviewOnly?: boolean }) => void
}) {
  if (!summary || summary.total_changes === 0) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white px-6 py-12 text-center text-sm text-slate-600">
        No risk assessments available yet. Analyze a corrigendum to calculate live bid risk intelligence.
      </div>
    )
  }

  const criticalHigh = summary.assessments.filter((a) => a.risk_level === 'CRITICAL' || a.risk_level === 'HIGH')
  const maxCatCount = Math.max(1, ...CATEGORY_ORDER.map((c) => summary.distribution_by_category[c] ?? 0))
  const maxLvlCount = Math.max(1, ...LEVEL_ORDER.map((l) => summary.distribution_by_level[l] ?? 0))

  return (
    <div className="space-y-6">
      {/* Advisory disclaimer */}
      <div className="flex gap-3 rounded-xl border border-slate-200 bg-slate-50 p-4 text-xs leading-relaxed text-slate-700">
        <Scale className="mt-0.5 size-4 shrink-0 text-teal-700" aria-hidden />
        <p>
          <strong className="text-slate-900">Advisory intelligence only:</strong> {summary.disclaimer}
        </p>
      </div>

      {/* Top Hero Row: Overall Score + KPIs */}
      <div className="grid gap-4 lg:grid-cols-[1.2fr_1fr]">
        <section className="flex flex-col gap-4 rounded-xl border border-slate-200 bg-white p-5 sm:flex-row sm:items-center">
          <ScoreGauge score={summary.overall_score} level={summary.overall_level} />
          <div className="min-w-0 flex-1 space-y-2">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-lg font-semibold text-slate-900">Overall Bid Risk Score</h2>
              <span
                className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-semibold ${RISK_LEVEL_STYLE[summary.overall_level]}`}
              >
                {summary.overall_level}
              </span>
            </div>
            <p className="text-xs leading-relaxed text-slate-600">{summary.scoring_explanation}</p>
          </div>
        </section>

        <section className="grid grid-cols-2 gap-3">
          <button
            type="button"
            onClick={() => onFilterChanges({ level: 'HIGH' })}
            className="rounded-xl border border-slate-200 bg-white p-4 text-left hover:border-amber-200"
          >
            <span className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-500">
              <AlertOctagon className="size-3.5 text-red-600" aria-hidden /> Critical & high
            </span>
            <p className="mt-1.5 text-2xl font-bold tabular-nums text-slate-900">{summary.critical_high_count}</p>
            <p className="mt-0.5 text-[11px] text-slate-500">of {summary.total_changes} change(s)</p>
          </button>

          <button
            type="button"
            onClick={() => onFilterChanges({ reviewOnly: true })}
            className="rounded-xl border border-slate-200 bg-white p-4 text-left hover:border-amber-200"
          >
            <span className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-500">
              <UserCheck className="size-3.5 text-amber-600" aria-hidden /> Pending reviews
            </span>
            <p className="mt-1.5 text-2xl font-bold tabular-nums text-slate-900">{summary.pending_human_reviews}</p>
            <p className="mt-0.5 text-[11px] text-slate-500">human sign-off required</p>
          </button>
        </section>
      </div>

      {/* Domain Impact Cards */}
      <section className="grid gap-3 md:grid-cols-3">
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <h3 className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-800">
            <Banknote className="size-4 text-amber-600" aria-hidden /> Financial Impact
          </h3>
          <p className="mt-2 text-xs leading-relaxed text-slate-600">{summary.financial_impact_summary}</p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <h3 className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-800">
            <ShieldAlert className="size-4 text-red-600" aria-hidden /> Eligibility Impact
          </h3>
          <p className="mt-2 text-xs leading-relaxed text-slate-600">{summary.eligibility_impact_summary}</p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <h3 className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-800">
            <Cpu className="size-4 text-teal-600" aria-hidden /> Technical Impact
          </h3>
          <p className="mt-2 text-xs leading-relaxed text-slate-600">{summary.technical_impact_summary}</p>
        </div>
      </section>

      {/* Distributions */}
      <div className="grid gap-4 lg:grid-cols-2">
        <section className="rounded-xl border border-slate-200 bg-white p-5">
          <h3 className="mb-3 text-sm font-semibold text-slate-900">Distribution by severity</h3>
          <div className="space-y-2.5">
            {LEVEL_ORDER.map((lvl) => {
              const count = summary.distribution_by_level[lvl] ?? 0
              const width = count > 0 ? Math.max(8, Math.round((count / maxLvlCount) * 100)) : 0
              return (
                <button
                  key={lvl}
                  type="button"
                  onClick={() => onFilterChanges({ level: lvl })}
                  className="flex w-full items-center gap-3 text-left text-xs hover:opacity-85"
                >
                  <span className="w-20 font-semibold text-slate-700">{lvl}</span>
                  <div className="h-2.5 flex-1 overflow-hidden rounded-full bg-slate-100">
                    <div className={`h-full rounded-full ${RISK_BAR_COLOR[lvl]}`} style={{ width: `${width}%` }} />
                  </div>
                  <span className="w-6 text-right font-semibold tabular-nums text-slate-900">{count}</span>
                </button>
              )
            })}
          </div>
        </section>

        <section className="rounded-xl border border-slate-200 bg-white p-5">
          <h3 className="mb-3 text-sm font-semibold text-slate-900">Distribution by risk category</h3>
          <div className="space-y-2">
            {CATEGORY_ORDER.map((cat) => {
              const count = summary.distribution_by_category[cat] ?? 0
              const width = count > 0 ? Math.max(8, Math.round((count / maxCatCount) * 100)) : 0
              return (
                <button
                  key={cat}
                  type="button"
                  onClick={() => onFilterChanges({ category: cat })}
                  className="flex w-full items-center gap-3 text-left text-xs hover:opacity-85"
                >
                  <span className="w-36 truncate font-medium text-slate-700">{RISK_CATEGORY_LABEL[cat]}</span>
                  <div className="h-2 flex-1 overflow-hidden rounded-full bg-slate-100">
                    <div className="h-full rounded-full bg-teal-600" style={{ width: `${width}%` }} />
                  </div>
                  <span className="w-6 text-right font-semibold tabular-nums text-slate-900">{count}</span>
                </button>
              )
            })}
          </div>
        </section>
      </div>

      {/* Critical & High Risk Highlights */}
      <section className="rounded-xl border border-slate-200 bg-white p-5">
        <div className="mb-3 flex items-center gap-2">
          <AlertTriangle className="size-4 text-amber-600" aria-hidden />
          <h3 className="text-sm font-semibold text-slate-900">Critical & High-Risk Changes</h3>
          <span className="text-xs text-slate-500">({criticalHigh.length})</span>
        </div>
        {criticalHigh.length === 0 ? (
          <p className="text-xs text-slate-600">No critical or high-risk changes detected in this analysis.</p>
        ) : (
          <ul className="space-y-3">
            {criticalHigh.map((a) => (
              <li key={a.change_id} className="rounded-lg border border-slate-200 bg-slate-50 p-3.5 text-xs">
                <div className="flex flex-wrap items-center gap-2">
                  <span className={`rounded-md border px-2 py-0.5 font-semibold ${RISK_LEVEL_STYLE[a.risk_level]}`}>
                    {a.risk_level} · {a.risk_score}
                  </span>
                  <span className="rounded-md border border-slate-200 bg-white px-2 py-0.5 font-medium text-slate-700">
                    {RISK_CATEGORY_LABEL[a.risk_category]}
                  </span>
                  <span className="font-semibold text-slate-900">{a.clause_id}</span>
                  {a.needs_human_review && (
                    <span className="ml-auto font-medium text-amber-800">Human review required</span>
                  )}
                </div>
                <p className="mt-2 font-medium text-slate-900">{a.reason}</p>
                <p className="mt-1 text-slate-600">
                  <span className="font-semibold text-slate-700">Potential impact:</span> {a.potential_impact}
                </p>
                <p className="mt-1 text-slate-700">
                  <span className="font-semibold text-slate-900">Recommended action:</span> {a.recommended_action}
                </p>
              </li>
            ))}
          </ul>
        )}
      </section>

      {/* Prioritized Recommended Actions */}
      {summary.recommended_actions.length > 0 && (
        <section className="rounded-xl border border-slate-200 bg-white p-5">
          <div className="mb-3 flex items-center gap-2">
            <ClipboardCheck className="size-4 text-teal-700" aria-hidden />
            <h3 className="text-sm font-semibold text-slate-900">Prioritized Recommended Actions</h3>
          </div>
          <ol className="space-y-2 text-xs">
            {summary.recommended_actions.map((item, idx) => (
              <li
                key={`${item.change_id}-${idx}`}
                className="flex flex-col gap-1 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2.5 sm:flex-row sm:items-center sm:gap-3"
              >
                <span className="shrink-0 font-semibold text-slate-500">#{idx + 1}</span>
                <span className="shrink-0 font-semibold text-slate-900">{item.clause_id}</span>
                <span className="flex-1 text-slate-700">{item.action}</span>
                <span className="shrink-0 text-[11px] font-semibold text-slate-600">{item.risk_level}</span>
              </li>
            ))}
          </ol>
        </section>
      )}
    </div>
  )
}
