import { Component, type ErrorInfo, type ReactNode } from 'react';

import { ErrorState } from '@/components/common/ErrorState';

interface Props {
  children: ReactNode;
  onReset?: () => void;
}

interface State {
  hasError: boolean;
}

/**
 * Catches render errors in a subtree so a single broken view never whites out
 * the whole application. Error details are logged, not shown, to avoid leaking
 * internals to the student.
 */
export class ErrorBoundary extends Component<Props, State> {
  state: State = { hasError: false };

  static getDerivedStateFromError(): State {
    return { hasError: true };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error('Unhandled render error', error, info.componentStack);
  }

  private handleReset = () => {
    this.setState({ hasError: false });
    this.props.onReset?.();
  };

  render() {
    if (this.state.hasError) {
      return (
        <div className="mx-auto max-w-xl p-6">
          <ErrorState
            title="This view ran into a problem"
            message="Reloading the section usually fixes it. If it keeps happening, sign out and back in."
            onRetry={this.handleReset}
            retryLabel="Reload section"
          />
        </div>
      );
    }
    return this.props.children;
  }
}
