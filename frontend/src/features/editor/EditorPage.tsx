import React, {
  useEffect,
  useRef,
  useCallback,
  useState,
} from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import { projectsApi, catalogApi } from '@/lib/api'
import { useFloorPlanStore } from '@/store/floorplanStore'
import { useUIStore } from '@/store/uiStore'
import { useHistoryStore } from '@/store/historyStore'
import type { FloorPlan } from '@/types/floorplan'
import type { CatalogDimensions } from '../editor2d/layers/FurnitureFootprintLayer'

import TopBar from './TopBar'
import LeftPanel from './LeftPanel'
import RightPanel from './RightPanel'
import AIImportModal from './AIImportModal'
import Editor2D from '../editor2d/Editor2D'
import Editor3D from '../editor3d/Editor3D'

const AUTO_SAVE_INTERVAL = 30_000 // 30 seconds

export default function EditorPage() {
  const { projectId } = useParams<{ projectId: string }>()
  const navigate = useNavigate()

  const { plan, isDirty, loadPlan, markClean } = useFloorPlanStore()
  const { viewMode, setIsSaving, setLastSavedAt } = useUIStore()
  const { clear: clearHistory } = useHistoryStore()

  const [loadError, setLoadError] = useState<string | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  const [showShareModal, setShowShareModal] = useState(false)
  const [shareUrl, setShareUrl] = useState<string | null>(null)
  const [showAIModal, setShowAIModal] = useState(false)

  // Catalog cache: catalogId → {width, depth, name}
  const [catalogCache, setCatalogCache] = useState<Map<string, CatalogDimensions>>(new Map())

  // Track the server-side version for optimistic locking
  const versionRef = useRef(1)

  // ── Load project ────────────────────────────────────────────────────────────
  useEffect(() => {
    if (!projectId) {
      navigate('/projects')
      return
    }

    let cancelled = false
    setIsLoading(true)
    setLoadError(null)
    clearHistory()

    projectsApi
      .get(projectId)
      .then((detail) => {
        if (cancelled) return
        const fp = detail.floor_plan as FloorPlan
        loadPlan(fp)
        versionRef.current = detail.version

        // Pre-warm catalog cache for furniture already in the plan
        const ids = [...new Set(fp.furniture.map((f) => f.catalogId))]
        return Promise.all(ids.map((id) => catalogApi.getFurnitureItem(id)))
      })
      .then((items) => {
        if (cancelled || !items) return
        const map = new Map<string, CatalogDimensions>()
        for (const item of items) {
          map.set(item.id, { width: item.width_cm, depth: item.depth_cm, name: item.name, modelUrl: item.model_url ?? undefined })
        }
        setCatalogCache(map)
      })
      .catch((err) => {
        if (cancelled) return
        console.error('Failed to load project:', err)
        setLoadError('無法載入專案，請重試。')
      })
      .finally(() => {
        if (!cancelled) setIsLoading(false)
      })

    return () => { cancelled = true }
  }, [projectId, navigate, loadPlan, clearHistory])

  // ── Save ────────────────────────────────────────────────────────────────────
  const save = useCallback(async () => {
    if (!projectId || !isDirty) return
    setIsSaving(true)
    try {
      const detail = await projectsApi.save(projectId, plan, versionRef.current)
      versionRef.current = detail.version
      markClean()
      setLastSavedAt(new Date())
    } catch (err) {
      console.error('Save failed:', err)
    } finally {
      setIsSaving(false)
    }
  }, [projectId, plan, isDirty, markClean, setIsSaving, setLastSavedAt])

  // Auto-save
  useEffect(() => {
    const timer = setInterval(() => {
      if (isDirty) save()
    }, AUTO_SAVE_INTERVAL)
    return () => clearInterval(timer)
  }, [isDirty, save])

  // Ctrl+S
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key === 's') {
        e.preventDefault()
        save()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [save])

  // ── Share ───────────────────────────────────────────────────────────────────
  const handleShare = useCallback(async () => {
    if (!projectId) return
    try {
      const { shareUrl: url } = await projectsApi.share(projectId)
      setShareUrl(url)
      setShowShareModal(true)
    } catch {
      // silently fail
    }
  }, [projectId])

  // ── Render panel ────────────────────────────────────────────────────────────
  const [showRender, setShowRender] = useState(false)
  const handleRender = useCallback(() => setShowRender((v) => !v), [])

  // ── Loading / Error ─────────────────────────────────────────────────────────
  if (isLoading) {
    return (
      <div className="flex items-center justify-center w-full h-full bg-slate-50">
        <div className="flex flex-col items-center gap-3">
          <div className="w-8 h-8 border-2 border-blue-500 border-t-transparent rounded-full animate-spin" />
          <p className="text-sm text-slate-500">載入專案中...</p>
        </div>
      </div>
    )
  }

  if (loadError) {
    return (
      <div className="flex items-center justify-center w-full h-full bg-slate-50">
        <div className="flex flex-col items-center gap-3 text-center max-w-xs">
          <p className="text-red-600 font-medium">{loadError}</p>
          <button
            onClick={() => navigate('/projects')}
            className="px-4 py-2 bg-blue-600 text-white text-sm rounded-lg hover:bg-blue-700"
          >
            返回專案列表
          </button>
        </div>
      </div>
    )
  }

  // ── Layout ──────────────────────────────────────────────────────────────────
  return (
    <div className="flex flex-col w-full h-full overflow-hidden">
      <TopBar onRenderClick={handleRender} onShareClick={handleShare} onAIImportClick={() => setShowAIModal(true)} />

      <div className="flex flex-1 min-h-0 overflow-hidden">
        <LeftPanel />

        <main className="flex-1 min-w-0 relative overflow-hidden">
          {viewMode === '2d' && <Editor2D catalogCache={catalogCache} />}
          {viewMode === '3d' && <Editor3D catalogCache={catalogCache} />}
          {viewMode === 'split' && (
            <div className="flex w-full h-full">
              <div className="flex-1 min-w-0 border-r border-slate-300">
                <Editor2D catalogCache={catalogCache} />
              </div>
              <div className="flex-1 min-w-0">
                <Editor3D catalogCache={catalogCache} />
              </div>
            </div>
          )}
        </main>

        <RightPanel />
      </div>

      {/* AI Import Modal */}
      {showAIModal && <AIImportModal onClose={() => setShowAIModal(false)} />}

      {/* Share Modal */}
      {showShareModal && shareUrl && (
        <div className="fixed inset-0 bg-black/40 flex items-center justify-center z-50">
          <div className="bg-white rounded-xl shadow-xl p-6 max-w-sm w-full mx-4">
            <h2 className="text-base font-semibold text-slate-800 mb-4">分享連結</h2>
            <div className="flex gap-2 mb-4">
              <input
                readOnly
                value={shareUrl}
                className="flex-1 text-xs px-3 py-2 border border-slate-200 rounded-lg bg-slate-50 font-mono"
              />
              <button
                onClick={() => navigator.clipboard.writeText(shareUrl)}
                className="px-3 py-2 bg-blue-600 text-white text-xs rounded-lg hover:bg-blue-700"
              >
                複製
              </button>
            </div>
            <button
              onClick={() => setShowShareModal(false)}
              className="w-full py-2 border border-slate-200 text-sm text-slate-600 rounded-lg hover:bg-slate-50"
            >
              關閉
            </button>
          </div>
        </div>
      )}
    </div>
  )
}
