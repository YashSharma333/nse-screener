import { Component, type ErrorInfo, type ReactNode } from 'react'
import { Button } from '@/components/ui/button'

interface Props {
  /** The boundary clears itself when this changes (the current path). */
  resetKey: string
  children: ReactNode
}
interface State {
  failed: boolean
  key: string
}

/** Catches a render-time error in the page so the header and navigation stay usable. */
export class ErrorBoundary extends Component<Props, State> {
  state: State = { failed: false, key: this.props.resetKey }

  static getDerivedStateFromError(): Partial<State> {
    return { failed: true }
  }

  static getDerivedStateFromProps(props: Props, state: State): Partial<State> | null {
    return props.resetKey === state.key ? null : { failed: false, key: props.resetKey }
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error('Page crashed', error, info.componentStack)
  }

  render() {
    if (!this.state.failed) return this.props.children
    return (
      <div role="alert" className="grid justify-items-start gap-3">
        <p>Something went wrong on this page.</p>
        <Button
          onClick={() => {
            window.location.reload()
          }}
        >
          Reload
        </Button>
      </div>
    )
  }
}
