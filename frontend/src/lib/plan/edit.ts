/**
 * Pure plan edits used by the 2D correction editor. Every function returns a new plan that
 * has been re-derived (walls split at junctions, openings re-hosted, rooms re-derived), or the
 * input plan unchanged when the edit would make it structurally invalid (e.g. a wall < 100 mm).
 */
import type { Opening, PlanV1, Room, Wall } from './types.gen'
import { type P, add, dist, dot, scale, signedArea, sub } from './geom'
import {
  MIN_WALL_MM,
  derivePlan,
  nextId,
  openingFromAbs,
  openingToAbs,
  pt,
  wallDir,
  wallLength,
} from './derive'
import { roomTypeFor } from './roomTypes'

export type OpeningType = Opening['type']

const toPt = (p: P) => ({ x: Math.round(p[0]), y: Math.round(p[1]) })
const same = (a: { x: number; y: number }, b: P) => a.x === b[0] && a.y === b[1]

function commit(plan: PlanV1): PlanV1 {
  const next = derivePlan(plan).plan
  if (!next.extraction?.warnings?.some((w) => w.code === 'DASHED_PARTITIONS_REVIEW')) return next
  const refs = (next.walls ?? [])
    .filter((w) => w.needsReview)
    .slice(0, 50)
    .map((w) => w.id)
  const warnings = next.extraction.warnings.flatMap((w) =>
    w.code !== 'DASHED_PARTITIONS_REVIEW' ? [w] : refs.length ? [{ ...w, refs }] : [],
  )
  return { ...next, extraction: { ...next.extraction, warnings } }
}

/** Replace walls, keeping each opening at its absolute position on its (possibly moved) wall. */
function withWalls(plan: PlanV1, walls: Wall[]): PlanV1 {
  const before = new Map((plan.walls ?? []).map((w) => [w.id, w]))
  const after = new Map(walls.map((w) => [w.id, w]))
  const openings: Opening[] = []
  for (const o of plan.openings ?? []) {
    const w0 = before.get(o.wallId)
    const w1 = after.get(o.wallId)
    if (!w0 || !w1) continue
    // Translating a whole host moves its jambs and swing with it. A
    // shortened or pivoted neighbour instead needs an absolute re-projection.
    const translated=w1.a.x-w0.a.x===w1.b.x-w0.b.x && w1.a.y-w0.a.y===w1.b.y-w0.b.y
    openings.push(translated?o:openingFromAbs(o, openingToAbs(o, w0), w1))
  }
  return { ...plan, walls, openings }
}

/** Move a node: every wall endpoint at `from` moves to `to` (connected walls stay connected). */
export function moveNode(plan: PlanV1, from: P, to: P): PlanV1 {
  const target: P = [Math.round(to[0]), Math.round(to[1])]
  const walls = (plan.walls ?? []).map((w) => {
    let next = w
    if (same(w.a, from)) next = { ...next, a: toPt(target) }
    if (same(w.b, from)) next = { ...next, b: toPt(target) }
    return next
  })
  if (walls.some((w) => wallLength(w) < MIN_WALL_MM)) return plan
  return commit(withWalls(plan, walls))
}

/** Translate a whole wall (and the endpoints of walls connected to it). */
export function moveWall(plan: PlanV1, wallId: string, delta: P): PlanV1 {
  const w = (plan.walls ?? []).find((x) => x.id === wallId)
  if (!w) return plan
  const a = pt(w.a)
  const b = pt(w.b)
  const d: P = [Math.round(delta[0]), Math.round(delta[1])]
  const walls = (plan.walls ?? []).map((x) => {
    let next = x
    if (same(x.a, a)) next = { ...next, a: toPt(add(a, d)) }
    else if (same(x.a, b)) next = { ...next, a: toPt(add(b, d)) }
    if (same(x.b, a)) next = { ...next, b: toPt(add(a, d)) }
    else if (same(x.b, b)) next = { ...next, b: toPt(add(b, d)) }
    return next
  })
  if (walls.some((x) => wallLength(x) < MIN_WALL_MM)) return plan
  return commit(withWalls(plan, walls))
}

