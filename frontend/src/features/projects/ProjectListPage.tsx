import React, { useEffect, useState, useCallback } from 'react'
import { useNavigate } from 'react-router-dom'
import { Plus, LogOut, RefreshCw } from 'lucide-react'
import * as Toast from '@radix-ui/react-toast'
import { projectsApi, authApi, clearToken } from '@/lib/api'
import { cn } from '@/lib/cn'
import type { ProjectRead } from '@/types/api'
import ProjectCard from './ProjectCard'

// ── Toast helpers ─────────────────────────────────────────────────────────────

interface ToastMessage {
  id: number
  title: string
  description?: string
  variant: 'success' | 'error' | 'info'
}

let toastId = 0

// ── Component ─────────────────────────────────────────────────────────────────

export default function ProjectListPage() {
  const navigate = useNavigate()

  const [projects, setProjects] = useState<ProjectRead[]>([])
  const [loading, setLoading] = useState(true)
  const [creating, setCreating] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [toasts, setToasts] = useState<ToastMessage[]>([])

  function addToast(
    title: string,
    variant: ToastMessage['variant'] = 'info',
    description?: string,
  ) {
    const id = ++toastId
    setToasts((prev) => [...prev, { id, title, description, variant }])
  }

  function removeToast(id: number) {
    setToasts((prev) => prev.filter((t) => t.id !== id))
  }

  const loadProjects = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const data = await projectsApi.list()
      setProjects(data)
    } catch {
      setError('無法載入專案列表，請重新整理後再試。')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadProjects()
  }, [loadProjects])

  async function handleCreateProject() {
    setCreating(true)
    try {
      const project = await projectsApi.create({ name: '未命名專案' })
      navigate(`/editor/${project.id}`)
    } catch {
      addToast('建立專案失敗，請重試。', 'error')
    } finally {
      setCreating(false)
    }
  }

  async function handleDeleteProject(id: string) {
    try {
      await projectsApi.delete(id)
      setProjects((prev) => prev.filter((p) => p.id !== id))
      addToast('專案已刪除', 'success')
    } catch {
      addToast('刪除失敗，請重試。', 'error')
    }
  }

  async function handleDuplicateProject(id: string) {
    try {
      const duplicated = await projectsApi.duplicate(id)
      setProjects((prev) => [duplicated, ...prev])
      addToast('已複製專案', 'success')
    } catch {
      addToast('複製失敗，請重試。', 'error')
    }
  }

  async function handleLogout() {
    try {
      await authApi.logout()
    } catch {
      // ignore
    } finally {
      clearToken()
      navigate('/login')
    }
  }

  return (
    <div className="min-h-screen bg-background">
      {/* Header */}
      <header className="sticky top-0 z-10 border-b border-border bg-surface/90 backdrop-blur-sm">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-6">
          {/* Logo */}
          <div className="flex items-center gap-2.5">
            <span className="text-2xl">🏠</span>
            <span className="text-lg font-bold tracking-tight text-text">Homebody</span>
          </div>

          {/* Actions */}
          <div className="flex items-center gap-3">
            <button
              onClick={handleCreateProject}
              disabled={creating}
              className={cn(
                'flex items-center gap-2 rounded-lg bg-primary px-4 py-2 text-sm font-semibold text-white',
                'transition-all hover:bg-primary-700 active:scale-95',
                'disabled:cursor-not-allowed disabled:opacity-60',
              )}
            >
              {creating ? (
                <div className="h-4 w-4 animate-spin rounded-full border-2 border-white border-t-transparent" />
              ) : (
                <Plus size={16} />
              )}
              新增專案
            </button>

            <button
              onClick={handleLogout}
              className="flex items-center gap-1.5 rounded-lg px-3 py-2 text-sm text-text-muted transition-colors hover:bg-gray-100 hover:text-text"
            >
              <LogOut size={15} />
              登出
            </button>
          </div>
        </div>
      </header>

      {/* Main content */}
      <main className="mx-auto max-w-6xl px-6 py-8">
        {/* Page title */}
        <div className="mb-6 flex items-center justify-between">
          <div>
            <h1 className="text-2xl font-bold text-text">我的專案</h1>
            {!loading && !error && (
              <p className="mt-0.5 text-sm text-text-muted">
                共 {projects.length} 個專案
              </p>
            )}
          </div>

          {!loading && (
            <button
              onClick={loadProjects}
              className="flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm text-text-muted transition-colors hover:bg-gray-100 hover:text-text"
            >
              <RefreshCw size={14} />
              重新整理
            </button>
          )}
        </div>

        {/* Loading skeleton */}
        {loading && (
          <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
            {Array.from({ length: 8 }).map((_, i) => (
              <div key={i} className="overflow-hidden rounded-2xl bg-surface shadow-card">
                <div className="h-44 animate-pulse bg-gray-100" />
                <div className="p-4 space-y-2">
                  <div className="h-4 w-3/4 animate-pulse rounded bg-gray-100" />
                  <div className="h-3 w-1/2 animate-pulse rounded bg-gray-100" />
                </div>
              </div>
            ))}
          </div>
        )}

        {/* Error state */}
        {!loading && error && (
          <div className="flex flex-col items-center gap-4 py-20 text-center">
            <div className="text-4xl">⚠️</div>
            <p className="text-sm text-text-muted">{error}</p>
            <button
              onClick={loadProjects}
              className="rounded-lg bg-primary px-4 py-2 text-sm font-medium text-white hover:bg-primary-700"
            >
              重試
            </button>
          </div>
        )}

        {/* Empty state */}
        {!loading && !error && projects.length === 0 && (
          <div className="flex flex-col items-center gap-5 py-24 text-center">
            <div className="flex h-24 w-24 items-center justify-center rounded-3xl bg-primary-50">
              <span className="text-5xl">🏠</span>
            </div>
            <div>
              <h2 className="text-xl font-semibold text-text">還沒有任何專案</h2>
              <p className="mt-2 text-sm text-text-muted">
                點擊「新增專案」開始設計你的第一個居家空間
              </p>
            </div>
            <button
              onClick={handleCreateProject}
              disabled={creating}
              className={cn(
                'flex items-center gap-2 rounded-xl bg-primary px-6 py-3 text-sm font-semibold text-white shadow-md',
                'transition-all hover:bg-primary-700 hover:shadow-lg active:scale-95',
                'disabled:cursor-not-allowed disabled:opacity-60',
              )}
            >
              {creating ? (
                <div className="h-4 w-4 animate-spin rounded-full border-2 border-white border-t-transparent" />
              ) : (
                <Plus size={18} />
              )}
              新增第一個專案
            </button>
          </div>
        )}

        {/* Projects grid */}
        {!loading && !error && projects.length > 0 && (
          <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
            {projects.map((project) => (
              <ProjectCard
                key={project.id}
                project={project}
                onDelete={handleDeleteProject}
                onDuplicate={handleDuplicateProject}
              />
            ))}
          </div>
        )}
      </main>

      {/* Toast notifications */}
      {toasts.map((toast) => (
        <Toast.Root
          key={toast.id}
          open
          onOpenChange={(open) => !open && removeToast(toast.id)}
          className={cn(
            'flex items-start gap-3 rounded-xl border p-4 shadow-panel animate-slide-up',
            'bg-surface',
            toast.variant === 'error' && 'border-red-200 bg-red-50',
            toast.variant === 'success' && 'border-green-200 bg-green-50',
            toast.variant === 'info' && 'border-border bg-surface',
          )}
        >
          <div className="flex-1">
            <Toast.Title
              className={cn(
                'text-sm font-semibold',
                toast.variant === 'error' && 'text-red-700',
                toast.variant === 'success' && 'text-green-700',
                toast.variant === 'info' && 'text-text',
              )}
            >
              {toast.title}
            </Toast.Title>
            {toast.description && (
              <Toast.Description className="mt-0.5 text-xs text-text-muted">
                {toast.description}
              </Toast.Description>
            )}
          </div>
          <Toast.Close className="shrink-0 text-text-muted hover:text-text">
            <span className="sr-only">關閉</span>
            <svg width="14" height="14" viewBox="0 0 14 14" fill="none">
              <path d="M1 1l12 12M13 1L1 13" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
            </svg>
          </Toast.Close>
        </Toast.Root>
      ))}
    </div>
  )
}
