import {
  ArrowLeft,
  ArrowRight,
  Check,
  CircleAlert,
  CircleCheck,
  CirclePlay,
  FileText,
  LoaderCircle,
  ShieldCheck,
} from 'lucide-react'
import { useState } from 'react'
import { formatBytes } from '../lib/display'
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

export interface TenderMetadataInput {
  tenderName: string
  tenderId: string
  department: string
  referenceNo: string
}

interface UploadScreenProps {
  progress: Progress | null
  liveStats?: LiveExtractionStats | null
  error: FriendlyError | null
  offline: boolean
  onCompare: (tender: File, corrigendum: File, meta?: TenderMetadataInput) => void
  onTrySample: () => void
}

const ANALYSIS_STAGES = [
  { id: 1, label: 'Document Processing', phase: 'reading' as const },
  { id: 2, label: 'Text & Table Extraction', phase: 'reading' as const },
  { id: 3, label: 'Clause Identification', phase: 'reading' as const },
  { id: 4, label: 'Clause Matching (BM25 + Hybrid)', phase: 'comparing' as const },
  { id: 5, label: 'Semantic Amendment Detection', phase: 'comparing' as const },
  { id: 6, label: 'Bid Risk Impact Assessment', phase: 'comparing' as const },
  { id: 7, label: 'Evidence & Page Verification', phase: 'comparing' as const },
  { id: 8, label: 'Report & Graph Generation', phase: 'comparing' as const },
]

function AnalysisProgressPanel({
  progress,
  liveStats,
}: {
  progress: Progress
  liveStats?: LiveExtractionStats | null
}) {
  const percent = liveStats?.uploadPercent ?? 0
  const readingDone = progress === 'comparing'

  return (
    <div role="status" aria-live="polite" className="td-card-lg space-y-5 p-6 sm:p-8">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b-2 border-black pb-4">
        <div>
          <span className="td-tag-pink">
            <LoaderCircle className="size-3.5 animate-spin" aria-hidden />
            Analysis In Progress
          </span>
          <h2 className="display-title mt-3 !text-2xl">
            {progress === 'reading' ? 'Extracting Original Tender' : 'Detecting Amendment Impact'}
          </h2>
        </div>
        <span className="border-2 border-black bg-[#ffe14d] px-3 py-1.5 font-mono text-sm font-bold text-black shadow-[3px_3px_0_#0a0a0a]">
          UPLOAD {percent}%
        </span>
      </div>

      {/* Upload Bar */}
      <div>
        <div className="mb-1.5 flex items-center justify-between font-mono text-[11px] font-bold text-black uppercase">
          <span>{percent < 100 ? 'Uploading PDF payload…' : 'Backend pipeline running'}</span>
          <span>{percent}%</span>
        </div>
        <div className="h-4 w-full border-2 border-black bg-[#f6f6f4]">
          <div
            className="h-full border-r-2 border-black bg-[#ff5ca8] transition-all duration-200"
            style={{ width: `${Math.max(4, percent)}%` }}
          />
        </div>
      </div>

      {/* Honest 8-Stage Pipeline Tracker */}
      <ol className="grid gap-2.5 sm:grid-cols-2">
        {ANALYSIS_STAGES.map((st) => {
          const isCompleted = readingDone && st.phase === 'reading'
          const isActive = st.phase === progress
          return (
            <li
              key={st.id}
              className={`flex items-center gap-3 border-2 border-black px-3 py-2.5 text-xs font-bold ${
                isCompleted
                  ? 'bg-[#2ee6a6] text-black'
                  : isActive
                    ? 'bg-[#fff0f7] text-black shadow-[2px_2px_0_#0a0a0a]'
                    : 'bg-[#f6f6f4] text-slate-500'
              }`}
            >
              <span className="flex size-6 shrink-0 items-center justify-center border-[1.5px] border-black bg-white font-mono text-[10px]">
                {isCompleted ? (
                  <Check className="size-3.5 text-black" aria-hidden />
                ) : isActive ? (
                  <LoaderCircle className="size-3.5 animate-spin text-[#ff5ca8]" aria-hidden />
                ) : (
                  st.id
                )}
              </span>
              <span className="min-w-0 flex-1 truncate uppercase">{st.label}</span>
              <span className="shrink-0 font-mono text-[9px] uppercase">
                {isCompleted ? 'Done' : isActive ? 'Running' : 'Pending'}
              </span>
            </li>
          )
        })}
      </ol>

      {liveStats && liveStats.pagesProcessed !== undefined && (
        <div className="flex flex-wrap gap-3 border-2 border-black bg-[#ffe14d] px-4 py-2.5 font-mono text-xs font-bold text-black">
          <span>Pages: {liveStats.pagesProcessed}</span>
          {liveStats.clausesExtracted !== undefined && <span>· Clauses: {liveStats.clausesExtracted}</span>}
          {liveStats.ocrStatus && <span>· OCR: {liveStats.ocrStatus.replace('_', ' ')}</span>}
          {liveStats.warningCount !== undefined && liveStats.warningCount > 0 && (
            <span className="text-[#881337]">· Warnings: {liveStats.warningCount}</span>
          )}
        </div>
      )}

      <p className="font-mono text-[11px] text-slate-600">
        Note: Backend stages within each phase complete together once the server returns verified results.
      </p>
    </div>
  )
}

