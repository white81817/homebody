import React, { useState, useEffect, useCallback, useRef } from 'react'
import { Search, Package, Layers, X, Plus } from 'lucide-react'
import { catalogApi } from '@/lib/api'
import { useFloorPlanStore } from '@/store/floorplanStore'
import { useHistoryStore } from '@/store/historyStore'
import type { FurnitureRead, MaterialRead } from '@/types/api'
import { clsx } from 'clsx'

// ── Catalog Panel ─────────────────────────────────────────────────────────────

function FurnitureCard({
  item,
  onPlace,
}: {
  item: FurnitureRead
  onPlace: (item: FurnitureRead) => void
}) {
  return (
    <button
      onClick={() => onPlace(item)}
      className="group relative flex flex-col rounded-lg border border-slate-200 bg-white hover:border-blue-400 hover:shadow-md transition-all overflow-hidden text-left"
    >
      <div className="aspect-square bg-slate-100 flex items-center justify-center overflow-hidden">
        {item.thumbnail_url ? (
          <img
            src={item.thumbnail_url}
            alt={item.name}
            className="w-full h-full object-cover"
            loading="lazy"
          />
        ) : (
          <Package size={28} className="text-slate-300" />
        )}
      </div>
      <div className="p-2">
        <p className="text-xs font-medium text-slate-700 truncate">{item.name}</p>
        <p className="text-[10px] text-slate-400 mt-0.5">{item.width_cm}×{item.depth_cm} cm</p>
      </div>
      <div className="absolute top-1.5 right-1.5 opacity-0 group-hover:opacity-100 bg-blue-600 text-white rounded-full p-0.5 transition-opacity">
        <Plus size={10} />
      </div>
    </button>
  )
}

function CatalogPanel() {
  const [items, setItems] = useState<FurnitureRead[]>([])
  const [search, setSearch] = useState('')
  const [loading, setLoading] = useState(false)
  const [hasMore, setHasMore] = useState(true)
  const [page, setPage] = useState(1)
  const { addFurniture } = useFloorPlanStore()
  const { pushSnapshot } = useHistoryStore()
  const searchTimer = useRef<ReturnType<typeof setTimeout>>()

  const fetchItems = useCallback(
    async (q: string, p: number, replace = false) => {
      setLoading(true)
      try {
        const result = await catalogApi.getFurniture({ search: q || undefined, page: p })
        setItems((prev) => (replace ? result.items : [...prev, ...result.items]))
        setHasMore(result.has_next)
        setPage(p)
      } catch {
        // silently fail in demo
      } finally {
        setLoading(false)
      }
    },
    [],
  )

  useEffect(() => {
    fetchItems('', 1, true)
  }, [fetchItems])

  const handleSearch = useCallback(
    (q: string) => {
      setSearch(q)
      clearTimeout(searchTimer.current)
      searchTimer.current = setTimeout(() => {
        fetchItems(q, 1, true)
      }, 300)
    },
    [fetchItems],
  )

  const handlePlace = useCallback(
    (item: FurnitureRead) => {
      pushSnapshot(useFloorPlanStore.getState().plan)
      addFurniture({
        catalogId: item.id,
        position: [100, 100],
        rotation: 0,
        scale: [1, 1, 1],
        locked: false,
      })
    },
    [addFurniture, pushSnapshot],
  )

  return (
    <div className="flex flex-col h-full">
      <div className="p-2">
        <div className="relative">
          <Search size={13} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-slate-400" />
          <input
            type="text"
            value={search}
            onChange={(e) => handleSearch(e.target.value)}
            placeholder="搜尋家具..."
            className="w-full pl-7 pr-3 py-1.5 text-xs border border-slate-200 rounded-lg bg-white focus:outline-none focus:ring-1 focus:ring-blue-400"
          />
          {search && (
            <button
              onClick={() => handleSearch('')}
              className="absolute right-2 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600"
            >
              <X size={12} />
            </button>
          )}
        </div>
      </div>

      <div className="flex-1 overflow-y-auto px-2 pb-2">
        {items.length === 0 && !loading ? (
          <div className="flex flex-col items-center justify-center py-8 text-slate-400 text-xs text-center">
            <Package size={28} className="mb-2 opacity-40" />
            <p>找不到家具</p>
          </div>
        ) : (
          <div className="grid grid-cols-2 gap-2">
            {items.map((item) => (
              <FurnitureCard key={item.id} item={item} onPlace={handlePlace} />
            ))}
          </div>
        )}

        {hasMore && !loading && (
          <button
            onClick={() => fetchItems(search, page + 1)}
            className="w-full mt-2 py-1.5 text-xs text-slate-500 border border-slate-200 rounded-lg hover:bg-slate-50 transition-colors"
          >
            載入更多
          </button>
        )}

        {loading && (
          <div className="flex justify-center py-4">
            <div className="w-4 h-4 border-2 border-blue-500 border-t-transparent rounded-full animate-spin" />
          </div>
        )}
      </div>
    </div>
  )
}

