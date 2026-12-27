import type {
  AmendmentAnalysisResponse,
  AuditEventRecord,
  BidRiskSummary,
  ChecklistItem,
  ChecklistStateResponse,
  ChecklistStatus,
  ConsolidatedRequirement,
  DependencyGraphResponse,
  EvaluationReport,
  ExecutiveReportResponse,
  PlatformDashboardSummary,
  TenderIngestResponse,
  TenderSummaryItem,
  TenderVersionHistoryResponse,
} from './types'

const BASE = '/api'
export const isDemo = import.meta.env.VITE_DEMO === 'true'

export class ApiError extends Error {
  status: number

  constructor(message: string, status: number) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

function readDetail(body: unknown): string | null {
  if (!body || typeof body !== 'object' || !('detail' in body)) return null
  const { detail } = body as { detail: unknown }
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    return detail
      .map((d) => (d && typeof d === 'object' && 'msg' in d ? String(d.msg) : ''))
      .filter(Boolean)
      .join('; ')
  }
  return null
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(`${BASE}${path}`, init)
  } catch {
    throw new ApiError('The checking service could not be reached.', 0)
  }

  if (!response.ok) {
    const body: unknown = await response.json().catch(() => null)
    const detail = readDetail(body)
    // The dev proxy answers with an empty 5xx when the backend is down.
    throw new ApiError(
      detail ?? (response.status >= 500 ? 'The checking service is not responding.' : `Request failed (${response.status}).`),
      response.status,
    )
  }

  return (await response.json()) as T
}

function pdfForm(file: File): FormData {
  const form = new FormData()
  form.append('file', file, file.name)
  return form
}

export interface HealthInfo {
  status: string
  ocr?: Record<string, boolean>
}

export async function getHealthInfo(signal?: AbortSignal): Promise<HealthInfo> {
  const response = await fetch(isDemo ? `${BASE}/compare` : `${BASE}/health`, { signal, cache: 'no-store' })
  if (!response.ok) throw new ApiError('Health check failed.', response.status)
  return (await response.json()) as HealthInfo
}

export async function checkHealth(signal?: AbortSignal): Promise<boolean> {
  try {
    const body = await getHealthInfo(signal)
    return body.status === 'ok'
  } catch {
    return false
  }
}

function uploadWithProgress<T>(
  path: string,
  form: FormData,
  onUploadProgress?: (percent: number) => void,
): Promise<T> {
  if (!onUploadProgress) {
    return request<T>(path, { method: 'POST', body: form })
  }

  return new Promise<T>((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('POST', `${BASE}${path}`)

    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable && event.total > 0) {
        onUploadProgress(Math.min(100, Math.round((event.loaded / event.total) * 100)))
      }
    }

    xhr.onerror = () => {
      reject(new ApiError('The checking service could not be reached.', 0))
    }

    xhr.onload = () => {
      let body: unknown = null
      try {
        body = JSON.parse(xhr.responseText)
      } catch {
        body = null
      }
      if (xhr.status >= 200 && xhr.status < 300) {
        resolve(body as T)
        return
      }
      const detail = readDetail(body)
      reject(
        new ApiError(
          detail ??
            (xhr.status >= 500
              ? 'The checking service is not responding.'
              : `Request failed (${xhr.status}).`),
          xhr.status,
        ),
      )
    }

    xhr.send(form)
  })
}

export function ingestTender(
  file: File,
  onUploadProgress?: (percent: number) => void,
): Promise<TenderIngestResponse> {
  return uploadWithProgress('/tender/ingest', pdfForm(file), onUploadProgress)
}

export function analyzeAmendment(
  tenderId: string,
  file: File,
  onUploadProgress?: (percent: number) => void,
): Promise<AmendmentAnalysisResponse> {
  return uploadWithProgress(
    `/amendment/analyze/${encodeURIComponent(tenderId)}?use_dense_model=true`,
    pdfForm(file),
    onUploadProgress,
  )
}

