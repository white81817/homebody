import React, { useEffect, useRef, useCallback } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import {
  ArrowLeft, MousePointer2, Square, DoorOpen, AppWindow,
  Sofa, Undo2, Redo2, SplitSquareHorizontal, Monitor, Layout,
  Save, Share2, ImageIcon, ChevronRight, Ruler,
} from 'lucide-react'
import { useFloorPlanStore as useFloorplanStore } from '@/store/floorplanStore'
import { useUIStore } from '@/store/uiStore'
import { useHistoryStore } from '@/store/historyStore'
import { projectsApi } from '@/lib/api'
import Editor2D from '@/features/editor2d/Editor2D'
import Editor3D from '@/features/editor3d/Editor3D'
import { CatalogPanel } from '@/features/catalog/CatalogPanel'
import { MaterialsPanel } from '@/features/catalog/MaterialsPanel'
import { RenderPanel } from '@/features/render/RenderPanel'
import { BackgroundImagePanel } from '@/features/editor2d/BackgroundImagePanel'
import { cn } from '@/lib/cn'
import type { EditorTool, ViewMode } from '@/types/floorplan'

// ── Tool definitions ──────────────────────────────────────────────────────────

const TOOLS: { id: EditorTool; label: string; icon: React.ReactNode; shortcut: string }[] = [
  { id: 'select', label: '選擇', icon: <MousePointer2 size={18} />, shortcut: 'S' },
  { id: 'wall', label: '牆壁', icon: <Square size={18} />, shortcut: 'W' },
  { id: 'door', label: '門', icon: <DoorOpen size={18} />, shortcut: 'D' },
  { id: 'window', label: '窗', icon: <AppWindow size={18} />, shortcut: 'N' },
  { id: 'furniture', label: '家具', icon: <Sofa size={18} />, shortcut: 'F' },
  { id: 'measure', label: '量尺', icon: <Ruler size={18} />, shortcut: 'M' },
]

const VIEW_MODES: { id: ViewMode; label: string; icon: React.ReactNode }[] = [
  { id: '2d', label: '2D', icon: <Layout size={15} /> },
  { id: 'split', label: '分割', icon: <SplitSquareHorizontal size={15} /> },
  { id: '3d', label: '3D', icon: <Monitor size={15} /> },
]

// ── Top Bar ───────────────────────────────────────────────────────────────────

