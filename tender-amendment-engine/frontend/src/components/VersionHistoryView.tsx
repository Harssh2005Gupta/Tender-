import { useMemo, useState } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  FileStack,
  GitBranch,
  History,
  Layers,
  RotateCcw,
} from 'lucide-react'
import type { LineageStatus, TenderVersionHistoryResponse } from '../types'
import { formatTimestamp } from '../lib/display'

const LINEAGE_STYLE: Record<LineageStatus, string> = {
  EFFECTIVE: 'border-emerald-200 bg-emerald-50 text-emerald-800',
  SUPERSEDED: 'border-slate-200 bg-slate-100 text-slate-600',
  REPEATED: 'border-teal-200 bg-teal-50 text-teal-900',
  REVERTED: 'border-amber-200 bg-amber-50 text-amber-900',
  CONFLICT: 'border-red-200 bg-red-50 text-red-800',
  UNRESOLVED: 'border-amber-200 bg-amber-50 text-amber-900',
  UNCHANGED: 'border-slate-200 bg-slate-50 text-slate-600',
}

type SubView = 'timeline' | 'effective'

export function VersionHistoryView({
  history,
}: {
  history?: TenderVersionHistoryResponse | null
}) {
  const [subView, setSubView] = useState<SubView>('timeline')
  const [statusFilter, setStatusFilter] = useState<string>('ALL')

  const filteredReqs = useMemo(() => {
    const reqs = history?.consolidated_requirements ?? []
    if (statusFilter === 'ALL') return reqs
    return reqs.filter((r) => r.status === statusFilter)
  }, [history, statusFilter])

  if (!history || history.versions.length === 0) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white px-6 py-12 text-center text-sm text-slate-600">
        No version history recorded yet. Upload a tender and corrigendum to build the amendment timeline.
      </div>
    )
  }

  // Group clause version entries by version_id for the timeline
  const entriesByVersion = new Map<string, TenderVersionHistoryResponse['consolidated_requirements'][number]['history']>()
  for (const req of history.consolidated_requirements) {
    for (const h of req.history) {
      const list = entriesByVersion.get(h.version_id) ?? []
      list.push(h)
      entriesByVersion.set(h.version_id, list)
    }
  }

  return (
    <div className="space-y-6">
      {/* KPI strip */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
        <div className="rounded-xl border border-slate-200 bg-white p-3.5">
          <p className="text-[11px] font-medium text-slate-500">Versions</p>
          <p className="mt-1 text-xl font-bold tabular-nums text-slate-900">{history.total_versions}</p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-3.5">
          <p className="text-[11px] font-medium text-slate-500">Corrigenda</p>
          <p className="mt-1 text-xl font-bold tabular-nums text-slate-900">{history.total_corrigenda}</p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-3.5">
          <p className="text-[11px] font-medium text-red-700">Conflicts</p>
          <p className="mt-1 text-xl font-bold tabular-nums text-red-800">{history.conflicts_count}</p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-3.5">
          <p className="text-[11px] font-medium text-amber-800">Unresolved</p>
          <p className="mt-1 text-xl font-bold tabular-nums text-amber-900">{history.unresolved_count}</p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-3.5">
          <p className="text-[11px] font-medium text-slate-500">Superseded</p>
          <p className="mt-1 text-xl font-bold tabular-nums text-slate-900">{history.superseded_count}</p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-3.5">
          <p className="text-[11px] font-medium text-slate-500">Reverted</p>
          <p className="mt-1 text-xl font-bold tabular-nums text-slate-900">{history.reverted_count}</p>
        </div>
      </div>

      {history.warnings.length > 0 && (
        <div className="space-y-1.5 rounded-xl border border-amber-200 bg-amber-50 p-4 text-xs text-amber-900">
          {history.warnings.map((w, idx) => (
            <p key={idx} className="flex items-start gap-2">
              <AlertTriangle className="mt-0.5 size-3.5 shrink-0 text-amber-600" aria-hidden />
              <span>{w}</span>
            </p>
          ))}
        </div>
      )}

      {/* Sub-view switcher */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="inline-flex gap-1 rounded-xl border border-slate-200 bg-white p-1" role="group">
          <button
            type="button"
            aria-pressed={subView === 'timeline'}
            onClick={() => setSubView('timeline')}
            className="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold text-slate-600 hover:bg-slate-100 aria-pressed:bg-teal-50 aria-pressed:text-teal-900"
          >
            <History className="size-3.5" aria-hidden />
            Chronological Timeline
          </button>
          <button
            type="button"
            aria-pressed={subView === 'effective'}
            onClick={() => setSubView('effective')}
            className="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold text-slate-600 hover:bg-slate-100 aria-pressed:bg-teal-50 aria-pressed:text-teal-900"
          >
            <Layers className="size-3.5" aria-hidden />
            Consolidated Effective View ({history.consolidated_requirements.length})
          </button>
        </div>

        {subView === 'effective' && (
          <select
            aria-label="Filter effective requirements by status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700"
          >
            <option value="ALL">All statuses</option>
            <option value="CONFLICT">CONFLICT</option>
            <option value="UNRESOLVED">UNRESOLVED</option>
            <option value="EFFECTIVE">EFFECTIVE</option>
            <option value="REVERTED">REVERTED</option>
            <option value="REPEATED">REPEATED</option>
            <option value="UNCHANGED">UNCHANGED</option>
          </select>
        )}
      </div>

      {subView === 'timeline' ? (
        <ol className="space-y-4">
          {history.versions.map((ver) => {
            const changes = entriesByVersion.get(ver.version_id) ?? []
            return (
              <li key={ver.version_id} className="rounded-xl border border-slate-200 bg-white p-5">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="inline-flex items-center gap-1.5 rounded-md bg-slate-100 px-2.5 py-0.5 text-xs font-semibold text-slate-900">
                    {ver.doc_role === 'original' ? (
                      <FileStack className="size-3.5 text-teal-700" aria-hidden />
                    ) : (
                      <GitBranch className="size-3.5 text-teal-700" aria-hidden />
                    )}
                    {ver.version_label}
                  </span>
                  <span className="text-sm font-semibold text-slate-900">{ver.filename}</span>
                  <span className="rounded-full border border-slate-200 bg-slate-50 px-2 py-0.5 text-[11px] font-medium text-slate-600">
                    {ver.processing_status}
                  </span>
                  {ver.has_supersession_language && (
                    <span className="rounded-full border border-teal-200 bg-teal-50 px-2 py-0.5 text-[11px] font-semibold text-teal-900">
                      Supersedes {ver.supersedes_label || 'prior amendment'}
                    </span>
                  )}
                  <span className="ml-auto inline-flex items-center gap-1 text-xs text-slate-500">
                    <Clock className="size-3.5" aria-hidden />
                    {ver.amendment_date ? (
                      <>Amendment date: <strong className="text-slate-700">{ver.amendment_date}</strong></>
                    ) : ver.doc_role === 'amendment' ? (
                      <span className="font-medium text-amber-800">Amendment date missing</span>
                    ) : (
                      <>Uploaded {formatTimestamp(ver.upload_date)}</>
                    )}
                  </span>
                </div>

                <div className="mt-2 flex flex-wrap gap-3 text-[11px] text-slate-500">
                  <span>Version ID: <code className="font-mono">{ver.version_id}</code></span>
                  {ver.previous_version_id && (
                    <span>Previous: <code className="font-mono">{ver.previous_version_id}</code></span>
                  )}
                  <span>Uploaded: {formatTimestamp(ver.upload_date)}</span>
                  {ver.sha256 && <span>SHA-256: <code className="font-mono">{ver.sha256.slice(0, 12)}…</code></span>}
                </div>

                {changes.length > 0 && (
                  <ul className="mt-4 space-y-2 border-t border-slate-100 pt-3">
                    {changes.map((c) => (
                      <li key={c.clause_version_id} className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className={`rounded-md border px-2 py-0.5 font-semibold ${LINEAGE_STYLE[c.lineage_status]}`}>
                            {c.lineage_status}
                          </span>
                          <span className="font-semibold text-slate-900">{c.clause_id}</span>
                          {c.needs_human_review && (
                            <span className="font-medium text-amber-800">· Review required</span>
                          )}
                        </div>
                        {(c.previous_value || c.new_value) && (
                          <p className="mt-1.5 text-slate-700">
                            <span className="text-slate-500">Previous:</span>{' '}
                            <span className="font-medium text-slate-800">{c.previous_value || '—'}</span>
                            <span className="mx-2 text-slate-400">→</span>
                            <span className="text-slate-500">Revised:</span>{' '}
                            <span className="font-semibold text-teal-950">{c.new_value || '—'}</span>
                          </p>
                        )}
                        {!c.previous_value && !c.new_value && c.delta_summary && (
                          <p className="mt-1.5 text-slate-700">{c.delta_summary}</p>
                        )}
                        {c.conflict_reason && (
                          <p className="mt-1.5 flex items-start gap-1.5 text-amber-900">
                            <AlertTriangle className="mt-0.5 size-3.5 shrink-0 text-amber-600" aria-hidden />
                            <span>{c.conflict_reason}</span>
                          </p>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
              </li>
            )
          })}
        </ol>
      ) : (
        <div className="space-y-3">
          {filteredReqs.map((req) => (
            <article key={req.clause_id} className="rounded-xl border border-slate-200 bg-white p-4 text-xs">
              <div className="flex flex-wrap items-center gap-2">
                <span className={`rounded-md border px-2 py-0.5 font-semibold ${LINEAGE_STYLE[req.status]}`}>
                  {req.status}
                </span>
                <h3 className="text-sm font-semibold text-slate-900">{req.clause_id}</h3>
                {req.title && <span className="text-slate-500">— {req.title}</span>}
                <span className="ml-auto inline-flex items-center gap-1 rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-700">
                  {req.status === 'REVERTED' ? (
                    <RotateCcw className="size-3" aria-hidden />
                  ) : req.status === 'CONFLICT' || req.needs_human_review ? (
                    <AlertTriangle className="size-3 text-amber-600" aria-hidden />
                  ) : (
                    <CheckCircle2 className="size-3 text-emerald-600" aria-hidden />
                  )}
                  Active: {req.effective_version_label}
                </span>
              </div>

              {(req.effective_value || req.previous_value) && (
                <p className="mt-2 text-slate-700">
                  {req.previous_value && (
                    <>
                      <span className="text-slate-500">Previous:</span>{' '}
                      <del className="text-slate-500">{req.previous_value}</del>
                      <span className="mx-2 text-slate-400">→</span>
                    </>
                  )}
                  <span className="text-slate-500">Effective:</span>{' '}
                  <strong className="text-teal-950">{req.effective_value || 'See text'}</strong>
                </p>
              )}

              <p className="mt-2 leading-relaxed text-slate-700">{req.effective_text}</p>

              {req.conflict_reason && (
                <p className="mt-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-amber-900">
                  {req.conflict_reason}
                </p>
              )}

              {req.history.length > 0 && (
                <details className="mt-2.5">
                  <summary className="cursor-pointer font-medium text-teal-700">
                    Clause change history ({req.history.length} entr{req.history.length === 1 ? 'y' : 'ies'})
                  </summary>
                  <ol className="mt-2 space-y-1.5 border-l-2 border-slate-200 pl-3">
                    {req.history.map((h) => (
                      <li key={h.clause_version_id} className="text-slate-600">
                        <strong className="text-slate-800">{h.version_label}</strong>{' '}
                        {h.amendment_date ? `(${h.amendment_date})` : '(undated)'} —{' '}
                        <span className="font-semibold">{h.lineage_status}</span>
                        {h.new_value ? `: ${h.previous_value || 'original'} → ${h.new_value}` : `: ${h.delta_summary}`}
                      </li>
                    ))}
                  </ol>
                </details>
              )}
            </article>
          ))}
          {filteredReqs.length === 0 && (
            <p className="rounded-xl border border-slate-200 bg-white px-6 py-10 text-center text-sm text-slate-600">
              No clauses match the selected status filter.
            </p>
          )}
        </div>
      )}
    </div>
  )
}
