import {
  BarChart3,
  FilePlus2,
  FolderKanban,
  GitCompareArrows,
  LayoutDashboard,
} from 'lucide-react'
import type { HealthState } from '../useApiHealth'

export type AppRoute = 'dashboard' | 'workspace' | 'upload' | 'tender' | 'eval'

const HEALTH = {
  checking: { dot: 'bg-slate-300', label: 'Connecting' },
  online: { dot: 'bg-emerald-500', label: 'Online' },
  offline: { dot: 'bg-red-500', label: 'Offline' },
} satisfies Record<HealthState, { dot: string; label: string }>

export function TopBar({
  health,
  route,
  hasActiveTender,
  isDemo,
  onNavigate,
}: {
  health: HealthState
  route: AppRoute
  hasActiveTender: boolean
  isDemo: boolean
  onNavigate: (next: AppRoute) => void
}) {
  const { dot, label } = HEALTH[health]
  const navItems: { key: AppRoute; label: string; Icon: typeof LayoutDashboard; show: boolean }[] = [
    { key: 'dashboard', label: 'Dashboard', Icon: LayoutDashboard, show: !isDemo },
    { key: 'workspace', label: 'Workspaces', Icon: FolderKanban, show: !isDemo },
    { key: 'upload', label: 'New Analysis', Icon: FilePlus2, show: true },
    { key: 'eval', label: 'Evaluation', Icon: BarChart3, show: !isDemo },
  ]

  return (
    <header className="sticky top-0 z-20 border-b border-slate-200 bg-white/95 backdrop-blur">
      <div className="mx-auto flex h-16 max-w-[90rem] items-center gap-3 px-4 sm:px-6">
        <button
          type="button"
          onClick={() => onNavigate(isDemo ? (hasActiveTender ? 'tender' : 'upload') : 'dashboard')}
          className="inline-flex shrink-0 items-center gap-2.5 rounded-lg focus-visible:outline-2 focus-visible:outline-teal-600"
        >
          <span className="flex size-9 items-center justify-center rounded-lg bg-lime-300 text-black">
            <GitCompareArrows className="size-5" aria-hidden />
          </span>
          <span className="text-left leading-tight">
            <span className="block text-base font-bold tracking-tight text-slate-900">Redline</span>
            <span className="hidden text-[10px] font-medium tracking-wider text-slate-500 uppercase sm:block">
              Tender Intelligence
            </span>
          </span>
        </button>

        <nav className="ml-2 flex items-center gap-1 overflow-x-auto" aria-label="Primary navigation">
          {navItems
            .filter((item) => item.show)
            .map(({ key, label: navLabel, Icon }) => {
              const active = route === key
              return (
                <button
                  key={key}
                  type="button"
                  onClick={() => onNavigate(key)}
                  aria-current={active ? 'page' : undefined}
                  className={`inline-flex shrink-0 items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-semibold transition-colors sm:px-3 sm:text-sm ${
                    active
                      ? 'bg-teal-50 text-teal-900 ring-1 ring-inset ring-teal-200'
                      : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900'
                  }`}
                >
                  <Icon className="size-4" aria-hidden />
                  <span className="max-sm:hidden">{navLabel}</span>
                </button>
              )
            })}
          {hasActiveTender && route !== 'tender' && (
            <button
              type="button"
              onClick={() => onNavigate('tender')}
              className="inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 sm:text-sm"
            >
              Active Tender
            </button>
          )}
        </nav>

        <div className="ml-auto flex shrink-0 items-center gap-2 sm:gap-3">
          <span
            className="inline-flex items-center gap-2 py-1 text-xs font-medium text-slate-600"
            title={health === 'offline' ? 'The checking service is not reachable' : undefined}
          >
            <span className={`size-2 rounded-full ring-4 ring-slate-100 ${dot}`} aria-hidden />
            <span className="max-md:sr-only">{label}</span>
          </span>
        </div>
      </div>
    </header>
  )
}
