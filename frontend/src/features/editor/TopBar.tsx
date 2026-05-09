import React, { useState, useRef, useEffect, useCallback } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  ArrowLeft,
  MousePointer2,
  Square,
  DoorOpen,
  AppWindow,
  Sofa,
  Undo2,
  Redo2,
  Share2,
  Camera,
  Check,
  Loader2,
  Pencil,
  Sparkles,
} from 'lucide-react'
import { useUIStore } from '@/store/uiStore'
import { useHistoryStore } from '@/store/historyStore'
import { useFloorPlanStore } from '@/store/floorplanStore'
import type { EditorTool, ViewMode } from '@/types/floorplan'
import { clsx } from 'clsx'

interface TopBarProps {
  onRenderClick: () => void
  onShareClick: () => void
  onAIImportClick: () => void
}

interface ToolButtonProps {
  tool: EditorTool
  icon: React.ReactNode
  label: string
  hotkey: string
  activeTool: EditorTool
  setTool: (t: EditorTool) => void
}

function ToolButton({ tool, icon, label, hotkey, activeTool, setTool }: ToolButtonProps) {
  return (
    <button
      title={`${label} (${hotkey})`}
      onClick={() => setTool(tool)}
      className={clsx(
        'flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium transition-colors',
        activeTool === tool
          ? 'bg-blue-600 text-white shadow-sm'
          : 'text-slate-600 hover:bg-slate-100',
      )}
    >
      {icon}
      <span className="hidden sm:inline">{label}</span>
      <kbd className="hidden md:inline text-[10px] opacity-50 font-mono">{hotkey}</kbd>
    </button>
  )
}

const VIEW_MODES: { value: ViewMode; label: string }[] = [
  { value: '2d', label: '2D' },
  { value: 'split', label: '分割' },
  { value: '3d', label: '3D' },
]

function formatRelativeTime(date: Date): string {
  const seconds = Math.floor((Date.now() - date.getTime()) / 1000)
  if (seconds < 60) return '剛剛'
  const minutes = Math.floor(seconds / 60)
  if (minutes < 60) return `${minutes}分鐘前`
  return `${Math.floor(minutes / 60)}小時前`
}