function TopBar({
  projectName,
  onRename,
  onSave,
  onShare,
  onRenderOpen,
}: {
  projectName: string
  onRename: (name: string) => void
  onSave: () => void
  onShare: () => void
  onRenderOpen: () => void
}) {
  const navigate = useNavigate()
  const { activeTool, viewMode, setTool, setViewMode, isSaving, lastSavedAt } = useUIStore()
  const { canUndo, canRedo, undo, redo } = useHistoryStore()

  const [editingName, setEditingName] = React.useState(false)
  const [nameValue, setNameValue] = React.useState(projectName)
  const nameInputRef = useRef<HTMLInputElement>(null)

  useEffect(() => { setNameValue(projectName) }, [projectName])

  const handleNameBlur = () => {
    setEditingName(false)
    if (nameValue.trim() && nameValue !== projectName) {
      onRename(nameValue.trim())
    }
  }

  const saveLabel = isSaving
    ? '儲存中...'
    : lastSavedAt
    ? `已儲存 ${formatRelativeTime(lastSavedAt)}`
    : ''

  return (
    <header className="flex h-12 shrink-0 items-center gap-2 border-b border-gray-200 bg-white px-3 shadow-sm">
      {/* Back */}
      <button
        onClick={() => navigate('/projects')}
        className="flex items-center gap-1 rounded px-2 py-1 text-sm text-gray-500 hover:bg-gray-100 hover:text-gray-800"
      >
        <ArrowLeft size={16} />
        <span className="hidden sm:inline">返回</span>
      </button>

      <span className="text-gray-200">|</span>

      {/* Project name */}
      {editingName ? (
        <input
          ref={nameInputRef}
          value={nameValue}
          onChange={e => setNameValue(e.target.value)}
          onBlur={handleNameBlur}
          onKeyDown={e => { if (e.key === 'Enter') nameInputRef.current?.blur() }}
          className="rounded border border-indigo-400 px-2 py-0.5 text-sm font-medium outline-none ring-2 ring-indigo-200"
          autoFocus
        />
      ) : (
        <button
          onClick={() => setEditingName(true)}
          className="max-w-[200px] truncate rounded px-2 py-1 text-sm font-semibold text-gray-800 hover:bg-gray-100"
          title="點擊重新命名"
        >
          {projectName}
        </button>
      )}

      <span className="text-xs text-gray-400">{saveLabel}</span>

      {/* Spacer */}
      <div className="flex-1" />

      {/* Tools */}
      <div className="flex items-center gap-0.5 rounded-lg border border-gray-200 bg-gray-50 p-0.5">
        {TOOLS.map(t => (
          <button
            key={t.id}
            onClick={() => setTool(t.id)}
            title={`${t.label} (${t.shortcut})`}
            className={cn(
              'flex h-7 w-7 items-center justify-center rounded text-gray-600 transition-colors',
              activeTool === t.id
                ? 'bg-indigo-600 text-white shadow'
                : 'hover:bg-white hover:shadow-sm'
            )}
          >
            {t.icon}
          </button>
        ))}
      </div>

      <span className="text-gray-200">|</span>

      {/* Undo/Redo */}
      <button
        onClick={undo}
        disabled={!canUndo}
        title="復原 (Ctrl+Z)"
        className="flex h-7 w-7 items-center justify-center rounded text-gray-600 hover:bg-gray-100 disabled:opacity-30"
      >
        <Undo2 size={16} />
      </button>
      <button
        onClick={redo}
        disabled={!canRedo}
        title="重做 (Ctrl+Y)"
        className="flex h-7 w-7 items-center justify-center rounded text-gray-600 hover:bg-gray-100 disabled:opacity-30"
      >
        <Redo2 size={16} />
      </button>

      <span className="text-gray-200">|</span>

      {/* View mode */}
      <div className="flex items-center gap-0.5 rounded-lg border border-gray-200 bg-gray-50 p-0.5">
        {VIEW_MODES.map(v => (
          <button
            key={v.id}
            onClick={() => setViewMode(v.id)}
            className={cn(
              'flex h-7 items-center gap-1 rounded px-2 text-xs font-medium transition-colors',
              viewMode === v.id
                ? 'bg-white text-indigo-600 shadow'
                : 'text-gray-500 hover:text-gray-700'
            )}
          >
            {v.icon}
            {v.label}
          </button>
        ))}
      </div>

      <span className="text-gray-200">|</span>

      {/* Action buttons */}
      <button
        onClick={onSave}
        title="儲存 (Ctrl+S)"
        className="flex h-7 items-center gap-1 rounded px-3 text-sm font-medium text-gray-700 hover:bg-gray-100"
      >
        <Save size={15} />
        <span className="hidden sm:inline">儲存</span>
      </button>
      <button
        onClick={onRenderOpen}
        className="flex h-7 items-center gap-1 rounded bg-indigo-600 px-3 text-sm font-medium text-white hover:bg-indigo-700"
      >
        <ImageIcon size={15} />
        <span className="hidden sm:inline">渲染</span>
      </button>
      <button
        onClick={onShare}
        className="flex h-7 items-center gap-1 rounded px-3 text-sm font-medium text-gray-700 hover:bg-gray-100"
      >
        <Share2 size={15} />
      </button>
    </header>
  )
}

// ── Left Panel ────────────────────────────────────────────────────────────────

type LeftTab = 'catalog' | 'materials' | 'floorplan'

function LeftPanel() {
  const { activePanel, setActivePanel } = useUIStore()
  const currentTab: LeftTab =
    activePanel === 'materials' ? 'materials'
    : activePanel === 'settings' ? 'floorplan'
    : 'catalog'

  const setTab = (t: LeftTab) => {
    if (t === 'floorplan') setActivePanel('settings')
    else setActivePanel(t === 'catalog' ? 'catalog' : 'materials')
  }

  return (
    <aside className="flex w-64 shrink-0 flex-col border-r border-gray-200 bg-white">
      {/* Tabs */}
      <div className="flex border-b border-gray-200">
        {(['catalog', 'materials', 'floorplan'] as LeftTab[]).map((tab) => (
          <button
            key={tab}
            onClick={() => setTab(tab)}
            className={cn(
              'flex-1 py-2 text-xs font-medium transition-colors',
              currentTab === tab
                ? 'border-b-2 border-indigo-600 text-indigo-600'
                : 'text-gray-500 hover:text-gray-800'
            )}
          >
            {tab === 'catalog' ? '家具' : tab === 'materials' ? '材質' : '底圖'}
          </button>
        ))}
      </div>

      {/* Panel content */}
      <div className="flex-1 overflow-hidden">
        {currentTab === 'catalog' && <CatalogPanel />}
        {currentTab === 'materials' && <MaterialsPanel />}
        {currentTab === 'floorplan' && <BackgroundImagePanel />}
      </div>
    </aside>
  )
}