// ── Materials Panel ───────────────────────────────────────────────────────────

function MaterialCard({ item }: { item: MaterialRead }) {
  return (
    <div className="flex items-center gap-2 p-2 rounded-lg border border-slate-200 hover:border-blue-400 hover:bg-blue-50 cursor-pointer transition-all">
      <div className="w-10 h-10 rounded-md overflow-hidden shrink-0 bg-slate-100">
        {item.thumbnail_url ? (
          <img
            src={item.thumbnail_url}
            alt={item.name}
            className="w-full h-full object-cover"
            loading="lazy"
          />
        ) : (
          <div className="w-full h-full bg-gradient-to-br from-slate-200 to-slate-300" />
        )}
      </div>
      <div className="min-w-0">
        <p className="text-xs font-medium text-slate-700 truncate">{item.name}</p>
        <p className="text-[10px] text-slate-400">{item.category}</p>
      </div>
    </div>
  )
}

function MaterialsPanel() {
  const [items, setItems] = useState<MaterialRead[]>([])
  const [loading, setLoading] = useState(false)
  const [search, setSearch] = useState('')

  const fetchMaterials = useCallback(async () => {
    setLoading(true)
    try {
      const result = await catalogApi.getMaterials({ page: 1 })
      setItems(result.items)
    } catch {
      // silently fail
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    fetchMaterials()
  }, [fetchMaterials])

  const filtered = search
    ? items.filter(
        (m) =>
          m.name.toLowerCase().includes(search.toLowerCase()) ||
          m.category.toLowerCase().includes(search.toLowerCase()),
      )
    : items

  return (
    <div className="flex flex-col h-full">
      <div className="p-2">
        <div className="relative">
          <Search size={13} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-slate-400" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="搜尋材質..."
            className="w-full pl-7 pr-3 py-1.5 text-xs border border-slate-200 rounded-lg bg-white focus:outline-none focus:ring-1 focus:ring-blue-400"
          />
        </div>
      </div>
      <div className="flex-1 overflow-y-auto px-2 pb-2 space-y-1">
        {loading ? (
          <div className="flex justify-center py-4">
            <div className="w-4 h-4 border-2 border-blue-500 border-t-transparent rounded-full animate-spin" />
          </div>
        ) : filtered.length === 0 ? (
          <div className="flex flex-col items-center py-8 text-slate-400 text-xs text-center">
            <Layers size={28} className="mb-2 opacity-40" />
            <p>找不到材質</p>
          </div>
        ) : (
          filtered.map((mat) => <MaterialCard key={mat.id} item={mat} />)
        )}
      </div>
    </div>
  )
}

// ── LeftPanel ─────────────────────────────────────────────────────────────────

type PanelTab = 'catalog' | 'materials'

const TABS: { id: PanelTab; label: string; icon: React.ReactNode }[] = [
  { id: 'catalog', label: '家具目錄', icon: <Package size={14} /> },
  { id: 'materials', label: '材質', icon: <Layers size={14} /> },
]

export default function LeftPanel() {
  const [activeTab, setActiveTab] = useState<PanelTab>('catalog')

  return (
    <aside className="w-52 flex flex-col border-r border-slate-200 bg-slate-50 shrink-0">
      {/* Tab bar */}
      <div className="flex border-b border-slate-200 bg-white shrink-0">
        {TABS.map((tab) => (
          <button
            key={tab.id}
            onClick={() => setActiveTab(tab.id)}
            className={clsx(
              'flex-1 flex flex-col items-center gap-0.5 py-2 text-[11px] font-medium transition-colors',
              activeTab === tab.id
                ? 'text-blue-600 border-b-2 border-blue-600 bg-blue-50'
                : 'text-slate-500 hover:text-slate-700 border-b-2 border-transparent',
            )}
          >
            {tab.icon}
            <span>{tab.label}</span>
          </button>
        ))}
      </div>

      {/* Tab content */}
      <div className="flex-1 overflow-hidden">
        {activeTab === 'catalog' ? <CatalogPanel /> : <MaterialsPanel />}
      </div>
    </aside>
  )
}