export function addWall(
  plan: PlanV1,
  a: P,
  b: P,
  opts: { thickness?: number; kind?: Wall['kind'] } = {},
): PlanV1 {
  if (dist(a, b) < MIN_WALL_MM) return plan
  const ids = [...(plan.walls ?? []).map((w) => w.id), ...(plan.openings ?? []).map((o) => o.id)]
  const wall: Wall = {
    id: nextId('w', ids)(),
    a: toPt(a),
    b: toPt(b),
    thickness: opts.thickness ?? 120,
    kind: opts.kind ?? 'partition',
  }
  return commit({ ...plan, walls: [...(plan.walls ?? []), wall] })
}

export function deleteWall(plan: PlanV1, wallId: string): PlanV1 {
  return commit({
    ...plan,
    walls: (plan.walls ?? []).filter((w) => w.id !== wallId),
    openings: (plan.openings ?? []).filter((o) => o.wallId !== wallId),
  })
}

export function updateWall(
  plan: PlanV1,
  wallId: string,
  patch: Partial<Pick<Wall, 'thickness' | 'kind' | 'height' | 'needsReview'>>,
): PlanV1 {
  const walls = (plan.walls ?? []).map((w) => (w.id === wallId ? { ...w, ...patch } : w))
  return commit({ ...plan, walls })
}

export const OPENING_DEFAULTS: Record<OpeningType, { width: number; height: number; sill: number }> = {
  door: { width: 900, height: 2100, sill: 0 },
  sliding_door: { width: 1800, height: 2100, sill: 0 },
  window: { width: 1200, height: 1400, sill: 900 },
  opening: { width: 900, height: 2100, sill: 0 },
}

export const OPENING_LABELS: Record<OpeningType, string> = {
  door: '門',
  sliding_door: '推拉門',
  window: '窗',
  opening: '開口（無門）',
}

/** Add an opening centred at `centerT` mm along the wall from wall.a. */
export function addOpening(plan: PlanV1, wallId: string, type: OpeningType, centerT: number): { plan: PlanV1; id?: string } {
  const w = (plan.walls ?? []).find((x) => x.id === wallId)
  if (!w) return { plan }
  const L = Math.floor(wallLength(w))
  const def = OPENING_DEFAULTS[type]
  const width = Math.min(def.width, L)
  const offset = Math.max(0, Math.min(L - width, Math.round((centerT - width / 2) / 10) * 10))
  const ids = [...(plan.walls ?? []).map((x) => x.id), ...(plan.openings ?? []).map((o) => o.id)]
  const id = nextId('o', ids)()
  const height = type === 'window' ? def.height : (plan.defaults?.doorHeight ?? def.height)
  const o: Opening = { id, wallId, type, offset, width, height, sill: def.sill, assumed: ['height', 'sill'] }
  return { plan: commit({ ...plan, openings: [...(plan.openings ?? []), o] }), id }
}

export function updateOpening(plan: PlanV1, id: string, patch: Partial<Opening>): PlanV1 {
  const walls = new Map((plan.walls ?? []).map((w) => [w.id, w]))
  const openings = (plan.openings ?? []).map((o) => {
    if (o.id !== id) return o
    const next: Opening = { ...o, ...patch }
    // a user-entered value is no longer an assumption
    const confirmed = (['height', 'sill', 'width', 'swing'] as const).filter((k) => k in patch)
    if (confirmed.length) next.assumed = (o.assumed ?? []).filter((k) => !confirmed.includes(k))
    const w = walls.get(next.wallId)
    if (w) {
      const L = Math.floor(wallLength(w))
      next.width = Math.max(1, Math.min(Math.round(next.width), L))
      next.offset = Math.max(0, Math.min(Math.round(next.offset), L - next.width))
    }
    if (next.type !== 'door') delete next.swing
    return next
  })
  return { ...plan, openings }
}