// ── Right Panel (Properties) ──────────────────────────────────────────────────

function RightPanel() {
  const { selectedIds } = useUIStore()
  const { plan, deleteWall, deleteFurniture, updateWall, updateOpening, deleteOpening } = useFloorplanStore()

  if (selectedIds.length === 0) {
    return (
      <aside className="flex w-56 shrink-0 flex-col border-l border-gray-200 bg-white">
        <div className="flex flex-1 flex-col items-center justify-center gap-2 p-4 text-center text-gray-400">
          <MousePointer2 size={32} className="opacity-30" />
          <p className="text-xs">點擊元素查看屬性</p>
        </div>
      </aside>
    )
  }

  const id = selectedIds[0]
  const wall = plan.walls.find(w => w.id === id)
  const furniture = plan.furniture.find(f => f.id === id)
  const opening = plan.openings.find(o => o.id === id)

  const typeLabels: Record<string, string> = { door: '門', window: '窗戶', archway: '拱門' }

  return (
    <aside className="flex w-56 shrink-0 flex-col border-l border-gray-200 bg-white">
      <div className="border-b border-gray-200 px-3 py-2">
        <h3 className="text-xs font-semibold uppercase tracking-wide text-gray-500">
          {wall ? '牆壁屬性' : opening ? `${typeLabels[opening.type] ?? '開口'}屬性` : furniture ? '家具屬性' : '屬性'}
        </h3>
      </div>

      <div className="flex-1 overflow-y-auto p-3 space-y-3">
        {wall && (
          <>
            <PropertyRow label="長度">
              <span className="text-sm text-gray-700">
                {Math.round(Math.sqrt((wall.end[0]-wall.start[0])**2+(wall.end[1]-wall.start[1])**2))} cm
              </span>
            </PropertyRow>
            <PropertyRow label="厚度">
              <div className="flex items-center gap-1">
                <input
                  type="number" min={5} max={100} step={1}
                  defaultValue={wall.thickness} key={`t-${id}`}
                  onChange={(e) => { const v = parseFloat(e.target.value); if (!isNaN(v) && v >= 5 && v <= 100) updateWall(id, { thickness: v }) }}
                  className="w-20 rounded border border-gray-300 px-2 py-0.5 text-sm text-right focus:outline-none focus:ring-1 focus:ring-indigo-400"
                />
                <span className="text-xs text-gray-400">cm</span>
              </div>
            </PropertyRow>
            <PropertyRow label="高度">
              <div className="flex items-center gap-1">
                <input
                  type="number" min={100} max={600} step={5}
                  defaultValue={wall.height} key={`h-${id}`}
                  onChange={(e) => { const v = parseFloat(e.target.value); if (!isNaN(v) && v >= 100 && v <= 600) updateWall(id, { height: v }) }}
                  className="w-20 rounded border border-gray-300 px-2 py-0.5 text-sm text-right focus:outline-none focus:ring-1 focus:ring-indigo-400"
                />
                <span className="text-xs text-gray-400">cm</span>
              </div>
            </PropertyRow>
            <button onClick={() => deleteWall(id)} className="w-full rounded bg-red-50 py-1.5 text-sm font-medium text-red-600 hover:bg-red-100">
              刪除牆壁
            </button>
          </>
        )}

        {opening && (
          <>
            {/* Type selector */}
            <div className="space-y-1">
              <span className="text-xs text-gray-500">類型</span>
              <div className="flex gap-1">
                {(['door', 'window', 'archway'] as const).map(t => (
                  <button
                    key={t}
                    onClick={() => updateOpening(id, { type: t })}
                    className={`flex-1 rounded py-1 text-xs font-medium transition-colors ${
                      opening.type === t
                        ? 'bg-indigo-600 text-white'
                        : 'bg-gray-100 text-gray-600 hover:bg-gray-200'
                    }`}
                  >
                    {typeLabels[t]}
                  </button>
                ))}
              </div>
            </div>

            <PropertyRow label="寬度">
              <div className="flex items-center gap-1">
                <input
                  type="number" min={30} max={400} step={5}
                  defaultValue={opening.width} key={`ow-${id}`}
                  onChange={(e) => { const v = parseFloat(e.target.value); if (!isNaN(v) && v >= 30 && v <= 400) updateOpening(id, { width: v }) }}
                  className="w-20 rounded border border-gray-300 px-2 py-0.5 text-sm text-right focus:outline-none focus:ring-1 focus:ring-indigo-400"
                />
                <span className="text-xs text-gray-400">cm</span>
              </div>
            </PropertyRow>

            <PropertyRow label="高度">
              <div className="flex items-center gap-1">
                <input
                  type="number" min={50} max={300} step={5}
                  defaultValue={opening.height} key={`oh-${id}`}
                  onChange={(e) => { const v = parseFloat(e.target.value); if (!isNaN(v) && v >= 50 && v <= 300) updateOpening(id, { height: v }) }}
                  className="w-20 rounded border border-gray-300 px-2 py-0.5 text-sm text-right focus:outline-none focus:ring-1 focus:ring-indigo-400"
                />
                <span className="text-xs text-gray-400">cm</span>
              </div>
            </PropertyRow>

            {opening.type === 'window' && (
              <PropertyRow label="窗台高">
                <div className="flex items-center gap-1">
                  <input
                    type="number" min={0} max={200} step={5}
                    defaultValue={opening.sillHeight} key={`os-${id}`}
                    onChange={(e) => { const v = parseFloat(e.target.value); if (!isNaN(v)) updateOpening(id, { sillHeight: v }) }}
                    className="w-20 rounded border border-gray-300 px-2 py-0.5 text-sm text-right focus:outline-none focus:ring-1 focus:ring-indigo-400"
                  />
                  <span className="text-xs text-gray-400">cm</span>
                </div>
              </PropertyRow>
            )}

            <PropertyRow label="位置">
              <div className="flex items-center gap-1">
                <input
                  type="range" min={0.05} max={0.95} step={0.01}
                  defaultValue={opening.position} key={`op-${id}`}
                  onChange={(e) => updateOpening(id, { position: parseFloat(e.target.value) })}
                  className="w-24 accent-indigo-600"
                />
              </div>
            </PropertyRow>

            <button onClick={() => deleteOpening(id)} className="w-full rounded bg-red-50 py-1.5 text-sm font-medium text-red-600 hover:bg-red-100">
              刪除{typeLabels[opening.type]}
            </button>
          </>
        )}

        {furniture && (
          <>
            <PropertyRow label="位置 X">
              <span className="text-sm">{Math.round(furniture.position[0])} cm</span>
            </PropertyRow>
            <PropertyRow label="位置 Y">
              <span className="text-sm">{Math.round(furniture.position[1])} cm</span>
            </PropertyRow>
            <PropertyRow label="旋轉">
              <span className="text-sm">{furniture.rotation}°</span>
            </PropertyRow>
            <button onClick={() => deleteFurniture(id)} className="w-full rounded bg-red-50 py-1.5 text-sm font-medium text-red-600 hover:bg-red-100">
              刪除家具
            </button>
          </>
        )}
      </div>
    </aside>
  )
}