export default function TopBar({ onRenderClick, onShareClick, onAIImportClick }: TopBarProps) {
  const navigate = useNavigate()
  const { activeTool, viewMode, isSaving, lastSavedAt, setTool, setViewMode } = useUIStore()
  const { canUndo, canRedo, undo, redo } = useHistoryStore()
  const { plan, loadPlan } = useFloorPlanStore()

  const [isEditingName, setIsEditingName] = useState(false)
  const [nameDraft, setNameDraft] = useState(plan.meta.name)
  const nameInputRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    setNameDraft(plan.meta.name)
  }, [plan.meta.name])

  useEffect(() => {
    if (isEditingName) {
      nameInputRef.current?.select()
    }
  }, [isEditingName])

  const commitName = useCallback(() => {
    const trimmed = nameDraft.trim()
    if (trimmed && trimmed !== plan.meta.name) {
      const current = useFloorPlanStore.getState().plan
      loadPlan({
        ...current,
        meta: { ...current.meta, name: trimmed, updatedAt: new Date().toISOString() },
      })
    } else {
      setNameDraft(plan.meta.name)
    }
    setIsEditingName(false)
  }, [nameDraft, plan.meta.name, loadPlan])

  const handleNameKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter') commitName()
    if (e.key === 'Escape') {
      setNameDraft(plan.meta.name)
      setIsEditingName(false)
    }
  }

  const saveStatus = isSaving
    ? null
    : lastSavedAt
    ? formatRelativeTime(lastSavedAt)
    : null

  return (
    <header className="h-12 flex items-center gap-2 px-3 bg-white border-b border-slate-200 shadow-sm z-20 shrink-0">
      {/* Back */}
      <button
        onClick={() => navigate('/projects')}
        className="p-1.5 rounded-lg text-slate-500 hover:bg-slate-100 transition-colors shrink-0"
        title="返回專案列表"
      >
        <ArrowLeft size={18} />
      </button>

      <div className="w-px h-6 bg-slate-200 shrink-0" />

      {/* Project name */}
      <div className="flex-1 min-w-0 max-w-xs">
        {isEditingName ? (
          <input
            ref={nameInputRef}
            value={nameDraft}
            onChange={(e) => setNameDraft(e.target.value)}
            onBlur={commitName}
            onKeyDown={handleNameKeyDown}
            className="w-full text-sm font-semibold text-slate-800 bg-blue-50 border border-blue-300 rounded px-2 py-0.5 outline-none"
          />
        ) : (
          <button
            onClick={() => setIsEditingName(true)}
            className="group flex items-center gap-1.5 w-full text-left truncate"
          >
            <span className="text-sm font-semibold text-slate-800 truncate">{plan.meta.name}</span>
            <Pencil
              size={12}
              className="text-slate-400 opacity-0 group-hover:opacity-100 transition-opacity shrink-0"
            />
          </button>
        )}
      </div>

      <div className="w-px h-6 bg-slate-200 shrink-0" />

      {/* View mode toggle */}
      <div className="flex items-center bg-slate-100 rounded-lg p-0.5 shrink-0">
        {VIEW_MODES.map(({ value, label }) => (
          <button
            key={value}
            onClick={() => setViewMode(value)}
            className={clsx(
              'px-2.5 py-1 rounded-md text-xs font-medium transition-colors',
              viewMode === value
                ? 'bg-white text-slate-800 shadow-sm'
                : 'text-slate-500 hover:text-slate-700',
            )}
          >
            {label}
          </button>
        ))}
      </div>

      <div className="w-px h-6 bg-slate-200 shrink-0" />

      {/* Drawing tools */}
      <div className="flex items-center gap-0.5 shrink-0">
        <ToolButton tool="select" icon={<MousePointer2 size={14} />} label="選擇" hotkey="S" activeTool={activeTool} setTool={setTool} />
        <ToolButton tool="wall" icon={<Square size={14} />} label="牆壁" hotkey="W" activeTool={activeTool} setTool={setTool} />
        <ToolButton tool="door" icon={<DoorOpen size={14} />} label="門" hotkey="D" activeTool={activeTool} setTool={setTool} />
        <ToolButton tool="window" icon={<AppWindow size={14} />} label="窗" hotkey="N" activeTool={activeTool} setTool={setTool} />
        <ToolButton tool="furniture" icon={<Sofa size={14} />} label="家具" hotkey="F" activeTool={activeTool} setTool={setTool} />
      </div>

      <div className="w-px h-6 bg-slate-200 shrink-0" />

      {/* Undo / Redo */}
      <div className="flex items-center gap-0.5 shrink-0">
        <button
          onClick={undo}
          disabled={!canUndo}
          title="復原 (Ctrl+Z)"
          className="p-1.5 rounded-lg text-slate-600 hover:bg-slate-100 disabled:opacity-30 disabled:cursor-not-allowed transition-colors"
        >
          <Undo2 size={16} />
        </button>
        <button
          onClick={redo}
          disabled={!canRedo}
          title="取消復原 (Ctrl+Y)"
          className="p-1.5 rounded-lg text-slate-600 hover:bg-slate-100 disabled:opacity-30 disabled:cursor-not-allowed transition-colors"
        >
          <Redo2 size={16} />
        </button>
      </div>

      {/* Spacer */}
      <div className="flex-1" />

      {/* Save status */}
      <div className="flex items-center gap-1.5 text-xs text-slate-400 shrink-0">
        {isSaving ? (
          <>
            <Loader2 size={12} className="animate-spin" />
            <span>儲存中...</span>
          </>
        ) : saveStatus ? (
          <>
            <Check size={12} className="text-green-500" />
            <span>已儲存 {saveStatus}</span>
          </>
        ) : null}
      </div>

      <div className="w-px h-6 bg-slate-200 shrink-0" />

      {/* AI Import + Render + Share */}
      <div className="flex items-center gap-1.5 shrink-0">
        <button
          onClick={onAIImportClick}
          title="AI 辨識平面圖"
          className="flex items-center gap-1.5 px-3 py-1.5 bg-indigo-600 text-white text-xs font-medium rounded-lg hover:bg-indigo-700 transition-colors"
        >
          <Sparkles size={13} />
          <span className="hidden sm:inline">AI 識別</span>
        </button>
        <button
          onClick={onRenderClick}
          className="flex items-center gap-1.5 px-3 py-1.5 bg-slate-800 text-white text-xs font-medium rounded-lg hover:bg-slate-700 transition-colors"
        >
          <Camera size={13} />
          <span>渲染</span>
        </button>
        <button
          onClick={onShareClick}
          className="flex items-center gap-1.5 px-3 py-1.5 border border-slate-200 text-slate-600 text-xs font-medium rounded-lg hover:bg-slate-50 transition-colors"
        >
          <Share2 size={13} />
          <span>分享</span>
        </button>
      </div>
    </header>
  )
}