/** Move an opening so its centre sits at the projection of `p`, re-hosting to `wallId` if given. */
export function moveOpeningTo(plan: PlanV1, id: string, p: P, wallId?: string): PlanV1 {
  const o = (plan.openings ?? []).find((x) => x.id === id)
  if (!o) return plan
  const host = (plan.walls ?? []).find((w) => w.id === (wallId ?? o.wallId))
  if (!host) return plan
  const t = dot(sub(p, pt(host.a)), wallDir(host))
  const L = Math.floor(wallLength(host))
  const width = Math.min(o.width, L)
  const offset = Math.max(0, Math.min(L - width, Math.round((t - width / 2) / 10) * 10))
  let swing = o.swing
  if (swing && host.id !== o.wallId) swing = undefined
  const next: Opening = { ...o, wallId: host.id, offset, width, swing }
  if (!next.swing) delete next.swing
  return { ...plan, openings: (plan.openings ?? []).map((x) => (x.id === id ? next : x)) }
}

export function deleteOpening(plan: PlanV1, id: string): PlanV1 {
  return { ...plan, openings: (plan.openings ?? []).filter((o) => o.id !== id) }
}

export function updateRoom(plan: PlanV1, id: string, patch: Partial<Pick<Room, 'name' | 'type' | 'ceilingHeight'>>): PlanV1 {
  const rooms = (plan.rooms ?? []).map((r) => {
    if (r.id !== id) return r
    const next = { ...r, ...patch }
    if (patch.name !== undefined && patch.type === undefined) {
      const guess = roomTypeFor(patch.name)
      if (guess !== 'other') next.type = guess
    }
    if (next.ceilingHeight == null) delete next.ceilingHeight
    return next
  })
  return { ...plan, rooms }
}

const SCALE_WARNINGS = new Set([
  'SCALE_ASSUMED',
  'SCALE_INCONSISTENT',
  'SCALE_SINGLE_AXIS',
  'UNITS_AMBIGUOUS',
])

/**
 * Two-point calibration in plan coordinates: the distance a→b is really `lengthMm`.
 * Scales every plan coordinate about the plan origin (so the image registration stays exact:
 * origin px is fixed, mm/px scales by the same factor). Wall thickness scales too (it was
 * measured in pixels), clamped to 50–600 mm.
 */
export function calibrate(plan: PlanV1, a: P, b: P, lengthMm: number): PlanV1 {
  const measured = dist(a, b)
  if (measured < 1 || lengthMm < 100) return plan
  return rescale(plan, lengthMm / measured, 'user_calibration')
}

export const PING_M2 = 3.305785

export function interiorArea(plan: PlanV1, roomIds?: string[]) {
  const rooms = (plan.rooms ?? []).filter(
    (r) =>
      r.type !== 'balcony' &&
      !(r.type === 'utility' && /陽[台臺]/.test(r.name)) &&
      (!roomIds?.length || roomIds.includes(r.id)),
  )
  if (roomIds?.length && rooms.length !== roomIds.length) return 0
  return rooms.reduce((sum, r) => sum + Math.abs(signedArea(r.polygon.map(pt))) / 1e6, 0)
}

export function calibrateArea(plan: PlanV1, targetM2: number, roomIds?: string[]) {
  const measured = interiorArea(plan, roomIds)
  if (!measured) return plan
  return rescale(plan, Math.sqrt(targetM2 / measured), 'user_area')
}

