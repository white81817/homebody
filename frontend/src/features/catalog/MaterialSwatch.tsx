import { clsx } from 'clsx'
import { twMerge } from 'tailwind-merge'
import type { MaterialRead } from '@/types/api'
import { useUIStore } from '@/store/uiStore'
import { useFloorPlanStore } from '@/store/floorplanStore'

function cn(...inputs: Parameters<typeof clsx>) {
  return twMerge(clsx(...inputs))
}

const MAT_STYLES: Record<string, { colors: string[]; pattern?: string }> = {
  wood:     { colors: ['#92400E', '#B45309', '#D97706', '#A16207'] },
  tile:     { colors: ['#CBD5E1', '#94A3B8', '#64748B', '#E2E8F0'] },
  paint:    { colors: ['#DBEAFE', '#93C5FD', '#EDE9FE', '#FEE2E2'] },
  concrete: { colors: ['#6B7280', '#9CA3AF', '#D1D5DB', '#4B5563'] },
  carpet:   { colors: ['#9D174D', '#BE185D', '#DB2777', '#F472B6'] },
  metal:    { colors: ['#94A3B8', '#CBD5E1', '#64748B', '#475569'] },
  glass:    { colors: ['#BAE6FD', '#7DD3FC', '#38BDF8', '#0EA5E9'] },
}

function MaterialCategoryPlaceholder({ category }: { category: string }) {
  const style = MAT_STYLES[category]
  if (!style) return <div className="h-full w-full bg-gradient-to-br from-gray-200 to-gray-300" />
  const [c1, c2, c3, c4] = style.colors
  return (
    <div className="h-full w-full grid grid-cols-2 grid-rows-2">
      <div style={{ backgroundColor: c1 }} />
      <div style={{ backgroundColor: c2 }} />
      <div style={{ backgroundColor: c3 }} />
      <div style={{ backgroundColor: c4 }} />
    </div>
  )
}

export interface MaterialSwatchProps {
  material: MaterialRead
  selected?: boolean
}

export function MaterialSwatch({ material, selected = false }: MaterialSwatchProps) {
  const selectedIds = useUIStore((s) => s.selectedIds)
  const assignMaterial = useFloorPlanStore((s) => s.assignMaterial)

  const handleClick = () => {
    if (selectedIds.length === 0) return

    // Apply material to all selected elements. Surface is inferred from the
    // selection – for now we apply to all surfaces of each selected id.
    for (const targetId of selectedIds) {
      // Determine surface hint from global state if available; fall back to 'wall'
      const surfaceHint =
        ((window as unknown) as Record<string, unknown>).__hb_selected_surface__ as
          | 'wall'
          | 'floor'
          | 'ceiling'
          | undefined

      assignMaterial(targetId, surfaceHint ?? 'wall', material.id)
    }
  }

  return (
    <button
      type="button"
      onClick={handleClick}
      title={material.name}
      className={cn(
        'group flex flex-col items-center gap-1 rounded-lg p-1 text-left transition-all',
        'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500',
        selected
          ? 'ring-2 ring-indigo-500 ring-offset-1'
          : 'hover:bg-gray-50',
      )}
    >
      {/* Swatch square */}
      <div
        className={cn(
          'relative aspect-square w-full overflow-hidden rounded-md bg-gray-200',
          'transition-transform duration-150 group-hover:scale-105',
          selected && 'ring-2 ring-inset ring-indigo-400',
        )}
      >
        {material.albedo_map_url ? (
          <img
            src={material.albedo_map_url}
            alt={material.name}
            loading="lazy"
            className="h-full w-full object-cover"
          />
        ) : material.thumbnail_url ? (
          <img
            src={material.thumbnail_url}
            alt={material.name}
            loading="lazy"
            className="h-full w-full object-cover"
          />
        ) : (
          <MaterialCategoryPlaceholder category={material.category} />
        )}

        {/* Checkmark overlay when selected */}
        {selected && (
          <div className="absolute inset-0 flex items-center justify-center bg-indigo-600/20">
            <svg
              className="h-5 w-5 text-indigo-600 drop-shadow"
              fill="none"
              viewBox="0 0 24 24"
              stroke="currentColor"
              strokeWidth={3}
            >
              <path strokeLinecap="round" strokeLinejoin="round" d="M5 13l4 4L19 7" />
            </svg>
          </div>
        )}
      </div>

      {/* Name */}
      <p className="w-full truncate text-center text-[10px] text-gray-600" title={material.name}>
        {material.name}
      </p>
    </button>
  )
}
