import { useState, useEffect } from 'react'
import { ArrowUpRight, Plus } from 'lucide-react'
import { api, message } from './lib/api'
import type { CatalogPage, CatalogFacets, CatalogItem } from './lib/plan/types.gen'
const categories: Record<string, string> = {
  shelf: '層架',
  sofa: '沙發',
  table: '桌子',
  chair: '椅子',
  bed: '床',
  wardrobe: '衣櫃',
  lamp: '燈具',
  desk: '書桌',
  cabinet: '收納櫃',
}
export default function Catalog({
  place,
  drag,
}: {
  place: (item: CatalogItem) => void
  drag: (item: CatalogItem | null) => void
}) {
  const [filters, set] = useState({ q: '', category: '', style: '', offset: '0' })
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
        placeholder="搜尋名稱或品牌"
        maxLength={120}
        value={filters.q}
        onChange={(e) => set({ ...filters, q: e.target.value, offset: '0' })}
      />
      <div className="row">
        {(['style', 'category'] as const).map((k) => (
          <select
            key={k}
            aria-label={k === 'style' ? '風格' : '類別'}
            value={filters[k]}
            onChange={(e) => set({ ...filters, [k]: e.target.value, offset: '0' })}
          >
            <option value="">{k === 'style' ? '所有風格' : '所有類別'}</option>
            {(k === 'style' ? facets?.styles : facets?.categories)?.map((x) => (
              <option key={x} value={x}>
                {categories[x] ?? x}
              </option>
            ))}
          </select>
        ))}
      </div>
      <p>拖到平面圖或按 ＋ 放入空間。寬 × 深 × 高（mm）</p>
      {error && <p role="alert">{error}</p>}
      {page?.total === 0 && <p>找不到符合的家具。</p>}
      {page?.items.map((item) => (
        <article
          key={item.id}
          draggable
          onDragStart={(e) => {
            drag(item)
            e.dataTransfer.setData('text/plain', item.id)
          }}
          onDragEnd={() => drag(null)}
        >
          <button title={'放入 ' + item.nameOriginal} onClick={() => place(item)}>
            <Plus />
          </button>
          <strong>
            {item.nameOriginal} {item.nameZh}
          </strong>
          <div>
            {item.widthMm} × {item.depthMm} × {item.heightMm} NT$ {item.price.toLocaleString('zh-TW')}
          </div>
          <small>
            {!item.dimsVerified && '尺寸待確認 '}
            {!item.priceVerified && '價格待確認'}
          </small>
          <a href={item.productUrl} target="_blank" rel="noreferrer">
            前往商店
            <ArrowUpRight />
          </a>
        </article>
      ))}
      {page && page.total > page.limit && (
        <div className="row">
          {[-1, 1].map((i) => (
            <button
              key={i}
              disabled={i < 0 ? !page.offset : page.offset + page.limit >= page.total}
              onClick={() => set({ ...filters, offset: String(page.offset + i * page.limit) })}
            >
              {i < 0 ? '上一頁' : '下一頁'}
            </button>
          ))}
        </div>
      )}
    </section>
  )
}
