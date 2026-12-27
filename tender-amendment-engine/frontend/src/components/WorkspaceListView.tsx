import { useEffect, useMemo, useState } from 'react'
import { ArrowRight, FilePlus2, FolderKanban, LoaderCircle, Search, Trash2 } from 'lucide-react'
import { deleteTender, isDemo, listTenders } from '../api'
import type { TenderSummaryItem } from '../types'
import { RISK_LEVEL_STYLE, formatTimestamp } from '../lib/display'

export function WorkspaceListView({
  onNewTender,
  onOpenTender,
}: {
  onNewTender: () => void
  onOpenTender: (tenderId: string, filename: string) => void
}) {
  const [tenders, setTenders] = useState<TenderSummaryItem[]>([])
  const [loading, setLoading] = useState(!isDemo)
  const [error, setError] = useState<string | null>(null)
  const [query, setQuery] = useState('')
  const [deletingId, setDeletingId] = useState<string | null>(null)

  useEffect(() => {
    if (isDemo) return
    const controller = new AbortController()
    listTenders(controller.signal)
      .then((rows) => {
        if (!controller.signal.aborted) setTenders(rows)
      })
      .catch((err) => {
        if (!controller.signal.aborted) {
          setError(err instanceof Error ? err.message : 'Unable to load tender workspaces.')
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false)
      })
    return () => controller.abort()
  }, [])

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    if (!q) return tenders
    return tenders.filter(
      (t) =>
        t.filename.toLowerCase().includes(q) ||
        t.tender_id.toLowerCase().includes(q) ||
        t.overall_risk_level.toLowerCase().includes(q),
    )
  }, [tenders, query])

  async function handleDelete(tenderId: string, filename: string) {
    if (!window.confirm(`Delete tender workspace "${filename}" and all associated corrigenda, risks, and audit events?`)) {
      return
    }
    setDeletingId(tenderId)
    setError(null)
    try {
      await deleteTender(tenderId)
      setTenders((prev) => prev.filter((t) => t.tender_id !== tenderId))
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to delete tender workspace.')
    } finally {
      setDeletingId(null)
    }
  }

  return (
    <main className="mx-auto w-full max-w-6xl space-y-6 px-4 pt-8 pb-16 sm:px-6">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="display-title">Tender Workspaces</h1>
          <p className="mt-1 text-sm text-slate-600">
            Create, open, and manage tender projects and their associated corrigenda.
          </p>
        </div>
        <button
          type="button"
          onClick={onNewTender}
          className="primary inline-flex items-center gap-2 rounded-lg px-4 py-2 text-sm font-semibold"
        >
          <FilePlus2 className="size-4" aria-hidden />
          New Tender
        </button>
      </header>

      {isDemo ? (
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-600">
          Persistent multi-tender workspaces require the FastAPI SQLite backend.
        </div>
      ) : loading ? (
        <div className="flex items-center justify-center gap-2 rounded-xl border border-slate-200 bg-white py-16 text-sm text-slate-500">
          <LoaderCircle className="size-5 animate-spin text-teal-600" aria-hidden />
          Loading workspaces…
        </div>
      ) : (
        <>
          <div className="relative max-w-md">
            <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-slate-400" aria-hidden />
            <input
              type="search"
              placeholder="Search by filename, tender ID, or risk level…"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              className="w-full rounded-lg border border-slate-200 bg-white py-2 pr-3 pl-9 text-sm text-slate-900"
            />
          </div>

          {error && (
            <p role="alert" className="rounded-lg border border-red-200 bg-red-50 px-4 py-2.5 text-sm text-red-800">
              {error}
            </p>
          )}

          {filtered.length === 0 ? (
            <div className="rounded-xl border border-dashed border-slate-200 bg-white px-6 py-12 text-center text-sm text-slate-600">
              <FolderKanban className="mx-auto size-8 text-slate-400" aria-hidden />
              <p className="mt-3 font-medium text-slate-800">
                {tenders.length === 0 ? 'No tender workspaces yet.' : 'No workspaces match your search.'}
              </p>
            </div>
          ) : (
            <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-200 bg-slate-50 text-slate-600">
                    <th className="px-4 py-3 font-semibold">Tender Document</th>
                    <th className="px-4 py-3 font-semibold">Status</th>
                    <th className="px-4 py-3 font-semibold">Clauses</th>
                    <th className="px-4 py-3 font-semibold">Corrigenda</th>
                    <th className="px-4 py-3 font-semibold">Risk</th>
                    <th className="px-4 py-3 font-semibold">Pending Reviews</th>
                    <th className="px-4 py-3 font-semibold">Created</th>
                    <th className="px-4 py-3 text-right font-semibold">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {filtered.map((t) => (
                    <tr key={t.tender_id} className="hover:bg-slate-50/70">
                      <td className="px-4 py-3">
                        <p className="font-semibold text-slate-900">{t.filename}</p>
                        <p className="font-mono text-[11px] text-slate-500">{t.tender_id}</p>
                      </td>
                      <td className="px-4 py-3">
                        <span className="rounded-full border border-slate-200 bg-slate-50 px-2 py-0.5 text-[11px] font-medium text-slate-700">
                          {t.processing_status}
                        </span>
                      </td>
                      <td className="px-4 py-3 tabular-nums text-slate-800">{t.clause_count}</td>
                      <td className="px-4 py-3 tabular-nums text-slate-800">{t.corrigenda_count}</td>
                      <td className="px-4 py-3">
                        <span
                          className={`rounded-full border px-2 py-0.5 text-[11px] font-semibold ${RISK_LEVEL_STYLE[t.overall_risk_level]}`}
                        >
                          {t.overall_risk_level} ({t.overall_risk_score})
                        </span>
                      </td>
                      <td className="px-4 py-3 tabular-nums text-slate-800">{t.pending_reviews_count}</td>
                      <td className="px-4 py-3 whitespace-nowrap text-slate-500">{formatTimestamp(t.created_at)}</td>
                      <td className="px-4 py-3 text-right whitespace-nowrap">
                        <button
                          type="button"
                          onClick={() => onOpenTender(t.tender_id, t.filename)}
                          className="inline-flex items-center gap-1 rounded-lg border border-teal-200 bg-teal-50 px-2.5 py-1.5 font-semibold text-teal-900 hover:bg-teal-100"
                        >
                          Open
                          <ArrowRight className="size-3.5" aria-hidden />
                        </button>
                        <button
                          type="button"
                          disabled={deletingId === t.tender_id}
                          onClick={() => void handleDelete(t.tender_id, t.filename)}
                          aria-label={`Delete ${t.filename}`}
                          className="ml-2 inline-flex items-center rounded-lg p-1.5 text-slate-500 hover:bg-red-50 hover:text-red-700 disabled:opacity-50"
                        >
                          <Trash2 className="size-4" aria-hidden />
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </main>
  )
}
