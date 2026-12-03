import { Component, type ErrorInfo, type ReactNode } from "react";

/** Catches rendering errors of one page so the rest of the app (navigation, city switch) keeps working. */
export default class ErrorBoundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state: { error: Error | null } = { error: null };

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("page error", error, info.componentStack);
  }

  render() {
    if (!this.state.error) return this.props.children;
    // a new deployment renames the page bundles: an old tab then fails to load a page until it reloads
    const stale = /dynamically imported module|Loading chunk|Failed to fetch/i.test(this.state.error.message);
    return (
      <div className="grid min-h-full place-items-center p-8 text-center">
        <div className="max-w-md space-y-3">
          <div className="text-sm font-semibold text-white">{stale ? "A newer version of the app is available" : "This page could not be shown"}</div>
          <p className="text-xs text-slate-400">{stale ? "Reload to continue." : this.state.error.message}</p>
          <button
            onClick={() => window.location.reload()}
            className="rounded-lg bg-white/10 px-3 py-1.5 text-sm text-white hover:bg-white/15"
          >
            Reload
          </button>
        </div>
      </div>
    );
  }
}
