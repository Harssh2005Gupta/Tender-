import { Check, FilePenLine, FileText, X } from 'lucide-react'
import { useId, useState, type DragEvent } from 'react'
import { formatBytes } from '../lib/display'

interface FileDropProps {
  amendment?: boolean
  title: string
  subtitle?: string
  file: File | null
  disabled?: boolean
  onChange: (file: File | null) => void
}

function isPdf(file: File) {
  return file.type === 'application/pdf' || file.name.toLowerCase().endsWith('.pdf')
}

export function FileDrop({ amendment, title, subtitle, file, disabled, onChange }: FileDropProps) {
  const inputId = useId()
  const [dragging, setDragging] = useState(false)
  const [error, setError] = useState<string | null>(null)

  function accept(candidate: File | undefined) {
    if (!candidate) return
    if (!isPdf(candidate)) {
      setError('Please choose a valid PDF file.')
      return
    }
    setError(null)
    onChange(candidate)
  }

  function handleDrop(event: DragEvent<HTMLLabelElement>) {
    event.preventDefault()
    setDragging(false)
    if (!disabled) accept(event.dataTransfer.files[0])
  }

  return (
    <div className="min-w-0">
      <div className="mb-2 flex items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-bold tracking-wide text-black uppercase">{title}</h3>
          {subtitle && <p className="text-xs text-slate-600">{subtitle}</p>}
        </div>
        {file ? (
          <span className="inline-flex items-center gap-1 border-2 border-black bg-[#2ee6a6] px-2 py-0.5 font-mono text-[10px] font-bold text-black uppercase">
            <Check className="size-3.5" aria-hidden /> Ready
          </span>
        ) : (
          <span className="border-2 border-black bg-white px-2 py-0.5 font-mono text-[10px] font-bold text-black uppercase">
            PDF
          </span>
        )}
      </div>

      <input
        id={inputId}
        type="file"
        accept="application/pdf,.pdf"
        className="peer sr-only"
        aria-label={file ? `Replace ${title}` : `Upload ${title}`}
        disabled={disabled}
        onChange={(event) => {
          accept(event.target.files?.[0])
          event.target.value = ''
        }}
      />

      {file ? (
        <div className="drop-area relative flex items-center gap-3 border-2 border-black bg-[#d9fcef] py-3 pr-14 pl-4 shadow-[3px_3px_0_#0a0a0a] peer-focus-visible:ring-2 peer-focus-visible:ring-[#ff5ca8]">
          <span className="flex size-10 shrink-0 items-center justify-center border-2 border-black bg-white text-black">
            <FileText className="size-5" aria-hidden />
          </span>
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-bold text-black">{file.name}</p>
            <p className="font-mono text-xs text-slate-700">PDF · {formatBytes(file.size)}</p>
          </div>
          <label
            htmlFor={inputId}
            className={`border-2 border-black bg-white px-2.5 py-1.5 font-mono text-[11px] font-bold text-black uppercase hover:bg-[#ffe14d] ${
              disabled ? 'pointer-events-none opacity-50' : 'cursor-pointer'
            }`}
          >
            Replace
          </label>
          <button
            type="button"
            onClick={() => {
              setError(null)
              onChange(null)
            }}
            disabled={disabled}
            aria-label={`Remove ${file.name}`}
            className="absolute top-2.5 right-2.5 border-2 border-black bg-white p-1.5 text-black hover:bg-[#ffe5ea] disabled:opacity-50"
          >
            <X className="size-4" aria-hidden />
          </button>
        </div>
      ) : (
        <label
          htmlFor={inputId}
          onDragOver={(event) => {
            event.preventDefault()
            if (!disabled) setDragging(true)
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={handleDrop}
          className={`drop-area group flex items-center gap-4 border-2 border-dashed border-black px-4 py-5 transition-colors peer-focus-visible:ring-2 peer-focus-visible:ring-[#ff5ca8] ${
            dragging ? 'bg-[#ffe4f1] shadow-[4px_4px_0_#0a0a0a]' : 'bg-white hover:bg-[#fff8cc]'
          } ${disabled ? 'pointer-events-none opacity-60' : 'cursor-pointer'}`}
        >
          <span className="document-icon" aria-hidden>
            {amendment ? <FilePenLine size={20} /> : <FileText size={20} />}
          </span>
          <span className="text-sm font-medium text-slate-700">
            <span className="font-bold text-black underline decoration-[#ff5ca8] decoration-2 underline-offset-4">
              Choose a PDF file
            </span>{' '}
            or drag &amp; drop it here
          </span>
        </label>
      )}

      {error && (
        <p role="alert" className="mt-2 border-2 border-black bg-[#ffe5ea] px-2.5 py-1 text-xs font-bold text-[#881337]">
          {error}
        </p>
      )}
    </div>
  )
}
