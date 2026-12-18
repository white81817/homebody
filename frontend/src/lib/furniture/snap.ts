import { type P, add, dot, sub, rightNormal, scale } from '../plan/geom'
import { pt, wallDir, wallLength } from '../plan/derive'
import type { FurnitureInstance as Item, Wall, PlanV1, CatalogItem } from '../plan/types.gen'

export function angle(deg: number, free = false) {
  const a = free ? deg : Math.round(deg / 15) * 15
  return ((a % 360) + 360) % 360
}
function across(deg: number): P {
  const a = (deg * Math.PI) / 180
  return [Math.cos(a), Math.sin(a)]
}
function place(f: Item, p: P, rotation: number): Item {
  return { ...f, at: { x: Math.round(p[0]), y: Math.round(p[1]) }, rotation }
}
export function snap(f: Item, p: P, walls: Wall[], free = false) {
  let best = place(f, p, f.rotation)
  if (free) return best
  let min = 151
  for (const w of walls) {
    const u = wallDir(w)
    const v = sub(p, pt(w.a))
    const t = dot(v, u)
    if (t < 0 || t > wallLength(w)) continue
    const d = dot(v, rightNormal(u))
    const normal = scale(rightNormal(u), d >= 0 ? 1 : -1)
    if (dot(normal, rightNormal(across(f.rotation))) < Math.cos(Math.PI / 12) - 1e-8) continue
    const gap = Math.abs(d) - (w.thickness + f.size.d) / 2
    if (Math.abs(gap) > 150 || Math.abs(gap) >= min) continue
    min = Math.abs(gap)
    best = place(
      f,
      sub(p, scale(normal, gap)),
      angle((Math.atan2(-normal[0], normal[1]) * 180) / Math.PI, true),
    )
  }
  return best
}
// Separating axes of both oriented rectangles. Touching the wall face is OK.
export function clashes(f: Item, walls: Wall[]) {
  const u = across(f.rotation),
    v = rightNormal(u)
  return walls.some((w) => {
    const a = wallDir(w),
      b = rightNormal(a)
    const delta = sub(pt(f.at), scale(add(pt(w.a), pt(w.b)), 0.5))
    return [u, v, a, b].every(
      (n) =>
        2 * Math.abs(dot(delta, n)) + 2 <
        f.size.w * Math.abs(dot(u, n)) +
          f.size.d * Math.abs(dot(v, n)) +
          wallLength(w) * Math.abs(dot(a, n)) +
          w.thickness * Math.abs(dot(b, n)),
    )
  })
}
export function replaceItem(plan: PlanV1, f: Item) {
  return { ...plan, furniture: plan.furniture?.map((old) => (old.id === f.id ? f : old)) }
}
// Wall-hung pieces start above the floor. Their catalogue height is the body only.
export function lift(item: CatalogItem) {
  const mm = item.model.kind === 'parametric' ? item.model.params?.lift : 0
  return typeof mm === 'number' && mm > 0 ? Math.round(mm) : 0
}
export function instance(item: CatalogItem, p: P, walls: Wall[]): Item {
  return snap(
    {
      id: 'f' + crypto.randomUUID(),
      catalogId: item.id,
      label: item.nameZh.slice(0, 120),
      size: { w: item.widthMm, h: item.heightMm, d: item.depthMm },
      elevation: lift(item),
      at: { x: 0, y: 0 },
      rotation: 0,
    },
    p,
    walls,
  )
}
