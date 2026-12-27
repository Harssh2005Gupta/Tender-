import { ArrowRight, CircleAlert, CircleCheck, CirclePlay, LoaderCircle } from 'lucide-react'
import { useState } from 'react'
import { FileDrop } from './FileDrop'

export type Progress = 'reading' | 'comparing'
export interface FriendlyError {
  title: string
  detail?: string
}

export interface LiveExtractionStats {
  uploadPercent: number
  pagesProcessed?: number
  clausesExtracted?: number
  ocrStatus?: string
  warningCount?: number
}

interface UploadScreenProps {
  progress: Progress | null
  liveStats?: LiveExtractionStats | null
  error: FriendlyError | null
  offline: boolean
  onCompare: (tender: File, corrigendum: File) => void
  onTrySample: () => void
}

const STEPS: { key: Progress; label: string }[] = [
  { key: 'reading', label: 'Reading tender pages, tables & OCR' },
  { key: 'comparing', label: 'Analyzing corrigendum & checking clauses' },
]

function ProgressPanel({ progress, liveStats }: { progress: Progress; liveStats?: LiveExtractionStats | null }) {
  const current = STEPS.findIndex((s) => s.key === progress)
  const percent = liveStats?.uploadPercent ?? 0
  return (
    <div role="status" aria-live="polite" className="space-y-3">
      <div>
        <div className="mb-1 flex items-center justify-between text-xs text-slate-600">
          <span>{percent < 100 ? 'Uploading PDF' : 'Processing document'}</span>
          <span className="tabular-nums font-medium">{percent}%</span>
        </div>
        <div className="h-2 w-full overflow-hidden rounded-full bg-slate-200">
          <div
            className="h-full rounded-full bg-teal-600 transition-all duration-200"
            style={{ width: `${Math.max(4, percent)}%` }}
          />
        </div>
      </div>

      {STEPS.map((step, index) => {
        const done = index < current
        const active = index === current
        return (
          <div key={step.key} className="flex items-center gap-3 text-sm">
            {done ? (
              <CircleCheck className="size-5 text-emerald-600" aria-hidden />
            ) : active ? (
              <LoaderCircle className="size-5 animate-spin text-teal-600" aria-hidden />
            ) : (
              <span className="size-5 rounded-full border-2 border-slate-200" aria-hidden />
            )}
            <span className={active ? 'font-medium text-slate-900' : done ? 'text-slate-600' : 'text-slate-400'}>
              {step.label}
            </span>
          </div>
        )
      })}

      {liveStats && liveStats.pagesProcessed !== undefined && (
        <div className="flex flex-wrap gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-700">
          <span>
            <strong className="text-slate-900">{liveStats.pagesProcessed}</strong> pages processed
          </span>
          {liveStats.clausesExtracted !== undefined && (
            <span>
              · <strong className="text-slate-900">{liveStats.clausesExtracted}</strong> clauses extracted
            </span>
          )}
          {liveStats.ocrStatus && (
            <span>
              · OCR: <strong className="text-slate-900">{liveStats.ocrStatus.replace('_', ' ')}</strong>
            </span>
          )}
          {liveStats.warningCount !== undefined && liveStats.warningCount > 0 && (
            <span className="text-amber-800">
              · <strong>{liveStats.warningCount}</strong> warning{liveStats.warningCount === 1 ? '' : 's'}
            </span>
          )}
        </div>
      )}

      <p className="pt-1 text-xs text-slate-500">This usually takes under a minute. Please keep this page open.</p>
    </div>
  )
}

export function UploadScreen({ progress, liveStats, error, offline, onCompare, onTrySample }: UploadScreenProps) {
  const [tender, setTender] = useState<File | null>(null)
  const [corrigendum, setCorrigendum] = useState<File | null>(null)
  const busy = progress !== null
  const ready = tender !== null && corrigendum !== null

  return (
    <main className="landing mx-auto grid w-full max-w-7xl items-center gap-10 px-5 py-12 sm:px-9 lg:grid-cols-[1.08fr_1fr] lg:gap-16 lg:py-20">
      <div className="landing-intro">
        <h1>
          See what
          <br className="hidden sm:block" /> changed<span>.</span>
        </h1>
        <p className="mt-5 max-w-sm text-base leading-relaxed text-slate-600 sm:text-lg">
          Compare a tender and its corrigendum. See the revised terms and review what affects your bid.
        </p>
        <figure className="revision-preview mt-9" aria-label="Example of a tender clause change">
          <figcaption className="flex items-center justify-between gap-2">
            <span>Clause 4.1</span>
            <span>Sample tender</span>
          </figcaption>
          <p>Earnest money deposit</p>
          <div className="preview-value">
            <del>₹5 crore</del>
            <ArrowRight size={16} aria-hidden />
            <mark>₹8 crore</mark>
          </div>
        </figure>
      </div>

      <section className="workspace upload-panel relative overflow-hidden rounded-2xl bg-white p-5 sm:p-7">
        {busy && <div className="scan-line" aria-hidden />}
        <h2 className="mb-5 text-xl font-semibold">Compare documents</h2>
        <div className="grid gap-4">
          <FileDrop
            title="Original tender"

            file={tender}
            disabled={busy}
            onChange={setTender}
          />
          <FileDrop
            amendment
            title="Corrigendum"

            file={corrigendum}
            disabled={busy}
            onChange={setCorrigendum}
          />
        </div>

        <div className="mt-5 sm:mt-7">
          {error && !busy && (
            <div role="alert" className="mb-5 flex gap-3 rounded-lg border border-red-200 bg-red-50 p-3.5">
              <CircleAlert className="mt-0.5 size-4 shrink-0 text-red-600" aria-hidden />
              <div className="min-w-0 text-sm">
                <p className="font-medium text-red-800">{error.title}</p>
                {error.detail && <p className="mt-0.5 break-words text-red-700">{error.detail}</p>}
              </div>
            </div>
          )}

          {offline && !busy && !error && (
            <p className="mb-5 rounded-lg border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-sm text-amber-800">
              The checking service isn’t reachable right now. Comparisons will work once it’s back online.
            </p>
          )}

          {busy ? (
            <ProgressPanel progress={progress} liveStats={liveStats} />
          ) : (
            <button
              type="button"
              disabled={!ready || offline}
              onClick={() => tender && corrigendum && onCompare(tender, corrigendum)}
              className="primary flex min-h-13 w-full items-center justify-center gap-3 rounded-xl text-[15px] font-semibold"
            >
              Compare documents
              <ArrowRight className="size-4" aria-hidden />
            </button>
          )}
        </div>
        {!busy && (
          <div className="mt-4 flex flex-wrap items-center justify-center gap-x-2 border-t border-slate-200 pt-3 text-sm text-slate-600">
            <button
              type="button"
              disabled={offline}
              onClick={onTrySample}
              className="inline-flex items-center gap-1.5 rounded-md py-2 font-semibold text-teal-800 hover:underline underline-offset-4 disabled:opacity-50"
            >
              <CirclePlay className="size-4" aria-hidden />
              Try the sample tender
            </button>
          </div>
        )}
      </section>
    </main>
  )
}