function PropertyRow({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between">
      <span className="text-xs text-gray-500">{label}</span>
      {children}
    </div>
  )
}

// ── Render sidebar overlay ────────────────────────────────────────────────────

function RenderSidebar({ onClose, projectId }: { onClose: () => void; projectId: string }) {
  return (
    <div className="absolute right-0 top-0 z-20 flex h-full w-72 flex-col border-l border-gray-200 bg-white shadow-lg">
      <div className="flex items-center justify-between border-b border-gray-200 px-3 py-2">
        <h3 className="text-sm font-semibold">渲染圖</h3>
        <button onClick={onClose} className="rounded p-1 hover:bg-gray-100 text-gray-500">✕</button>
      </div>
      <div className="flex-1 overflow-y-auto">
        <RenderPanel projectId={projectId} />
      </div>
    </div>
  )
}

// ── Helpers ───────────────────────────────────────────────────────────────────

function formatRelativeTime(date: Date): string {
  const seconds = Math.floor((Date.now() - date.getTime()) / 1000)
  if (seconds < 60) return '剛剛'
  const minutes = Math.floor(seconds / 60)
  if (minutes < 60) return `${minutes}分鐘前`
  return `${Math.floor(minutes / 60)}小時前`
}

// ── Main EditorPage ───────────────────────────────────────────────────────────

