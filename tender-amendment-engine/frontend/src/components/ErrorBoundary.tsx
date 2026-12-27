import { Component, type ErrorInfo, type ReactNode } from 'react'
import { AlertTriangle, RotateCcw } from 'lucide-react'

interface Props {
  children: ReactNode
}

interface State {
  hasError: boolean
  message: string
}

export class ErrorBoundary extends Component<Props, State> {
  state: State = { hasError: false, message: '' }

  static getDerivedStateFromError(error: Error): State {
    return { hasError: true, message: error.message || 'An unexpected UI error occurred.' }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('ErrorBoundary caught error:', error, info)
  }

  render() {
    if (this.state.hasError) {
      return (
        <main className="mx-auto max-w-xl px-6 py-20">
          <div className="td-card-lg p-8 text-center">
            <div className="mx-auto flex size-14 items-center justify-center border-2 border-black bg-[#ff3b5c] text-white shadow-[3px_3px_0_#0a0a0a]">
              <AlertTriangle className="size-7" aria-hidden />
            </div>
            <h1 className="display-title mt-5 !text-2xl">Workspace Error</h1>
            <p className="mt-2 text-sm text-slate-700">{this.state.message}</p>
            <button
              type="button"
              onClick={() => {
                this.setState({ hasError: false, message: '' })
                window.location.reload()
              }}
              className="td-btn-primary mt-6 inline-flex items-center gap-2 px-5 py-2.5 text-sm uppercase"
            >
              <RotateCcw className="size-4" aria-hidden />
              Reload TenderDelta
            </button>
          </div>
        </main>
      )
    }
    return this.props.children
  }
}