function rescale(plan: PlanV1, k: number, method: 'user_calibration' | 'user_area'): PlanV1 {
  if (!Number.isFinite(k) || k <= 0) return plan
  const sp = (p: { x: number; y: number }) => ({ x: Math.round(p.x * k), y: Math.round(p.y * k) })
  const walls = (plan.walls ?? []).map((w) => ({
    ...w,
    a: sp(w.a),
    b: sp(w.b),
    thickness: Math.max(50, Math.min(600, Math.round(w.thickness * k))),
  }))
  const openings = (plan.openings ?? []).map((o) => ({
    ...o,
    offset: Math.round(o.offset * k),
    width: Math.max(1, Math.round(o.width * k)),
  }))
  const rooms = (plan.rooms ?? []).map((r) => ({
    ...r,
    polygon: r.polygon.map(sp),
    labelAt: r.labelAt ? sp(r.labelAt) : r.labelAt,
  }))
  const columns = (plan.columns ?? []).map((c) => ({ ...c, polygon: c.polygon.map(sp) }))
  const annotations = (plan.annotations ?? []).map((d) => {
    const na = sp(d.a)
    const nb = sp(d.b)
    const m = dist(pt(na), pt(nb))
    return {
      ...d,
      a: na,
      b: nb,
      residualPct: d.valueMm > 0 ? Math.round(((d.valueMm - m) / d.valueMm) * 10000) / 100 : d.residualPct,
    }
  })
  const next: PlanV1 = { ...plan, walls, openings, rooms, columns, annotations }
  if (plan.furniture) next.furniture = plan.furniture.map((f) => ({ ...f, at: sp(f.at) }))
  if (plan.scan?.unplacedOpenings)
    next.scan = {
      ...plan.scan,
      unplacedOpenings: plan.scan.unplacedOpenings.map((o) => ({ ...o, a: sp(o.a), b: sp(o.b) })),
    }
  if (plan.source) {
    next.source = {
      ...plan.source,
      transform: { ...plan.source.transform, mmPerPx: plan.source.transform.mmPerPx * k },
      scaleMethod: method,
      scaleConfidence: 1,
    }
  } else next.scaleConfirmation = method
  if (plan.extraction) {
    next.extraction = {
      ...plan.extraction,
      needsCalibration: false,
      warnings: (plan.extraction.warnings ?? []).filter((w) => !SCALE_WARNINGS.has(w.code)),
    }
  }
  if (
    walls.some((w) => wallLength(w) < MIN_WALL_MM) ||
    openings.some((o) => o.width > 20000 || o.offset > 1000000) ||
    (next.source?.transform.mmPerPx ?? 0) > 10000 ||
    [
      ...walls.flatMap((w) => [w.a, w.b]),
      ...columns.flatMap((c) => c.polygon),
      ...annotations.flatMap((a) => [a.a, a.b]),
      ...(next.furniture ?? []).map((f) => f.at),
      ...(next.scan?.unplacedOpenings ?? []).flatMap((o) => [o.a, o.b]),
    ].some((p) => Math.max(Math.abs(p.x), Math.abs(p.y)) > 1000000)
  )
    return plan
  const derived = commit(next)
  return derived.walls?.length === plan.walls?.length ? derived : plan
}

/** Snap helpers for the editor. */
export function snapToGrid(p: P, grid = 10): P {
  return [Math.round(p[0] / grid) * grid, Math.round(p[1] / grid) * grid]
}

export function allNodes(plan: PlanV1): P[] {
  const m = new Map<string, P>()
  for (const w of plan.walls ?? []) {
    m.set(`${w.a.x},${w.a.y}`, pt(w.a))
    m.set(`${w.b.x},${w.b.y}`, pt(w.b))
  }
  return [...m.values()]
}

/**
 * Snap a cursor position: existing nodes within `tol`, else onto a wall centreline within
 * `tol`, else orthogonal to `anchor` (if given) and the 10 mm grid.
 */
export function snapPoint(plan: PlanV1, p: P, tol: number, anchor?: P, exclude?: P): P {
  let best: { d: number; q: P } | null = null
  for (const n of allNodes(plan)) {
    if (exclude && n[0] === exclude[0] && n[1] === exclude[1]) continue
    const d = dist(n, p)
    if (d <= tol && (!best || d < best.d)) best = { d, q: n }
  }
  if (best) return best.q
  let q = snapToGrid(p)
  if (anchor) {
    if (Math.abs(q[0] - anchor[0]) < tol) q = [anchor[0], q[1]]
    if (Math.abs(q[1] - anchor[1]) < tol) q = [q[0], anchor[1]]
  }
  for (const w of plan.walls ?? []) {
    const a = pt(w.a)
    if ((exclude && same(w.a, exclude)) || (exclude && same(w.b, exclude))) continue
    const d = wallDir(w)
    const t = dot(sub(q, a), d)
    if (t < 0 || t > wallLength(w)) continue
    const proj = add(a, scale(d, t))
    if (dist(proj, q) <= tol) {
      return [Math.round(proj[0]), Math.round(proj[1])]
    }
  }
  return q
}
