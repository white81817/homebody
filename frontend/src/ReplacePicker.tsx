import { useEffect, useState } from 'react'
import type { CatalogItem, FurnitureInstance as Item, PlanV1, FurnitureSize } from './lib/plan/types.gen'
import { add, sub, scale, len, unit, rightNormal, dot, closestOnSegment, type P } from './lib/plan/geom'
import { pt, wallDir, wallLength } from './lib/plan/derive'
import { api } from './lib/api'
import { replaceItem } from './lib/furniture/snap'
import VisualThumb from './VisualThumb'

function box(center: P, u: P, w: number, d: number) {
  const x = scale(u, w / 2),
    y = scale(rightNormal(u), d / 2)
  return [add(add(center, x), y), add(sub(center, x), y), sub(sub(center, x), y), sub(add(center, x), y)]
}
function footprint(f: Item, size = f.size) {
  const a = (f.rotation * Math.PI) / 180
  return box(pt(f.at), [Math.cos(a), Math.sin(a)], size.w, size.d)
}
// Separating axes distinguish penetration from contact. Vertex-to-edge distances
// give true Euclidean clearance even for diagonal corner approaches.
function gap(a: P[], b: P[]) {
  let distance = Infinity,
    overlap = true
  for (const [p, q] of [
    [a, b],
    [b, a],
  ]) {
    for (let i = 0; i < p.length; i++) {
      const start = p[i],
        end = p[(i + 1) % p.length],
        axis = rightNormal(sub(end, start))
      const projection = (v: P) => dot(v, axis)
      if (Math.max(...p.map(projection)) <= Math.min(...q.map(projection)) + 1e-6) overlap = false
      for (const v of q) distance = Math.min(distance, closestOnSegment(v, start, end).d)
    }
  }
  return overlap ? -1 : distance
}
export function evaluateReplacementFit(plan: PlanV1, currentItem: Item, candidateSize: FurnitureSize) {
  const a = footprint(currentItem, candidateSize)
  let min = Infinity
  function check(b: P[]) {
    min = Math.min(min, gap(a, b))
  }
  for (const f of plan.furniture ?? []) if (f.id !== currentItem.id) check(footprint(f))
  // Imported polygons can lack corresponding wall records. Test a thin strip
  // outside each unhosted clear edge so flush contact remains a tight fit.
  const hosted = new Set(plan.walls?.map((w) => w.id))
  for (const room of plan.rooms ?? []) {
    room.polygon.forEach((v, i) => {
      if (hosted.has(room.edges?.[i]?.wallId ?? '')) return
      const start = pt(v),
        end = pt(room.polygon[(i + 1) % room.polygon.length])
      const u = unit(sub(end, start))
      check(box(sub(scale(add(start, end), 0.5), scale(rightNormal(u), 0.05)), u, len(sub(end, start)), 0.1))
    })
  }
  for (const w of plan.walls ?? []) {
    const u = wallDir(w)
    check(box(scale(add(pt(w.a), pt(w.b)), 0.5), u, wallLength(w), w.thickness))
    for (const o of plan.openings ?? []) {
      if (o.wallId !== w.id || o.type !== 'door') continue
      const center = add(pt(w.a), scale(u, o.offset + o.width / 2))
      const sign = o.swing?.side === 'left' ? -1 : o.swing ? 1 : 0
      check(
        box(
          add(center, scale(rightNormal(u), (sign * o.width) / 2)),
          u,
          o.width,
          sign ? o.width : 2 * o.width,
        ),
      )
    }
  }
  return min < 0 ? 'collision' : min < 650 - 1e-6 ? 'tight' : 'fit'
}
let cache: Promise<CatalogItem[]> | undefined
async function load() {
  const items: CatalogItem[] = []
  for (;;) {
    const page = await api.catalog({ limit: '100', offset: String(items.length) })
    items.push(...page.items)
    if (!page.items.length || items.length >= page.total) return items
  }
}
const badges = { fit: '尺寸剛好', tight: '走道偏窄', collision: '會碰牆／擋門' }
export default function ReplacePicker({
  plan,
  item,
  commit,
}: {
  plan: PlanV1
  item: Item
  commit: (p: PlanV1) => void
}) {
  const [items, set] = useState<CatalogItem[]>()
  useEffect(() => {
    cache ??= load().catch((e) => {
      cache = undefined
      throw e
    })
    cache.then(set, () => set([]))
  }, [])
  const active = items?.find((c) => c.id === item.catalogId)
  const rank = (c: CatalogItem) =>
    active && c.category === active.category ? 0 : active && c.roomGroup === active.roomGroup ? 1 : 2
  const sorted = items
    ?.slice()
    .sort(
      (a, b) => rank(a) - rank(b) || Math.abs(a.widthMm - item.size.w) - Math.abs(b.widthMm - item.size.w),
    )
  return (
    <div className="swap">
      <h3>圖片清單・原地換款</h3>
      {!items ? (
        '載入款式中…'
      ) : !items.length ? (
        '暫時無法載入款式。'
      ) : (
        <div className="visual-grid">
          {sorted
            ?.filter((c, i) => rank(c) === 0 || i < 6)
            .map((c) => {
              const size = { w: c.widthMm, d: c.depthMm, h: c.heightMm }
              const fit = evaluateReplacementFit(plan, item, size)
              return (
                <button
                  key={c.id}
                  aria-pressed={c === active}
                  onClick={() =>
                    commit(replaceItem(plan, { ...item, catalogId: c.id, label: c.nameZh, size }))
                  }
                >
                  <VisualThumb item={c} />
                  {c.nameZh}
                  <small>
                    {size.w} × {size.d} mm
                  </small>
                  <span className={fit}>{badges[fit]}</span>
                </button>
              )
            })}
        </div>
      )}
    </div>
  )
}
