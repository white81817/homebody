import React, { useEffect, useState } from 'react'
import { useParams, Link } from 'react-router-dom'
import { projectsApi } from '@/lib/api'
import type { ProjectDetail } from '@/types/api'

export default function SharedViewerPage() {
  const { shareToken } = useParams<{ shareToken: string }>()
  const [project, setProject] = useState<ProjectDetail | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!shareToken) return
    projectsApi
      .getShared(shareToken)
      .then((data) => {
        setProject(data)
        setLoading(false)
      })
      .catch(() => {
        setError('無法載入此分享連結，請確認連結是否有效。')
        setLoading(false)
      })
  }, [shareToken])

  if (loading) {
    return (
      <div className="flex h-screen items-center justify-center bg-background">
        <div className="flex flex-col items-center gap-3">
          <div className="h-8 w-8 animate-spin rounded-full border-2 border-primary border-t-transparent" />
          <p className="text-sm text-text-muted">載入分享專案…</p>
        </div>
      </div>
    )
  }

  if (error || !project) {
    return (
      <div className="flex h-screen flex-col items-center justify-center gap-4 bg-background px-4 text-center">
        <div className="text-4xl">🔍</div>
        <h1 className="text-xl font-semibold text-text">找不到此分享連結</h1>
        <p className="text-sm text-text-muted">{error ?? '發生未知錯誤'}</p>
        <Link
          to="/"
          className="mt-2 rounded-lg bg-primary px-4 py-2 text-sm font-medium text-white hover:bg-primary-700"
        >
          回到首頁
        </Link>
      </div>
    )
  }

  return (
    <div className="flex h-screen flex-col bg-background">
      {/* Header */}
      <header className="flex h-14 shrink-0 items-center gap-4 border-b border-border bg-surface px-6 shadow-sm">
        <span className="text-xl">🏠</span>
        <span className="font-semibold text-text">Homebody</span>
        <span className="ml-2 text-text-muted">·</span>
        <span className="text-sm font-medium text-text">{project.name}</span>
        <span className="ml-auto rounded-full bg-primary-50 px-3 py-1 text-xs font-medium text-primary-700">
          唯讀瀏覽
        </span>
      </header>

      {/* Viewer */}
      <main className="flex flex-1 items-center justify-center overflow-hidden">
        <div className="text-center">
          <div className="mx-auto mb-4 flex h-16 w-16 items-center justify-center rounded-2xl bg-primary-100 text-3xl">
            🏠
          </div>
          <h2 className="mb-2 text-lg font-semibold text-text">{project.name}</h2>
          <p className="text-sm text-text-muted">3D 瀏覽器即將推出</p>
        </div>
      </main>
    </div>
  )
}
