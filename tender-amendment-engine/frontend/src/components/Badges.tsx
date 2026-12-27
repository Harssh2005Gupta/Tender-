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
    <span className="inline-flex items-center gap-1.5 border-2 border-black bg-white px-2 py-0.5 font-mono text-[11px] font-bold tracking-wide text-black uppercase shadow-[2px_2px_0_#0a0a0a]">
      <Icon className="size-3.5 text-black" aria-hidden />
      {CHANGE_LABEL[type]}
    </span>
  )
}

const STATUS_STYLE: Record<ChecklistStatus, { className: string; Icon: typeof CircleCheck }> = {
  NEEDS_REREVIEW: { className: 'bg-[#ffe14d] text-black border-black', Icon: CircleAlert },
  NEEDS_CLARIFICATION: { className: 'bg-[#ffe14d] text-black border-black', Icon: CircleAlert },
  IN_REVIEW: { className: 'bg-[#ffd6ea] text-black border-black', Icon: Clock },
  PENDING: { className: 'bg-white text-black border-black', Icon: CircleDashed },
  REJECTED: { className: 'bg-[#ff3b5c] text-white border-black', Icon: CircleX },
  VERIFIED: { className: 'bg-[#2ee6a6] text-black border-black', Icon: CircleCheck },
}

export function StatusPill({ item, size = 'md' }: { item: ChecklistItem; size?: 'sm' | 'md' }) {
  const status: ChecklistStatus =
    item.needs_human_review && item.status === 'VERIFIED' ? 'NEEDS_CLARIFICATION' : item.status
  const { className, Icon } = STATUS_STYLE[status]
  return (
    <span
      className={`inline-flex shrink-0 items-center gap-1 border-[1.5px] font-mono font-bold tracking-wide uppercase ${className} ${
        size === 'sm' ? 'px-1.5 py-0.5 text-[10px]' : 'px-2 py-0.5 text-[11px]'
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
      className={`inline-flex shrink-0 items-center gap-1 border-[1.5px] border-black px-2 py-0.5 font-mono text-[10px] font-bold tracking-wide uppercase ${
        isHuman ? 'bg-[#d9fcef] text-black' : 'bg-[#f6f6f4] text-black'
      }`}
    >
      {isHuman ? <UserCheck className="size-3" aria-hidden /> : <Bot className="size-3" aria-hidden />}
      {isHuman ? 'Human-verified' : 'AI-generated'}
    </span>
  )
}
