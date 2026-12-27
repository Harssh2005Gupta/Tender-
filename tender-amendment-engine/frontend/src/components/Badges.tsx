import {
  Bot,
  CircleAlert,
  CircleCheck,
  CircleDashed,
  CircleX,
  Clock,
  Info,
  Minus,
  PencilLine,
  Plus,
  UserCheck,
} from 'lucide-react'
import type { ChangeType, ChecklistItem, ChecklistStatus, VerificationSource } from '../types'
import { CHANGE_LABEL, STATUS_LABEL } from '../lib/display'

const CHANGE_ICON = { MODIFIED: PencilLine, ADDED: Plus, DELETED: Minus, CLARIFIED: Info } satisfies Record<
  ChangeType,
  unknown
>

export function ChangeBadge({ type }: { type: ChangeType }) {
  const Icon = CHANGE_ICON[type]
  return (
    <span className="inline-flex items-center gap-1.5 rounded-md border border-slate-200 bg-slate-50 px-2 py-0.5 text-xs font-semibold text-slate-700">
      <Icon className="size-3.5 text-slate-500" aria-hidden />
      {CHANGE_LABEL[type]}
    </span>
  )
}

const STATUS_STYLE: Record<ChecklistStatus, { className: string; Icon: typeof CircleCheck }> = {
  NEEDS_REREVIEW: { className: 'bg-amber-50 text-amber-800 ring-amber-200', Icon: CircleAlert },
  NEEDS_CLARIFICATION: { className: 'bg-amber-50 text-amber-800 ring-amber-200', Icon: CircleAlert },
  IN_REVIEW: { className: 'bg-teal-50 text-teal-900 ring-teal-200', Icon: Clock },
  PENDING: { className: 'bg-slate-50 text-slate-600 ring-slate-200', Icon: CircleDashed },
  REJECTED: { className: 'bg-red-50 text-red-800 ring-red-200', Icon: CircleX },
  VERIFIED: { className: 'bg-emerald-50 text-emerald-700 ring-emerald-200', Icon: CircleCheck },
}

export function StatusPill({ item, size = 'md' }: { item: ChecklistItem; size?: 'sm' | 'md' }) {
  const status: ChecklistStatus =
    item.needs_human_review && item.status === 'VERIFIED' ? 'NEEDS_CLARIFICATION' : item.status
  const { className, Icon } = STATUS_STYLE[status]
  return (
    <span
      className={`inline-flex shrink-0 items-center gap-1 rounded-full font-medium ring-1 ring-inset ${className} ${
        size === 'sm' ? 'px-2 py-0.5 text-[11px]' : 'px-2.5 py-0.5 text-xs'
      }`}
    >
      <Icon className={size === 'sm' ? 'size-3' : 'size-3.5'} aria-hidden />
      {STATUS_LABEL[status]}
    </span>
  )
}

export function ProvenanceBadge({ source }: { source?: VerificationSource }) {
  const isHuman = source === 'HUMAN_VERIFIED'
  return (
    <span
      className={`inline-flex shrink-0 items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium ring-1 ring-inset ${
        isHuman
          ? 'bg-emerald-50 text-emerald-800 ring-emerald-200'
          : 'bg-slate-100 text-slate-700 ring-slate-200'
      }`}
    >
      {isHuman ? <UserCheck className="size-3" aria-hidden /> : <Bot className="size-3" aria-hidden />}
      {isHuman ? 'Human-verified' : 'AI-generated'}
    </span>
  )
}
