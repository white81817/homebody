import React from 'react'
import { Plus } from 'lucide-react'
import { clsx } from 'clsx'
import { twMerge } from 'tailwind-merge'
import type { FurnitureRead } from '@/types/api'
import { useUIStore } from '@/store/uiStore'

function cn(...inputs: Parameters<typeof clsx>) {
  return twMerge(clsx(...inputs))
}

// Category-specific gradient colors and SVG icons
const CATEGORY_STYLES: Record<string, { from: string; to: string; icon: string }> = {
  sofa:       { from: '#6366F1', to: '#8B5CF6', icon: '🛋️' },
  chair:      { from: '#F59E0B', to: '#F97316', icon: '🪑' },
  table:      { from: '#10B981', to: '#059669', icon: '🪵' },
  bed:        { from: '#3B82F6', to: '#6366F1', icon: '🛏️' },
  storage:    { from: '#8B5CF6', to: '#EC4899', icon: '🗄️' },
  lighting:   { from: '#F59E0B', to: '#EF4444', icon: '💡' },
  decoration: { from: '#EC4899', to: '#F43F5E', icon: '🌿' },
}

function CategoryPlaceholder({ category, name }: { category: string; name: string }) {
  const style = CATEGORY_STYLES[category] ?? { from: '#94A3B8', to: '#64748B', icon: '📦' }
  return (
    <div
      className="flex h-full w-full flex-col items-center justify-center gap-1"
      style={{ background: `linear-gradient(135deg, ${style.from}22, ${style.to}44)` }}
    >
      <span className="text-3xl select-none">{style.icon}</span>
      <span className="text-[9px] text-gray-500 px-1 text-center leading-tight line-clamp-2">{name}</span>
    </div>
  )
}

export interface FurnitureThumbnailProps {
  item: FurnitureRead
  onAdd?: (item: FurnitureRead) => void
}

export function FurnitureThumbnail({ item, onAdd }: FurnitureThumbnailProps) {
  const setTool = useUIStore((s) => s.setTool)

  const handleDragStart = (e: React.DragEvent<HTMLDivElement>) => {
    e.dataTransfer.effectAllowed = 'copy'
    e.dataTransfer.setData('application/homebody-furniture', item.id)
    // Also set a plain text fallback
    e.dataTransfer.setData('text/plain', item.id)
  }

  const handleClick = () => {
    // Activate furniture placement tool with this catalog item
    setTool('furniture')
    // Store active catalog ID for the editor to pick up
    ;((window as unknown) as Record<string, unknown>).__hb_active_catalog_id__ = item.id
    onAdd?.(item)
  }

  const dimensionLabel = `${item.width_cm}×${item.depth_cm}×${item.height_cm} cm`

  return (
    <div
      draggable
      onDragStart={handleDragStart}
      onClick={handleClick}
      role="button"
      tabIndex={0}
      onKeyDown={(e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault()
          handleClick()
        }
      }}
      className={cn(
        'group relative flex cursor-grab flex-col overflow-hidden rounded-lg bg-white',
        'border border-gray-200 shadow-sm transition-all duration-150',
        'hover:border-indigo-300 hover:shadow-md active:cursor-grabbing',
        'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500',
      )}
    >
      {/* Thumbnail area */}
      <div className="relative aspect-square w-full overflow-hidden bg-gray-100">
        {item.thumbnail_url ? (
          <img
            src={item.thumbnail_url}
            alt={item.name}
            loading="lazy"
            className="h-full w-full object-cover transition-transform duration-200 group-hover:scale-105"
            onError={(e) => { (e.currentTarget as HTMLImageElement).style.display = 'none' }}
          />
        ) : (
          <CategoryPlaceholder category={item.category} name={item.name} />
        )}

        {/* Hover overlay with "新增" button */}
        <div
          className={cn(
            'absolute inset-0 flex items-center justify-center',
            'bg-indigo-600/0 transition-all duration-150 group-hover:bg-indigo-600/10',
          )}
        >
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation()
              handleClick()
            }}
            className={cn(
              'flex items-center gap-1 rounded-full bg-indigo-600 px-3 py-1 text-xs font-medium text-white shadow',
              'translate-y-2 opacity-0 transition-all duration-150',
              'group-hover:translate-y-0 group-hover:opacity-100',
            )}
            tabIndex={-1}
          >
            <Plus className="h-3 w-3" />
            新增
          </button>
        </div>
      </div>

      {/* Info area */}
      <div className="flex flex-col gap-0.5 p-2">
        <p className="truncate text-xs font-medium text-gray-800" title={item.name}>
          {item.name}
        </p>
        <p className="truncate text-[10px] text-gray-400">{dimensionLabel}</p>
      </div>
    </div>
  )
}
