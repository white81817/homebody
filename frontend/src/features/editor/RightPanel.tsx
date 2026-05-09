import React, { useCallback } from 'react'
import { Trash2, Lock, Unlock, RotateCcw, Info } from 'lucide-react'
import { useUIStore } from '@/store/uiStore'
import { useFloorPlanStore } from '@/store/floorplanStore'
import { useHistoryStore } from '@/store/historyStore'
import { wallLength } from '@/lib/geometry'
import { clsx } from 'clsx'

// ── Wall Properties ───────────────────────────────────────────────────────────

function WallProperties({ wallId }: { wallId: string }) {
  const wall = useFloorPlanStore((s) => s.plan.walls.find((w) => w.id === wallId))
  const { updateWall, deleteWall } = useFloorPlanStore()
  const { pushSnapshot } = useHistoryStore()
  const { clearSelection } = useUIStore()

  if (!wall) return null

  const len = wallLength(wall)
  const lenLabel = len >= 100 ? `${(len / 100).toFixed(2)} m` : `${Math.round(len)} cm`

  const handleDelete = () => {
    pushSnapshot(useFloorPlanStore.getState().plan)
    deleteWall(wallId)
    clearSelection()
  }

  const handleChange = (field: 'thickness' | 'height', value: string) => {
    const num = parseFloat(value)
    if (!isNaN(num) && num > 0) {
      pushSnapshot(useFloorPlanStore.getState().plan)
      updateWall(wallId, { [field]: num })
    }
  }

  return (
    <div className="p-3 space-y-4">
      <h3 className="text-xs font-semibold text-slate-700 uppercase tracking-wide">牆壁屬性</h3>

      <div className="space-y-3">
        {/* Length (read-only) */}
        <div className="flex justify-between items-center">
          <label className="text-xs text-slate-500">長度</label>
          <span className="text-xs font-mono font-medium text-slate-700">{lenLabel}</span>
        </div>

        {/* Thickness */}
        <div className="space-y-1">
          <label className="text-xs text-slate-500">厚度 (cm)</label>
          <input
            type="number"
            min="5"
            max="60"
            step="1"
            defaultValue={wall.thickness}
            key={`thickness-${wallId}`}
            onBlur={(e) => handleChange('thickness', e.target.value)}
            className="w-full text-xs px-2 py-1.5 border border-slate-200 rounded-lg focus:outline-none focus:ring-1 focus:ring-blue-400"
          />
        </div>

        {/* Height */}
        <div className="space-y-1">
          <label className="text-xs text-slate-500">高度 (cm)</label>
          <input
            type="number"
            min="100"
            max="600"
            step="5"
            defaultValue={wall.height}
            key={`height-${wallId}`}
            onBlur={(e) => handleChange('height', e.target.value)}
            className="w-full text-xs px-2 py-1.5 border border-slate-200 rounded-lg focus:outline-none focus:ring-1 focus:ring-blue-400"
          />
        </div>

        {/* Position info */}
        <div className="bg-slate-50 rounded-lg p-2 space-y-1">
          <p className="text-[10px] text-slate-400 font-mono">
            起點: ({Math.round(wall.start[0])}, {Math.round(wall.start[1])}) cm
          </p>
          <p className="text-[10px] text-slate-400 font-mono">
            終點: ({Math.round(wall.end[0])}, {Math.round(wall.end[1])}) cm
          </p>
        </div>
      </div>

      <button
        onClick={handleDelete}
        className="w-full flex items-center justify-center gap-1.5 px-3 py-2 bg-red-50 text-red-600 text-xs font-medium rounded-lg hover:bg-red-100 transition-colors border border-red-200"
      >
        <Trash2 size={13} />
        刪除牆壁
      </button>
    </div>
  )
}

// ── Furniture Properties ──────────────────────────────────────────────────────

