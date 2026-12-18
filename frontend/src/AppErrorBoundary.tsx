import { Component, useEffect, type ReactNode } from 'react'
import { useRouteError } from 'react-router-dom'
export function isStaleChunkError(error: unknown) {
  return /failed to fetch dynamically imported module|importing a module script failed|chunkloaderror|loading chunk/i.test(
    String(error instanceof Error ? error.name + ' ' + error.message : error),
  )
}
export function attemptChunkReload(storage?: Storage) {
  try {
    const store = storage ?? window.sessionStorage,
      key = 'homebody_chunk_reload_at',
      now = Date.now()
    const last = store.getItem(key)
    if (last && now - Number(last) < 30000) return false
    store.setItem(key, String(now))
    window.location.reload()
    return true
  } catch {
    return false
  }
}
function ErrorCard({ error }: { error: unknown }) {
  useEffect(() => {
    if (isStaleChunkError(error)) attemptChunkReload()
  }, [error])
  return (
    <main className="card load-error" role="alert">
      <h2>頁面剛剛有更新，或載入時發生暫時性錯誤</h2>
      <p>請重新整理頁面再試一次。若仍無法開啟，請回首頁重新選擇專案。</p>
      <button className="primary" onClick={() => window.location.reload()}>
        重新整理頁面
      </button>{' '}
      <a href="/">回首頁</a>
    </main>
  )
}
export function RouteErrorFallback() {
  return <ErrorCard error={useRouteError()} />
}
export class AppErrorBoundary extends Component<{ children: ReactNode }> {
  state: { error?: unknown } = {}
  static getDerivedStateFromError(error: unknown) {
    return { error }
  }
  render() {
    return 'error' in this.state ? <ErrorCard error={this.state.error} /> : this.props.children
  }
}
