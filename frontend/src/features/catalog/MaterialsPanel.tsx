import { useCallback, useEffect, useState } from 'react'
import { Loader2 } from 'lucide-react'
import { clsx } from 'clsx'
import { twMerge } from 'tailwind-merge'
import { catalogApi } from '@/lib/api'
import type { MaterialRead } from '@/types/api'
import { useUIStore } from '@/store/uiStore'
import { MaterialSwatch } from './MaterialSwatch'

function cn(...inputs: Parameters<typeof clsx>) {
  return twMerge(clsx(...inputs))
}

// ── Categories ─────────────────────────────────────────────────────────────────

type Category = { value: string; label: string }

const CATEGORIES: Category[] = [
  { value: '', label: '全部' },
  { value: 'wood', label: '木材' },
  { value: 'tile', label: '磁磚' },
  { value: 'paint', label: '塗料' },
  { value: 'concrete', label: '混凝土' },
  { value: 'carpet', label: '地毯' },
  { value: 'metal', label: '金屬' },
  { value: 'glass', label: '玻璃' },
]

// ── Surface selector ───────────────────────────────────────────────────────────

type Surface = 'wall' | 'floor' | 'ceiling'

const SURFACES: { value: Surface; label: string }[] = [
  { value: 'wall', label: '牆面' },
  { value: 'floor', label: '地板' },
  { value: 'ceiling', label: '天花板' },
]

// ── Component ─────────────────────────────────────────────────────────────────

export function MaterialsPanel() {
  const [category, setCategory] = useState('')
  const [surface, setSurface] = useState<Surface>('wall')
  const [materials, setMaterials] = useState<MaterialRead[]>([])
  const [loading, setLoading] = useState(false)
  const [selectedMaterialId, setSelectedMaterialId] = useState<string | null>(null)

  const selectedIds = useUIStore((s) => s.selectedIds)

  // Sync surface hint into global for MaterialSwatch to pick up
  useEffect(() => {
    ;((window as unknown) as Record<string, unknown>).__hb_selected_surface__ = surface
  }, [surface])

  const fetchMaterials = useCallback(async () => {
    setLoading(true)
    try {
      const result = await catalogApi.getMaterials({
        category: category || undefined,
      })
      setMaterials(result.items)
    } catch {
      // ignore
    } finally {
      setLoading(false)
    }
  }, [category])

  useEffect(() => {
    fetchMaterials()
  }, [fetchMaterials])

  return (
    <div className="flex h-full flex-col bg-white">
      {/* Surface selector */}
      <div className="border-b border-gray-200 p-3">
        <p className="mb-2 text-xs font-medium text-gray-500">套用至</p>
        <div className="flex gap-1">
          {SURFACES.map((s) => (
            <button
              key={s.value}
              type="button"
              onClick={() => setSurface(s.value)}
              className={cn(
                'flex-1 rounded-md py-1.5 text-xs font-medium transition-colors',
                surface === s.value
                  ? 'bg-indigo-600 text-white'
                  : 'bg-gray-100 text-gray-600 hover:bg-gray-200',
              )}
            >
              {s.label}
            </button>
          ))}
        </div>
        {selectedIds.length === 0 && (
          <p className="mt-2 text-center text-xs text-amber-600">請先選取元素再套用材質</p>
        )}
      </div>

      {/* Category tabs */}
      <div className="flex gap-0.5 overflow-x-auto border-b border-gray-200 p-2 scrollbar-hide">
        {CATEGORIES.map((cat) => (
          <button
            key={cat.value}
            type="button"
            onClick={() => setCategory(cat.value)}
            className={cn(
              'flex-shrink-0 rounded-md px-2.5 py-1 text-xs font-medium transition-colors',
              category === cat.value
                ? 'bg-indigo-600 text-white'
                : 'text-gray-600 hover:bg-gray-100',
            )}
          >
            {cat.label}
          </button>
        ))}
      </div>

      {/* Grid */}
      <div className="flex-1 overflow-y-auto p-3">
        {loading ? (
          <div className="flex h-32 items-center justify-center">
            <Loader2 className="h-6 w-6 animate-spin text-indigo-500" />
          </div>
        ) : materials.length === 0 ? (
          <div className="flex h-32 flex-col items-center justify-center gap-2 text-gray-400">
            <p className="text-sm">找不到材質</p>
          </div>
        ) : (
          <div className="grid grid-cols-3 gap-2">
            {materials.map((m) => (
              <div
                key={m.id}
                onClick={() => setSelectedMaterialId(m.id)}
              >
                <MaterialSwatch
                  material={m}
                  selected={selectedMaterialId === m.id}
                />
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Count footer */}
      {!loading && materials.length > 0 && (
        <div className="border-t border-gray-100 px-3 py-1.5 text-right text-xs text-gray-400">
          {materials.length} 種材質
        </div>
      )}
    </div>
  )
}