function FurnitureProperties({ itemId }: { itemId: string }) {
  const item = useFloorPlanStore((s) => s.plan.furniture.find((f) => f.id === itemId))
  const { updateFurniture, deleteFurniture, rotateFurniture } = useFloorPlanStore()
  const { pushSnapshot } = useHistoryStore()
  const { clearSelection } = useUIStore()

  const handleDelete = useCallback(() => {
    pushSnapshot(useFloorPlanStore.getState().plan)
    deleteFurniture(itemId)
    clearSelection()
  }, [itemId, deleteFurniture, pushSnapshot, clearSelection])

  if (!item) return null

  const handlePositionChange = (axis: 0 | 1, value: string) => {
    const num = parseFloat(value)
    if (!isNaN(num)) {
      pushSnapshot(useFloorPlanStore.getState().plan)
      const newPos: [number, number] = [...item.position] as [number, number]
      newPos[axis] = num
      updateFurniture(itemId, { position: newPos })
    }
  }

  const handleRotationChange = (value: string) => {
    const num = parseFloat(value)
    if (!isNaN(num)) {
      pushSnapshot(useFloorPlanStore.getState().plan)
      updateFurniture(itemId, { rotation: ((num % 360) + 360) % 360 })
    }
  }

  const handleLockToggle = () => {
    updateFurniture(itemId, { locked: !item.locked })
  }

  return (
    <div className="p-3 space-y-4">
      <h3 className="text-xs font-semibold text-slate-700 uppercase tracking-wide">家具屬性</h3>

      <div className="space-y-3">
        {/* Position */}
        <div className="space-y-1.5">
          <label className="text-xs text-slate-500">位置 (cm)</label>
          <div className="grid grid-cols-2 gap-1.5">
            <div>
              <span className="text-[10px] text-slate-400">X</span>
              <input
                type="number"
                step="1"
                defaultValue={Math.round(item.position[0])}
                key={`px-${itemId}`}
                onBlur={(e) => handlePositionChange(0, e.target.value)}
                className="w-full text-xs px-2 py-1.5 border border-slate-200 rounded-lg focus:outline-none focus:ring-1 focus:ring-blue-400"
              />
            </div>
            <div>
              <span className="text-[10px] text-slate-400">Y</span>
              <input
                type="number"
                step="1"
                defaultValue={Math.round(item.position[1])}
                key={`py-${itemId}`}
                onBlur={(e) => handlePositionChange(1, e.target.value)}
                className="w-full text-xs px-2 py-1.5 border border-slate-200 rounded-lg focus:outline-none focus:ring-1 focus:ring-blue-400"
              />
            </div>
          </div>
        </div>

        {/* Rotation */}
        <div className="space-y-1">
          <label className="text-xs text-slate-500">旋轉 (°)</label>
          <div className="flex gap-1.5">
            <input
              type="number"
              step="15"
              min="0"
              max="359"
              defaultValue={Math.round(item.rotation)}
              key={`rot-${itemId}`}
              onBlur={(e) => handleRotationChange(e.target.value)}
              className="flex-1 text-xs px-2 py-1.5 border border-slate-200 rounded-lg focus:outline-none focus:ring-1 focus:ring-blue-400"
            />
            <button
              onClick={() => {
                pushSnapshot(useFloorPlanStore.getState().plan)
                rotateFurniture(itemId, (item.rotation + 90) % 360)
              }}
              className="p-1.5 border border-slate-200 rounded-lg hover:bg-slate-50 text-slate-600 transition-colors"
              title="旋轉 90°"
            >
              <RotateCcw size={14} />
            </button>
          </div>
        </div>

        {/* Lock */}
        <button
          onClick={handleLockToggle}
          className={clsx(
            'w-full flex items-center justify-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg border transition-colors',
            item.locked
              ? 'bg-amber-50 text-amber-700 border-amber-200 hover:bg-amber-100'
              : 'bg-slate-50 text-slate-600 border-slate-200 hover:bg-slate-100',
          )}
        >
          {item.locked ? <Lock size={13} /> : <Unlock size={13} />}
          {item.locked ? '解除鎖定' : '鎖定位置'}
        </button>

        {/* Catalog ID */}
        <p className="text-[10px] text-slate-400 font-mono truncate">
          ID: {item.catalogId}
        </p>
      </div>

      <button
        onClick={handleDelete}
        className="w-full flex items-center justify-center gap-1.5 px-3 py-2 bg-red-50 text-red-600 text-xs font-medium rounded-lg hover:bg-red-100 transition-colors border border-red-200"
      >
        <Trash2 size={13} />
        刪除家具
      </button>
    </div>
  )
}

// ── RightPanel ────────────────────────────────────────────────────────────────

export default function RightPanel() {
  const selectedIds = useUIStore((s) => s.selectedIds)
  const walls = useFloorPlanStore((s) => s.plan.walls)
  const furniture = useFloorPlanStore((s) => s.plan.furniture)

  const firstId = selectedIds[0]
  const isWall = firstId ? walls.some((w) => w.id === firstId) : false
  const isFurniture = firstId ? furniture.some((f) => f.id === firstId) : false

  return (
    <aside className="w-52 flex flex-col border-l border-slate-200 bg-white shrink-0 overflow-y-auto">
      {!firstId ? (
        <div className="flex flex-col items-center justify-center flex-1 text-slate-400 text-center px-4 py-8 gap-2">
          <Info size={24} className="opacity-40" />
          <p className="text-xs">選取牆壁或家具以查看屬性</p>
        </div>
      ) : isWall ? (
        <WallProperties wallId={firstId} />
      ) : isFurniture ? (
        <FurnitureProperties itemId={firstId} />
      ) : (
        <div className="flex flex-col items-center justify-center flex-1 text-slate-400 text-center px-4 py-8 gap-2">
          <Info size={24} className="opacity-40" />
          <p className="text-xs">選取牆壁或家具以查看屬性</p>
        </div>
      )}
    </aside>
  )
}
