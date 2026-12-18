import { useState, useEffect, Fragment } from 'react'
import { primitiveFor } from './lib/furniture/usePrimitive'
import { SymbolLines } from './FurnitureSymbol'
import { Plus } from 'lucide-react'
import { api, message } from './lib/api'
import type { CatalogPage, CatalogFacets, CatalogItem } from './lib/plan/types.gen'
export default function Catalog({
  place,
  drag,
}: {
  place: (item: CatalogItem) => void
  drag: (item: CatalogItem | null) => void
}) {
  const [filters, set] = useState({ q: '', room_group: '', offset: '0' })
  const [page, show] = useState<CatalogPage>()
  const [facets, fill] = useState<CatalogFacets>()
  const [error, fail] = useState('')
  useEffect(() => {
    api
      .facets()
      .then(fill)
      .catch((e) => fail(message(e)))
  }, [])
  useEffect(() => {
    const c = new AbortController()
    fail('')
    show(undefined)
    const timer = setTimeout(
      () =>
        api
          .catalog(filters, c.signal)
          .then(show)
          .catch((e) => {
            if (!c.signal.aborted) fail(message(e))
          }),
      180,
    )
    return () => {
      clearTimeout(timer)
      c.abort()
    }
  }, [filters])
  return (
    <section className="catalog">
      <h3>家具目錄</h3>
      <input
        placeholder="搜尋家具、空間或風格"
        maxLength={120}
        value={filters.q}
        onChange={(e) => set({ ...filters, q: e.target.value, offset: '0' })}
      />
      <div className="row">
        <select
          aria-label="家具空間"
          value={filters.room_group}
          onChange={(e) => set({ ...filters, room_group: e.target.value, offset: '0' })}
        >
          <option value="">所有空間</option>
          {facets?.roomGroups?.map((room) => (
            <option key={room}>{room}</option>
          ))}
        </select>
      </div>
      <p>拖到平面圖或按 ＋ 放入空間。參考尺寸為寬 × 深 × 高（mm），可在放入後調整。</p>
      {error && <p role="alert">{error}</p>}
      {page?.total === 0 && <p>找不到符合的家具。</p>}
      {page?.items.map((item, index) => (
        <Fragment key={item.id}>
          {(index === 0 || page.items[index - 1].roomGroup !== item.roomGroup) && <h4>{item.roomGroup}</h4>}
          <article
            draggable
            onDragStart={(e) => {
              drag(item)
              e.dataTransfer.setData('text/plain', item.id)
            }}
            onDragEnd={() => drag(null)}
          >
            <button title={'放入 ' + item.nameZh} onClick={() => place(item)}>
              <Plus />
            </button>
            <svg
              aria-hidden="true"
              width="46"
              height="46"
              viewBox={`-20 -20 ${item.widthMm + 40} ${item.depthMm + 40}`}
              stroke="#866646"
              strokeWidth="1"
            >
              <g transform={`scale(${item.widthMm / 100} ${item.depthMm / 100})`}>
                <rect width="100" height="100" fill="#f4d7ad" vectorEffect="non-scaling-stroke" />
                <SymbolLines kind={primitiveFor(item.model)} />
              </g>
            </svg>
            <strong>{item.nameZh}</strong>
            <div>
              {item.widthMm} × {item.depthMm} × {item.heightMm}
            </div>
            {item.styleTags.length > 0 && <small>{item.styleTags.join('・')}</small>}
          </article>
        </Fragment>
      ))}
      {page && page.total > page.limit && (
        <div className="row">
          {[-1, 1].map((i) => (
            <button
              key={i}
              disabled={i < 0 ? !page.offset : page.offset + page.limit >= page.total}
              onClick={() =>
                set({
                  ...filters,
                  offset: String(page.offset + i * page.limit),
                })
              }
            >
              {i < 0 ? '上一頁' : '下一頁'}
            </button>
          ))}
        </div>
      )}
    </section>
  )
}