export function UploadScreen({
  progress,
  liveStats,
  error,
  offline,
  onCompare,
  onTrySample,
}: UploadScreenProps) {
  const [step, setStep] = useState<1 | 2 | 3>(2) // Default on Upload step so first-time users can immediately drag & drop
  const [tenderName, setTenderName] = useState('')
  const [tenderId, setTenderId] = useState('')
  const [department, setDepartment] = useState('')
  const [referenceNo, setReferenceNo] = useState('')
  const [tender, setTender] = useState<File | null>(null)
  const [corrigendum, setCorrigendum] = useState<File | null>(null)

  const busy = progress !== null
  const ready = tender !== null && corrigendum !== null

  const meta: TenderMetadataInput = {
    tenderName: tenderName.trim(),
    tenderId: tenderId.trim(),
    department: department.trim(),
    referenceNo: referenceNo.trim(),
  }

  return (
    <main className="mx-auto w-full max-w-6xl space-y-6 px-4 pt-8 pb-16 sm:px-6">
      {/* Header Banner */}
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <span className="td-tag-yellow">Multi-Step Workflow</span>
          <h1 className="display-title mt-3">New Tender Analysis</h1>
          <p className="td-accent-left mt-2 max-w-2xl pl-3 text-sm font-medium text-slate-700">
            Upload an original tender PDF and its corrigendum to extract clauses, detect semantic changes, score bid
            risks, and build an evidence-grounded compliance checklist.
          </p>
        </div>
        {!busy && (
          <button
            type="button"
            disabled={offline}
            onClick={onTrySample}
            className="td-btn-yellow inline-flex items-center gap-2 px-4 py-2.5 text-xs uppercase disabled:opacity-50"
          >
            <CirclePlay className="size-4" aria-hidden />
            Try Sample PDFs
          </button>
        )}
      </div>

      {/* Live Error Banner */}
      {error && (
        <div role="alert" className="td-card flex items-start gap-3 bg-[#ffe5ea] p-4 text-sm text-black">
          <CircleAlert className="mt-0.5 size-5 shrink-0 text-[#e11d48]" aria-hidden />
          <div>
            <p className="font-bold uppercase">{error.title}</p>
            {error.detail && <p className="mt-0.5 text-slate-800">{error.detail}</p>}
          </div>
        </div>
      )}

      {offline && !busy && (
        <div role="alert" className="td-card bg-[#fff8cc] p-4 text-xs font-bold text-black">
          Backend API appears offline. Start FastAPI on port 8000 (`uvicorn api:app --port 8000`) to run analyses.
        </div>
      )}

      {busy ? (
        <AnalysisProgressPanel progress={progress} liveStats={liveStats} />
      ) : (
        <>
          {/* 3-Step Indicator */}
          <div className="grid grid-cols-3 gap-3" role="tablist" aria-label="Upload steps">
            {[
              { n: 1 as const, label: 'Tender Info', sub: 'Optional metadata' },
              { n: 2 as const, label: 'Upload PDFs', sub: 'Original & corrigendum' },
              { n: 3 as const, label: 'Review & Run', sub: 'Verify & launch AI' },
            ].map((s) => {
              const active = step === s.n
              const done = s.n === 2 && ready
              return (
                <button
                  key={s.n}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  onClick={() => setStep(s.n)}
                  className={`flex items-center gap-3 border-2 border-black p-3 text-left transition-all ${
                    active
                      ? 'bg-[#ff5ca8] text-black shadow-[4px_4px_0_#0a0a0a]'
                      : done
                        ? 'bg-[#d9fcef] text-black'
                        : 'bg-white text-black hover:bg-[#fff8cc]'
                  }`}
                >
                  <span className="flex size-7 shrink-0 items-center justify-center border-2 border-black bg-white font-mono text-xs font-bold">
                    {done && !active ? <CircleCheck className="size-4 text-black" aria-hidden /> : s.n}
                  </span>
                  <span className="min-w-0">
                    <span className="block truncate text-xs font-bold uppercase">{s.label}</span>
                    <span className="hidden truncate font-mono text-[10px] text-slate-700 sm:block">{s.sub}</span>
                  </span>
                </button>
              )
            })}
          </div>

          {/* Step Content */}
          <div className="td-card-lg p-6 sm:p-8">
            {step === 1 && (
              <div className="space-y-5">
                <div>
                  <h2 className="font-display text-xl text-black uppercase">1. Tender Information</h2>
                  <p className="mt-1 text-xs text-slate-600">
                    Optional workspace labels saved in your browser alongside the backend tender ID.
                  </p>
                </div>
                <div className="grid gap-4 sm:grid-cols-2">
                  <label className="block text-xs">
                    <span className="mb-1.5 block font-mono font-bold text-black uppercase">Tender Name</span>
                    <input
                      type="text"
                      placeholder="e.g. RRECL 100 MW Solar BESS"
                      value={tenderName}
                      onChange={(e) => setTenderName(e.target.value)}
                      className="w-full border-2 border-black bg-white px-3 py-2.5 text-sm font-medium text-black focus:bg-[#fff0f7]"
                    />
                  </label>
                  <label className="block text-xs">
                    <span className="mb-1.5 block font-mono font-bold text-black uppercase">Tender ID (optional)</span>
                    <input
                      type="text"
                      placeholder="Auto-generated by backend if blank"
                      value={tenderId}
                      onChange={(e) => setTenderId(e.target.value)}
                      className="w-full border-2 border-black bg-white px-3 py-2.5 text-sm font-medium text-black focus:bg-[#fff0f7]"
                    />
                  </label>
                  <label className="block text-xs">
                    <span className="mb-1.5 block font-mono font-bold text-black uppercase">Department / Organization</span>
                    <input
                      type="text"
                      placeholder="e.g. RRECL / PWD / NHAI"
                      value={department}
                      onChange={(e) => setDepartment(e.target.value)}
                      className="w-full border-2 border-black bg-white px-3 py-2.5 text-sm font-medium text-black focus:bg-[#fff0f7]"
                    />
                  </label>
                  <label className="block text-xs">
                    <span className="mb-1.5 block font-mono font-bold text-black uppercase">Reference Number</span>
                    <input
                      type="text"
                      placeholder="e.g. RRECL/BESS/2026/TN-014"
                      value={referenceNo}
                      onChange={(e) => setReferenceNo(e.target.value)}
                      className="w-full border-2 border-black bg-white px-3 py-2.5 text-sm font-medium text-black focus:bg-[#fff0f7]"
                    />
                  </label>
                </div>
                <div className="flex justify-end border-t-2 border-black/15 pt-4">
                  <button
                    type="button"
                    onClick={() => setStep(2)}
                    className="td-btn-primary inline-flex items-center gap-2 px-5 py-2.5 text-xs uppercase"
                  >
                    Next: Upload PDFs
                    <ArrowRight className="size-4" aria-hidden />
                  </button>
                </div>
              </div>
            )}

            {step === 2 && (
              <div className="space-y-6">
                <div>
                  <h2 className="font-display text-xl text-black uppercase">2. Upload Tender Documents</h2>
                  <p className="mt-1 text-xs text-slate-600">
                    Provide the original tender PDF and its corrigendum/amendment PDF. Additional corrigenda can be
                    appended later from inside the tender workspace.
                  </p>
                </div>

                <div className="grid gap-5 md:grid-cols-2">
                  <FileDrop
                    title="Original Tender PDF"
                    subtitle="Full NIT / RFP / RfS base document"
                    file={tender}
                    onChange={setTender}
                  />
                  <FileDrop
                    amendment
                    title="Amendment / Corrigendum PDF"
                    subtitle="Corrigendum 1, addendum, or revision notice"
                    file={corrigendum}
                    onChange={setCorrigendum}
                  />
                </div>

                <div className="flex flex-wrap items-center justify-between gap-3 border-t-2 border-black/15 pt-4">
                  <button
                    type="button"
                    onClick={() => setStep(1)}
                    className="td-btn-outline inline-flex items-center gap-1.5 px-4 py-2 text-xs uppercase"
                  >
                    <ArrowLeft className="size-3.5" aria-hidden />
                    Metadata
                  </button>
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      disabled={!ready || offline}
                      onClick={() => setStep(3)}
                      className="td-btn-outline inline-flex items-center gap-1.5 px-4 py-2.5 text-xs uppercase disabled:opacity-50"
                    >
                      Review Summary
                    </button>
                    <button
                      type="button"
                      disabled={!ready || offline}
                      onClick={() => {
                        if (tender && corrigendum) onCompare(tender, corrigendum, meta)
                      }}
                      className="td-btn-primary inline-flex items-center gap-2 px-5 py-2.5 text-xs uppercase"
                    >
                      Start Analysis
                      <ArrowRight className="size-4" aria-hidden />
                    </button>
                  </div>
                </div>
              </div>
            )}

            {step === 3 && (
              <div className="space-y-5">
                <div>
                  <h2 className="font-display text-xl text-black uppercase">3. Review &amp; Start Analysis</h2>
                  <p className="mt-1 text-xs text-slate-600">
                    Confirm the selected documents before launching the extraction and semantic comparison pipeline.
                  </p>
                </div>

                <div className="grid gap-4 md:grid-cols-2">
                  <div className="border-2 border-black bg-[#f6f6f4] p-4">
                    <p className="font-mono text-[10px] font-bold text-slate-600 uppercase">Original Tender</p>
                    {tender ? (
                      <div className="mt-2 flex items-center gap-3">
                        <FileText className="size-5 text-black" aria-hidden />
                        <div className="min-w-0">
                          <p className="truncate text-sm font-bold text-black">{tender.name}</p>
                          <p className="font-mono text-xs text-slate-600">{formatBytes(tender.size)}</p>
                        </div>
                      </div>
                    ) : (
                      <p className="mt-2 text-xs font-bold text-[#881337]">Missing — go back to Step 2</p>
                    )}
                  </div>
                  <div className="border-2 border-black bg-[#f6f6f4] p-4">
                    <p className="font-mono text-[10px] font-bold text-slate-600 uppercase">Corrigendum</p>
                    {corrigendum ? (
                      <div className="mt-2 flex items-center gap-3">
                        <FileText className="size-5 text-black" aria-hidden />
                        <div className="min-w-0">
                          <p className="truncate text-sm font-bold text-black">{corrigendum.name}</p>
                          <p className="font-mono text-xs text-slate-600">{formatBytes(corrigendum.size)}</p>
                        </div>
                      </div>
                    ) : (
                      <p className="mt-2 text-xs font-bold text-[#881337]">Missing — go back to Step 2</p>
                    )}
                  </div>
                </div>

                {(meta.tenderName || meta.department || meta.referenceNo) && (
                  <div className="flex flex-wrap gap-2 border-2 border-black bg-[#fff8cc] px-4 py-2.5 text-xs font-medium text-black">
                    {meta.tenderName && <span><strong>Name:</strong> {meta.tenderName}</span>}
                    {meta.department && <span>· <strong>Org:</strong> {meta.department}</span>}
                    {meta.referenceNo && <span>· <strong>Ref:</strong> {meta.referenceNo}</span>}
                  </div>
                )}

                <div className="flex items-start gap-2.5 border-2 border-black bg-[#d9fcef] p-3 text-xs text-black">
                  <ShieldCheck className="mt-0.5 size-4 shrink-0" aria-hidden />
                  <span>
                    All extracted checklist items start as <strong>PENDING</strong>. AI findings are advisory and always
                    require named human verification before final bid submission.
                  </span>
                </div>

                <div className="flex flex-wrap items-center justify-between gap-3 border-t-2 border-black/15 pt-4">
                  <button
                    type="button"
                    onClick={() => setStep(2)}
                    className="td-btn-outline inline-flex items-center gap-1.5 px-4 py-2 text-xs uppercase"
                  >
                    <ArrowLeft className="size-3.5" aria-hidden />
                    Back to Upload
                  </button>
                  <button
                    type="button"
                    disabled={!ready || offline}
                    onClick={() => {
                      if (tender && corrigendum) onCompare(tender, corrigendum, meta)
                    }}
                    className="td-btn-primary inline-flex items-center gap-2 px-6 py-3 text-sm uppercase"
                  >
                    Start AI Analysis
                    <ArrowRight className="size-4" aria-hidden />
                  </button>
                </div>
              </div>
            )}
          </div>
        </>
      )}
    </main>
  )
}