export default function EditorPage() {
  const { projectId } = useParams<{ projectId: string }>()
  const navigate = useNavigate()

  const { plan, loadPlan, isDirty, markClean } = useFloorplanStore()
  const { viewMode, setIsSaving, setLastSavedAt, setActivePanel } = useUIStore()
  const { pushSnapshot } = useHistoryStore()

  const [projectName, setProjectName] = React.useState('載入中...')
  const [loading, setLoading] = React.useState(true)
  const [showRender, setShowRender] = React.useState(false)
  const autoSaveTimer = useRef<ReturnType<typeof setInterval> | null>(null)

  // Load project
  useEffect(() => {
    if (!projectId) return
    projectsApi.get(projectId)
      .then(proj => {
        setProjectName(proj.name)
        if (proj.floor_plan) {
          loadPlan(proj.floor_plan as any)
          pushSnapshot(proj.floor_plan as any)
        }
      })
      .catch(() => navigate('/projects'))
      .finally(() => setLoading(false))
  }, [projectId])

  // Save handler
  const handleSave = useCallback(async () => {
    if (!projectId || !isDirty) return
    setIsSaving(true)
    try {
      await projectsApi.save(projectId, plan, plan.version)
      markClean()
      setLastSavedAt(new Date())
    } catch (err: any) {
      if (err?.response?.status === 409) {
        alert('儲存衝突：另一個視窗已修改此專案，請重新整理頁面。')
      }
    } finally {
      setIsSaving(false)
    }
  }, [projectId, plan, isDirty])

  // Auto-save every 30s
  useEffect(() => {
    autoSaveTimer.current = setInterval(() => {
      if (isDirty) handleSave()
    }, 30000)
    return () => { if (autoSaveTimer.current) clearInterval(autoSaveTimer.current) }
  }, [handleSave, isDirty])

  // Keyboard shortcuts
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.metaKey) {
        if (e.key === 's') { e.preventDefault(); handleSave() }
      }
    }
    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  }, [handleSave])

  // Rename
  const handleRename = async (name: string) => {
    setProjectName(name)
    if (projectId) {
      await projectsApi.updateMeta(projectId, { name }).catch(() => {})
    }
  }

  // Share
  const handleShare = async () => {
    if (!projectId) return
    try {
      const { shareUrl } = await projectsApi.share(projectId)
      await navigator.clipboard.writeText(shareUrl)
      alert(`分享連結已複製：\n${shareUrl}`)
    } catch {
      alert('分享功能暫時不可用')
    }
  }

  if (loading) {
    return (
      <div className="flex h-screen items-center justify-center bg-gray-50">
        <div className="animate-spin h-8 w-8 rounded-full border-4 border-indigo-600 border-t-transparent" />
      </div>
    )
  }

  return (
    <div className="flex h-screen flex-col overflow-hidden bg-gray-100">
      <TopBar
        projectName={projectName}
        onRename={handleRename}
        onSave={handleSave}
        onShare={handleShare}
        onRenderOpen={() => setShowRender(v => !v)}
      />

      <div className="flex flex-1 overflow-hidden">
        {/* Left panel */}
        <LeftPanel />

        {/* Main canvas area */}
        <main className="relative flex flex-1 overflow-hidden">
          {viewMode === '2d' && (
            <div className="flex-1">
              <Editor2D />
            </div>
          )}

          {viewMode === '3d' && (
            <div className="flex-1">
              <Editor3D />
            </div>
          )}

          {viewMode === 'split' && (
            <>
              <div className="flex-1 border-r border-gray-300">
                <Editor2D />
              </div>
              <div className="flex-1">
                <Editor3D />
              </div>
            </>
          )}

          {/* Render panel overlay */}
          {showRender && projectId && (
            <RenderSidebar
              projectId={projectId}
              onClose={() => setShowRender(false)}
            />
          )}
        </main>

        {/* Right panel */}
        <RightPanel />
      </div>
    </div>
  )
}