export function getChecklist(tenderId: string, signal?: AbortSignal): Promise<ChecklistStateResponse> {
  return request(`/checklist/${encodeURIComponent(tenderId)}`, { signal })
}

export function saveChecklist(tenderId: string, items: ChecklistItem[]): Promise<ChecklistItem[]> {
  return request(`/checklist/${encodeURIComponent(tenderId)}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(items),
  })
}

export function getReport(tenderId: string, signal?: AbortSignal): Promise<ExecutiveReportResponse> {
  return request(`/report/${encodeURIComponent(tenderId)}`, { signal })
}

export function getBidRisk(
  tenderId: string,
  filters?: { category?: string; level?: string },
  signal?: AbortSignal,
): Promise<BidRiskSummary> {
  const params = new URLSearchParams()
  if (filters?.category) params.set('category', filters.category)
  if (filters?.level) params.set('level', filters.level)
  const qs = params.toString()
  return request(`/risk/${encodeURIComponent(tenderId)}${qs ? `?${qs}` : ''}`, { signal })
}

export function getTenderVersions(
  tenderId: string,
  signal?: AbortSignal,
): Promise<TenderVersionHistoryResponse> {
  return request(`/tenders/${encodeURIComponent(tenderId)}/versions`, { signal })
}

export function getEffectiveRequirements(
  tenderId: string,
  status?: string,
  signal?: AbortSignal,
): Promise<ConsolidatedRequirement[]> {
  const qs = status ? `?status=${encodeURIComponent(status)}` : ''
  return request(`/tenders/${encodeURIComponent(tenderId)}/effective${qs}`, { signal })
}

export function getDependencyGraph(
  tenderId: string,
  rebuild = false,
  signal?: AbortSignal,
): Promise<DependencyGraphResponse> {
  const qs = rebuild ? '?rebuild=true' : ''
  return request(`/tenders/${encodeURIComponent(tenderId)}/graph${qs}`, { signal })
}

export function reviewChecklistItem(
  tenderId: string,
  itemId: string,
  payload: { status: ChecklistStatus; reviewer_name: string; reviewer_note?: string },
): Promise<ChecklistItem> {
  return request(`/checklist/${encodeURIComponent(tenderId)}/items/${encodeURIComponent(itemId)}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
}

export function getAuditEvents(
  tenderId: string,
  signal?: AbortSignal,
): Promise<AuditEventRecord[]> {
  return request(`/audit/${encodeURIComponent(tenderId)}`, { signal })
}

export function getLatestEvaluation(signal?: AbortSignal): Promise<EvaluationReport> {
  return request('/eval/latest', { signal })
}

export function getDashboardSummary(signal?: AbortSignal): Promise<PlatformDashboardSummary> {
  return request('/dashboard/summary', { signal })
}

export function listTenders(signal?: AbortSignal): Promise<TenderSummaryItem[]> {
  return request('/tenders', { signal })
}

export function deleteTender(tenderId: string): Promise<{ deleted: boolean; tender_id: string }> {
  return request(`/tenders/${encodeURIComponent(tenderId)}`, { method: 'DELETE' })
}

export async function downloadCompliancePdf(tenderId: string): Promise<Blob> {
  let response: Response
  try {
    response = await fetch(`${BASE}/report/${encodeURIComponent(tenderId)}/pdf`, {
      cache: 'no-store',
    })
  } catch {
    throw new ApiError('The reporting service could not be reached.', 0)
  }
  if (!response.ok) {
    const body: unknown = await response.json().catch(() => null)
    const detail = readDetail(body)
    throw new ApiError(detail ?? `Failed to generate PDF report (${response.status}).`, response.status)
  }
  return response.blob()
}

export function compareFiles<T>(
  tender: File,
  amendment: File,
  onUploadProgress?: (percent: number) => void,
): Promise<T> {
  const body = new FormData()
  body.append('tender', tender)
  body.append('amendment', amendment)
  return uploadWithProgress<T>('/compare', body, onUploadProgress)
}
