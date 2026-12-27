import {
  AlertTriangle,
  CheckCircle2,
  Columns2,
  FileSearch,
  Info,
  ScanText,
  Table2,
  XCircle,
} from 'lucide-react'
import type { DocumentExtractionQuality, ExtractedTable, OcrStatus, QualityStatus } from '../types'

const QUALITY_STYLE: Record<QualityStatus, string> = {
  GOOD: 'bg-emerald-50 text-emerald-800 ring-emerald-200',
  FAIR: 'bg-amber-50 text-amber-800 ring-amber-200',
  POOR: 'bg-red-50 text-red-800 ring-red-200',
  INCOMPLETE: 'bg-amber-50 text-amber-800 ring-amber-200',
}

const OCR_LABEL: Record<OcrStatus, string> = {
  not_needed: 'Not needed (digital text)',
  completed: 'OCR completed',
  partial: 'OCR partial',
  unavailable: 'OCR unavailable',
  failed: 'OCR failed',
}

function DocQualityCard({
  label,
  quality,
  tables,
}: {
  label: string
  quality: DocumentExtractionQuality
  tables?: ExtractedTable[]
}) {
  const warningCount = quality.warnings.filter((w) => w.severity !== 'info').length
  const categoryEntries = Object.entries(quality.table_categories)

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <FileSearch className="size-4 text-teal-700" aria-hidden />
          <h3 className="text-sm font-semibold text-slate-900">{label}</h3>
        </div>
        <span
          className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold ring-1 ring-inset ${QUALITY_STYLE[quality.status]}`}
        >
          {quality.status === 'GOOD' ? (
            <CheckCircle2 className="size-3.5" aria-hidden />
          ) : quality.status === 'POOR' ? (
            <XCircle className="size-3.5" aria-hidden />
          ) : (
            <AlertTriangle className="size-3.5" aria-hidden />
          )}
          {quality.status} · {quality.score}/100
        </span>
      </div>

      <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2 text-xs sm:grid-cols-4">
        <div>
          <dt className="text-slate-500">Pages processed</dt>
          <dd className="mt-0.5 font-semibold text-slate-900 tabular-nums">
            {quality.readable_pages}/{quality.total_pages} readable
          </dd>
        </div>
        <div>
          <dt className="text-slate-500">Clauses / items</dt>
          <dd className="mt-0.5 font-semibold text-slate-900 tabular-nums">
            {quality.clauses_extracted}
            {quality.multi_page_clauses > 0 && (
              <span className="ml-1 font-normal text-slate-500">({quality.multi_page_clauses} multi-page)</span>
            )}
          </dd>
        </div>
        <div>
          <dt className="inline-flex items-center gap-1 text-slate-500">
            <Table2 className="size-3" aria-hidden /> Tables
          </dt>
          <dd className="mt-0.5 font-semibold text-slate-900 tabular-nums">{quality.tables_extracted}</dd>
        </div>
        <div>
          <dt className="inline-flex items-center gap-1 text-slate-500">
            <ScanText className="size-3" aria-hidden /> OCR status
          </dt>
          <dd className="mt-0.5 font-semibold text-slate-900">
            {OCR_LABEL[quality.ocr_status]}
            {quality.ocr_engine && <span className="ml-1 font-normal text-slate-500">({quality.ocr_engine})</span>}
          </dd>
        </div>
      </dl>

      {(quality.multi_column_pages.length > 0 ||
        quality.headers_footers_removed > 0 ||
        quality.tender_id_detected ||
        categoryEntries.length > 0) && (
        <div className="mt-3 flex flex-wrap gap-1.5 text-[11px]">
          {quality.tender_id_detected && (
            <span className="rounded-md border border-slate-200 bg-slate-50 px-2 py-0.5 text-slate-700">
              Ref: {quality.tender_id_detected}
            </span>
          )}
          {quality.multi_column_pages.length > 0 && (
            <span className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-slate-50 px-2 py-0.5 text-slate-700">
              <Columns2 className="size-3" aria-hidden />
              Multi-column p.{quality.multi_column_pages.join(', ')}
            </span>
          )}
          {quality.headers_footers_removed > 0 && (
            <span className="rounded-md border border-slate-200 bg-slate-50 px-2 py-0.5 text-slate-700">
              {quality.headers_footers_removed} header/footer line{quality.headers_footers_removed === 1 ? '' : 's'} cleaned
            </span>
          )}
          {categoryEntries.map(([cat, count]) => (
            <span
              key={cat}
              className="rounded-md border border-teal-200 bg-teal-50 px-2 py-0.5 font-medium text-teal-900"
            >
              {cat.replace('_', ' ')}: {count}
            </span>
          ))}
        </div>
      )}

      {quality.unreadable_pages.length > 0 && (
        <p className="mt-3 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
          Unreadable page{quality.unreadable_pages.length === 1 ? '' : 's'}: {quality.unreadable_pages.join(', ')}.
          Verify those pages directly in the original PDF.
        </p>
      )}

      {quality.warnings.length > 0 && (
        <details className="mt-3">
          <summary className="cursor-pointer text-xs font-medium text-teal-700">
            Extraction notes & warnings ({warningCount} warning{warningCount === 1 ? '' : 's'}, {quality.warnings.length}{' '}
            total)
          </summary>
          <ul className="mt-2 space-y-1.5 text-xs">
            {quality.warnings.map((w, idx) => (
              <li key={`${w.code}-${w.page_number ?? 'doc'}-${idx}`} className="flex items-start gap-2 text-slate-700">
                {w.severity === 'error' ? (
                  <XCircle className="mt-0.5 size-3.5 shrink-0 text-red-600" aria-hidden />
                ) : w.severity === 'warning' ? (
                  <AlertTriangle className="mt-0.5 size-3.5 shrink-0 text-amber-600" aria-hidden />
                ) : (
                  <Info className="mt-0.5 size-3.5 shrink-0 text-slate-400" aria-hidden />
                )}
                <span>
                  {w.page_number ? <strong className="text-slate-900">p.{w.page_number}:</strong> : null} {w.message}
                </span>
              </li>
            ))}
          </ul>
        </details>
      )}

      {tables && tables.length > 0 && (
        <details className="mt-2">
          <summary className="cursor-pointer text-xs font-medium text-teal-700">
            Extracted tables ({tables.length})
          </summary>
          <div className="mt-2 space-y-2">
            {tables.slice(0, 6).map((tbl) => (
              <div key={tbl.table_id} className="overflow-x-auto rounded-lg border border-slate-200 bg-slate-50 p-2.5 text-xs">
                <div className="mb-1.5 flex items-center justify-between gap-2 text-slate-600">
                  <span className="font-semibold text-slate-800">
                    {tbl.category.replace('_', ' ')} table · p.{tbl.page_number}
                  </span>
                  <span>{tbl.rows.length} row{tbl.rows.length === 1 ? '' : 's'}</span>
                </div>
                <pre className="whitespace-pre-wrap font-mono text-[11px] leading-relaxed text-slate-700">
                  {tbl.markdown_text}
                </pre>
              </div>
            ))}
          </div>
        </details>
      )}
    </div>
  )
}

export function ExtractionSummary({
  tenderQuality,
  corrigendumQuality,
  tenderTables,
}: {
  tenderQuality?: DocumentExtractionQuality | null
  corrigendumQuality?: DocumentExtractionQuality | null
  tenderTables?: ExtractedTable[]
}) {
  if (!tenderQuality && !corrigendumQuality) return null

  return (
    <section aria-label="Document extraction quality" className="mb-6 grid gap-3 lg:grid-cols-2">
      {tenderQuality && (
        <DocQualityCard label="Original tender extraction" quality={tenderQuality} tables={tenderTables} />
      )}
      {corrigendumQuality && (
        <DocQualityCard label="Corrigendum extraction" quality={corrigendumQuality} />
      )}
    </section>
  )
}
