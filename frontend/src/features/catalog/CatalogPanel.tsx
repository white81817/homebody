import { useCallback, useEffect, useRef, useState } from 'react'
import { useVirtualizer } from '@tanstack/react-virtual'
import { Search, Loader2 } from 'lucide-react'
import { clsx } from 'clsx'
import { twMerge } from 'tailwind-merge'
import { catalogApi } from '@/lib/api'
import type { FurnitureRead } from '@/types/api'
import { FurnitureThumbnail } from './FurnitureThumbnail'

function cn(...inputs: Parameters<typeof clsx>) {
  return twMerge(clsx(...inputs))
}

// ── Category definitions ──────────────────────────────────────────────────────

type Category = {
  value: string
  label: string
}

const CATEGORIES: Category[] = [
  { value: '', label: '全部' },
  { value: 'sofa', label: '沙發' },
  { value: 'chair', label: '椅子' },
  { value: 'table', label: '桌子' },
  { value: 'bed', label: '床' },
  { value: 'storage', label: '收納' },
  { value: 'lighting', label: '燈具' },
  { value: 'decoration', label: '裝飾' },
  { value: 'other', label: '其他' },
]

// ── Grid layout helpers ───────────────────────────────────────────────────────

const COLUMNS = 2
const CARD_HEIGHT = 148 // approx px per card (thumbnail + text)
const GAP = 8           // px gap between cards

// ── Component ─────────────────────────────────────────────────────────────────

export function CatalogPanel() {
  const [search, setSearch] = useState('')
  const [debouncedSearch, setDebouncedSearch] = useState('')
  const [category, setCategory] = useState('')
  const [items, setItems] = useState<FurnitureRead[]>([])
  const [page, setPage] = useState(1)
  const [hasNext, setHasNext] = useState(false)
  const [loading, setLoading] = useState(false)
  const [loadingMore, setLoadingMore] = useState(false)

  const scrollRef = useRef<HTMLDivElement>(null)

  // Debounce search input
  useEffect(() => {
    const t = setTimeout(() => setDebouncedSearch(search), 350)
    return () => clearTimeout(t)
  }, [search])

  // Reset and fetch on filter changes
  const fetchPage = useCallback(
    async (pageNum: number, append: boolean) => {
      if (pageNum === 1 && !append) {
        setLoading(true)
        setItems([])
      } else {
        setLoadingMore(true)
      }

      try {
        const result = await catalogApi.getFurniture({
          search: debouncedSearch || undefined,
          category: category || undefined,
          page: pageNum,
        })
        setItems((prev) => (append ? [...prev, ...result.items] : result.items))
        setHasNext(result.has_next)
        setPage(pageNum)
      } catch {
        // silently ignore
      } finally {
        setLoading(false)
        setLoadingMore(false)
      }
    },
    [debouncedSearch, category],
  )

  useEffect(() => {
    fetchPage(1, false)
  }, [fetchPage])

  // Virtualizer – rows of COLUMNS items each
  const rows = Math.ceil(items.length / COLUMNS)

  const virtualizer = useVirtualizer({
    count: rows,
    getScrollElement: () => scrollRef.current,
    estimateSize: () => CARD_HEIGHT + GAP,
    overscan: 3,
  })

  // Infinite scroll: load more when near the bottom
  const handleScroll = useCallback(() => {
    const el = scrollRef.current
    if (!el || loadingMore || !hasNext) return
    const { scrollTop, scrollHeight, clientHeight } = el
    if (scrollHeight - scrollTop - clientHeight < 150) {
      fetchPage(page + 1, true)
    }
  }, [fetchPage, hasNext, loadingMore, page])

  return (
    <div className="flex h-full flex-col bg-white">
      {/* Search */}
      <div className="border-b border-gray-200 p-3">
        <div className="relative">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-gray-400" />
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="搜尋家具..."
            className={cn(
              'h-8 w-full rounded-md border border-gray-300 bg-white pl-8 pr-3 text-sm',
              'placeholder:text-gray-400 focus:outline-none focus:ring-2 focus:ring-indigo-500',
            )}
          />
        </div>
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

      {/* Scrollable virtualized grid */}
      <div
        ref={scrollRef}
        onScroll={handleScroll}
        className="flex-1 overflow-y-auto p-2"
        style={{ overscrollBehavior: 'contain' }}
      >
        {loading ? (
          <div className="flex h-32 items-center justify-center">
            <Loader2 className="h-6 w-6 animate-spin text-indigo-500" />
          </div>
        ) : items.length === 0 ? (
          <div className="flex h-32 flex-col items-center justify-center gap-2 text-gray-400">
            <span className="text-3xl">🪑</span>
            <p className="text-sm">找不到家具</p>
          </div>
        ) : (
          <div
            style={{
              height: virtualizer.getTotalSize(),
              width: '100%',
              position: 'relative',
            }}
          >
            {virtualizer.getVirtualItems().map((virtualRow) => {
              const rowStart = virtualRow.index * COLUMNS
              const rowItems = items.slice(rowStart, rowStart + COLUMNS)

              return (
                <div
                  key={virtualRow.key}
                  data-index={virtualRow.index}
                  ref={virtualizer.measureElement}
                  style={{
                    position: 'absolute',
                    top: 0,
                    left: 0,
                    width: '100%',
                    transform: `translateY(${virtualRow.start}px)`,
                    paddingBottom: GAP,
                  }}
                >
                  <div
                    className="grid gap-2"
                    style={{ gridTemplateColumns: `repeat(${COLUMNS}, minmax(0, 1fr))` }}
                  >
                    {rowItems.map((item) => (
                      <FurnitureThumbnail key={item.id} item={item} />
                    ))}
                    {/* Fill empty cells in last row */}
                    {rowItems.length < COLUMNS &&
                      Array.from({ length: COLUMNS - rowItems.length }).map((_, i) => (
                        <div key={`empty-${i}`} />
                      ))}
                  </div>
                </div>
              )
            })}
          </div>
        )}

        {/* Load more indicator */}
        {loadingMore && (
          <div className="flex items-center justify-center py-4">
            <Loader2 className="h-5 w-5 animate-spin text-indigo-400" />
          </div>
        )}
      </div>

      {/* Item count */}
      {!loading && items.length > 0 && (
        <div className="border-t border-gray-100 px-3 py-1.5 text-right text-xs text-gray-400">
          {items.length} 件{hasNext ? '+' : ''}
        </div>
      )}
    </div>
  )
}
