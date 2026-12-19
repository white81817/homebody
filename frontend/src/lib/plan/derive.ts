/**
 * Derived geometry after import — the single engine used by the editor, sheets and walk.
 *
 * Mirrors the backend import pipeline (backend/app/plan/rooms.py + the split step of
 * rectify.py) so a plan derived here and one derived in Python agree. Golden tests in
 * src/lib/plan/derive.test.ts run against backend/fixtures/sample_2r2l.expected.json and
 * the room cases from backend/tests/test_rooms.py.
 *
 *  normalizeWalls: split walls at every junction (T/X), drop duplicates and < 100 mm pieces,
 *                  re-host openings onto the pieces (absolute positions preserved).
 *  findFaces:      bounded-face traversal + per-wall half-thickness inset (clear polygons).
 *  deriveRooms:    faces → rooms; names/types/heights carry over via label anchors.
 */
import type { Opening, PlanV1, Room, RoomEdge, Wall } from './types.gen'
import {
  type P,
  add,
  cross,
  dist,
  dot,
  interiorPoint,
  isSimplePolygon,
  lineIntersection,
  pointInPolygon,
  pyRound,
  rightNormal,
  scale,
  segmentIntersection,
  signedArea,
  sub,
  unit,
} from './geom'

export const MIN_WALL_MM = 100

export const pt = (p: { x: number; y: number }): P => [p.x, p.y]
export const wallLength = (w: Wall): number => dist(pt(w.a), pt(w.b))
export const wallDir = (w: Wall): P => unit(sub(pt(w.b), pt(w.a)))

export function nextId(prefix: string, used: Iterable<string>): () => string {
  let max = 0
  for (const id of used) {
    const m = new RegExp(`^${prefix}(\\d+)$`).exec(id)
    if (m) max = Math.max(max, Number(m[1]))
  }
  return () => `${prefix}${++max}`
}

// ---------------------------------------------------------------------------
// Openings in absolute coordinates (so they survive wall edits)

export interface OpeningAbs {
  p0: P
  p1: P
  hinge?: P
  /** A point on the side the leaf swings toward. */
  swingToward?: P
}

export function openingJambs(o: Opening, w: Wall): [P, P] {
  const a = pt(w.a)
  const d = wallDir(w)
  return [add(a, scale(d, o.offset)), add(a, scale(d, o.offset + o.width))]
}

export function openingToAbs(o: Opening, w: Wall): OpeningAbs {
  const [p0, p1] = openingJambs(o, w)
  const abs: OpeningAbs = { p0, p1 }
  if (o.swing) {
    abs.hinge = o.swing.hinge === 'a' ? p0 : p1
    const n = rightNormal(wallDir(w)) // right side of a→b
    const k = o.swing.side === 'right' ? 500 : -500
    const mid = scale(add(p0, p1), 0.5)
    abs.swingToward = add(mid, scale(n, k))
  }
  return abs
}

/** Re-project an absolute opening onto a wall; clamps into the wall. */
export function openingFromAbs(o: Opening, abs: OpeningAbs, w: Wall): Opening {
  const a = pt(w.a)
  const d = wallDir(w)
  const L = wallLength(w)
  const t0 = dot(sub(abs.p0, a), d)
  const t1 = dot(sub(abs.p1, a), d)
  let width = Math.max(1, Math.round(Math.abs(t1 - t0)))
  width = Math.min(width, Math.floor(L))
  let offset = Math.round(Math.min(t0, t1))
  offset = Math.max(0, Math.min(offset, Math.floor(L) - width))
  const next: Opening = { ...o, wallId: w.id, offset, width }
  if (o.swing && abs.hinge && abs.swingToward) {
    const th = dot(sub(abs.hinge, a), d)
    const hinge = Math.abs(th - offset) <= Math.abs(th - (offset + width)) ? 'a' : 'b'
    const side = cross(d, sub(abs.swingToward, a)) < 0 ? 'left' : 'right'
    next.swing = { hinge, side }
  }
  return next
}

// ---------------------------------------------------------------------------
// normalizeWalls

const key = (p: P) => `${p[0]},${p[1]}`

export interface NormalizeResult {
  plan: PlanV1
  droppedShort: number
}

/**
 * Split walls at every junction so walls only meet at endpoints, drop zero/short pieces and
 * exact duplicates, and re-host openings. Piece ids: the piece starting at wall.a keeps the
 * original id; other pieces get fresh ids.
 */
export function normalizeWalls(plan: PlanV1): NormalizeResult {
  const walls = (plan.walls ?? []).map((w) => ({
    ...w,
    a: { x: Math.round(w.a.x), y: Math.round(w.a.y) },
    b: { x: Math.round(w.b.x), y: Math.round(w.b.y) },
  }))
  const openings = plan.openings ?? []
  const byId = new Map(walls.map((w) => [w.id, w]))
  const absById = new Map<string, OpeningAbs>()
  for (const o of openings) {
    const w = (plan.walls ?? []).find((x) => x.id === o.wallId)
    if (w) absById.set(o.id, openingToAbs(o, w))
  }

  // 1. stations
  const stations: P[][] = walls.map(() => [])
  for (let i = 0; i < walls.length; i++) {
    const a = pt(walls[i].a)
    const b = pt(walls[i].b)
    for (let j = i + 1; j < walls.length; j++) {
      const c = pt(walls[j].a)
      const d = pt(walls[j].b)
      const x = segmentIntersection(a, b, c, d, 1e-9)
      if (!x) continue
      const q: P = [pyRound(x[0]), pyRound(x[1])]
      if (key(q) !== key(a) && key(q) !== key(b)) stations[i].push(q)
      if (key(q) !== key(c) && key(q) !== key(d)) stations[j].push(q)
    }
  }
  const newId = nextId('w', [...walls.map((w) => w.id), ...openings.map((o) => o.id)])
  let droppedShort = 0
  const pieces: { wall: Wall; origin: string }[] = []
  walls.forEach((w, i) => {
    const a = pt(w.a)
    const d = sub(pt(w.b), a)
    const uniq = new Map<string, P>()
    for (const p of [a, pt(w.b), ...stations[i]]) uniq.set(key(p), p)
    const sorted = [...uniq.values()].sort((p, q) => dot(sub(p, a), d) - dot(sub(q, a), d))
    let first = true
    for (let k = 0; k + 1 < sorted.length; k++) {
      const p = sorted[k]
      const q = sorted[k + 1]
      if (dist(p, q) < MIN_WALL_MM) {
        droppedShort++
        continue
      }
      const id = first ? w.id : newId()
      first = false
      pieces.push({ wall: { ...w, id, a: { x: p[0], y: p[1] }, b: { x: q[0], y: q[1] } }, origin: w.id })
    }
  })

  // 2. duplicates (same endpoints, either direction): keep the first, merge kind/thickness
  const rank = { partition: 0, interior: 1, exterior: 2 } as const
  const kept = new Map<string, { wall: Wall; origin: string; aliases: string[] }>()
  for (const p of pieces) {
    const ka = key(pt(p.wall.a))
    const kb = key(pt(p.wall.b))
    const k = ka < kb ? `${ka}|${kb}` : `${kb}|${ka}`
    const prev = kept.get(k)
    if (!prev) {
      kept.set(k, { ...p, aliases: [p.origin] })
      continue
    }
    prev.wall = {
      ...prev.wall,
      ...(p.wall.needsReview ? { style: 'dashed' as const, needsReview: true } : {}),
      thickness: Math.max(prev.wall.thickness, p.wall.thickness),
      kind: rank[p.wall.kind] > rank[prev.wall.kind] ? p.wall.kind : prev.wall.kind,
    }
    prev.aliases.push(p.origin)
  }
  const finalWalls = [...kept.values()]

  // 3. re-host openings: prefer a piece of the original wall containing the opening midpoint
  const nextOpenings: Opening[] = []
  for (const o of openings) {
    const abs = absById.get(o.id)
    if (!abs || !byId.has(o.wallId)) continue
    const mid = scale(add(abs.p0, abs.p1), 0.5)
    let best: { w: Wall; d: number } | null = null
    for (const f of finalWalls) {
      if (!f.aliases.includes(o.wallId)) continue
      const a = pt(f.wall.a)
      const dir = wallDir(f.wall)
      const t = dot(sub(mid, a), dir)
      const L = wallLength(f.wall)
      const off = Math.abs(cross(dir, sub(mid, a)))
      const outside = t < 0 ? -t : t > L ? t - L : 0
      const score = outside + off
      if (!best || score < best.d) best = { w: f.wall, d: score }
    }
    if (best) nextOpenings.push(openingFromAbs(o, abs, best.w))
  }

  return {
    plan: { ...plan, walls: finalWalls.map((f) => f.wall), openings: nextOpenings },
    droppedShort,
  }
}

// ---------------------------------------------------------------------------
// findFaces (port of backend/app/plan/rooms.py)

export interface GraphWall {
  id: string
  a: P
  b: P
  thickness: number
}

export interface Face {
  centerline: P[]
  wallIds: string[]
  clear: P[]
  clearEdges: (RoomEdge | null)[]
  collapsed: boolean
}

export interface FaceResult {
  faces: Face[]
  danglingWallIds: string[]
}

export function findFaces(walls: GraphWall[]): FaceResult {
  const edges = new Map<string, GraphWall>()
  const ekey = (u: P, v: P) => {
    const ku = key(u)
    const kv = key(v)
    return ku < kv ? `${ku}|${kv}` : `${kv}|${ku}`
  }
  const nodes = new Map<string, P>()
  for (const w of walls) {
    if (key(w.a) === key(w.b)) continue
    const k = ekey(w.a, w.b)
    if (!edges.has(k)) edges.set(k, w)
    nodes.set(key(w.a), w.a)
    nodes.set(key(w.b), w.b)
  }
  const adj = new Map<string, Set<string>>()
  for (const w of edges.values()) {
    const u = key(w.a)
    const v = key(w.b)
    if (!adj.has(u)) adj.set(u, new Set())
    if (!adj.has(v)) adj.set(v, new Set())
    adj.get(u)!.add(v)
    adj.get(v)!.add(u)
  }

  // 1. prune dangling edges
  const dangling: string[] = []
  const stack = [...adj.entries()].filter(([, nb]) => nb.size === 1).map(([n]) => n)
  while (stack.length) {
    const n = stack.pop()!
    const nb = adj.get(n)
    if (!nb || nb.size !== 1) continue
    const [m] = [...nb]
    dangling.push(edges.get(ekey(nodes.get(n)!, nodes.get(m)!))!.id)
    nb.delete(m)
    adj.get(m)!.delete(n)
    adj.delete(n)
    if (adj.get(m)!.size === 1) stack.push(m)
    else if (adj.get(m)!.size === 0) adj.delete(m)
  }

  // 2. angular order
  const order = new Map<string, string[]>()
  for (const [n, nbs] of adj) {
    const [nx, ny] = nodes.get(n)!
    order.set(
      n,
      [...nbs].sort((p, q) => {
        const [px, py] = nodes.get(p)!
        const [qx, qy] = nodes.get(q)!
        return Math.atan2(py - ny, px - nx) - Math.atan2(qy - ny, qx - nx)
      }),
    )
  }

  // 3. trace faces (deterministic start order like Python's sorted(tuple))
  const sortedNodes = [...order.keys()].sort((p, q) => {
    const [px, py] = nodes.get(p)!
    const [qx, qy] = nodes.get(q)!
    return px - qx || py - qy
  })
  const visited = new Set<string>()
  const faces: Face[] = []
  for (const u of sortedNodes) {
    for (const v of order.get(u)!) {
      if (visited.has(`${u}>${v}`)) continue
      const cycle: string[] = []
      let a = u
      let b = v
      let guard = 0
      while (!visited.has(`${a}>${b}`)) {
        visited.add(`${a}>${b}`)
        cycle.push(a)
        const nbs = order.get(b)!
        const i = nbs.indexOf(a)
        const nxt = nbs[(i - 1 + nbs.length) % nbs.length]
        a = b
        b = nxt
        if (++guard > 100_000) throw new Error('face traversal did not terminate')
      }
      const pts = cycle.map((c) => nodes.get(c)!)
      if (signedArea(pts) <= 0) continue
      const wallIds = pts.map((p, i) => edges.get(ekey(p, pts[(i + 1) % pts.length]))!.id)
      faces.push({ centerline: pts, wallIds, clear: [], clearEdges: [], collapsed: false })
    }
  }
  const byId = new Map(walls.map((w) => [w.id, w]))
  for (const f of faces) inset(f, byId)
  return { faces, danglingWallIds: [...new Set(dangling)].sort() }
}

function inset(face: Face, walls: Map<string, GraphWall>): void {
  const pts = face.centerline
  const n = pts.length
  const dirs: P[] = []
  const halves: number[] = []
  const sides: ('left' | 'right')[] = []
  for (let i = 0; i < n; i++) {
    const p = pts[i]
    const q = pts[(i + 1) % n]
    dirs.push(unit(sub(q, p)))
    const w = walls.get(face.wallIds[i])!
    halves.push(w.thickness / 2)
    const same = key(p) === key(w.a) && key(q) === key(w.b)
    sides.push(same ? 'right' : 'left')
  }
  const offsetPoint = (i: number, base: P): P => add(base, scale(rightNormal(dirs[i]), halves[i]))

  const corners: P[][] = []
  for (let i = 0; i < n; i++) {
    const prev = (i - 1 + n) % n
    const d0 = dirs[prev]
    const d1 = dirs[i]
    const c = cross(d0, d1)
    if (Math.abs(c) < 1e-9) {
      const p0 = offsetPoint(prev, pts[i])
      const p1 = offsetPoint(i, pts[i])
      if (dot(d0, d1) > 0 && Math.abs(halves[prev] - halves[i]) < 1e-6) corners.push([p1])
      else corners.push([p0, p1])
    } else {
      const x = lineIntersection(offsetPoint(prev, pts[prev]), d0, offsetPoint(i, pts[i]), d1)!
      corners.push([x])
    }
  }
  const clear: P[] = []
  const clearEdges: (RoomEdge | null)[] = []
  for (let i = 0; i < n; i++) {
    const cps = corners[i]
    cps.forEach((p, j) => {
      clear.push([pyRound(p[0]), pyRound(p[1])])
      if (j < cps.length - 1) clearEdges.push(null)
    })
    clearEdges.push({ wallId: face.wallIds[i], side: sides[i] })
  }
  const cleaned: P[] = []
  const cleanedEdges: (RoomEdge | null)[] = []
  clear.forEach((p, i) => {
    const e = clearEdges[i]
    if (cleaned.length && key(cleaned[cleaned.length - 1]) === key(p)) {
      cleanedEdges[cleanedEdges.length - 1] = e
      return
    }
    cleaned.push(p)
    cleanedEdges.push(e)
  })
  if (cleaned.length > 1 && key(cleaned[0]) === key(cleaned[cleaned.length - 1])) {
    cleaned.pop()
    cleanedEdges.pop()
  }
  face.clear = cleaned
  face.clearEdges = cleanedEdges
  face.collapsed = cleaned.length < 3 || signedArea(cleaned) <= 0 || !isSimplePolygon(cleaned)
}

// ---------------------------------------------------------------------------
// deriveRooms

export interface DeriveDiagnostics {
  danglingWallIds: string[]
  collapsedFaces: number
  droppedShort: number
  /** Rooms that disappeared (their label anchor is no longer in any closed face). */
  lostRooms: string[]
}

export function roomAnchor(r: Room): P {
  if (r.labelAt) return pt(r.labelAt)
  return interiorPoint(r.polygon.map(pt))
}

export function deriveRooms(plan: PlanV1): { plan: PlanV1; diagnostics: Omit<DeriveDiagnostics, 'droppedShort'> } {
  const walls = plan.walls ?? []
  const res = findFaces(walls.map((w) => ({ id: w.id, a: pt(w.a), b: pt(w.b), thickness: w.thickness })))
  const prev = plan.rooms ?? []
  const used = new Set<number>()
  const newRoomId = nextId('r', prev.map((r) => r.id))
  const matched: { face: Face; mine: number[] }[] = []
  let collapsedFaces = 0
  for (const f of res.faces) {
    if (f.collapsed) {
      collapsedFaces++
      continue
    }
    const mine: number[] = []
    prev.forEach((r, i) => {
      if (used.has(i)) return
      const at = roomAnchor(r)
      if (pointInPolygon(at, f.clear) || pointInPolygon(at, f.centerline)) mine.push(i)
    })
    mine.forEach((i) => used.add(i))
    matched.push({ face: f, mine })
  }
  const order = (m: { mine: number[] }) => (m.mine.length ? m.mine[0] : Number.MAX_SAFE_INTEGER)
  matched.sort((p, q) => order(p) - order(q))
  const rooms: Room[] = matched.map(({ face, mine }) => {
    const polygon = face.clear.map(([x, y]) => ({ x, y }))
    const edges = face.clearEdges
    if (mine.length) {
      const first = prev[mine[0]]
      const names = [...new Set(mine.map((i) => prev[i].name.trim()))]
      const pings = mine.map((i) => prev[i].areaPing).filter((v): v is number => v != null)
      const room: Room = {
        ...first,
        name: names.join('/').slice(0, 40),
        polygon,
        edges,
        labelAt: first.labelAt ?? toPt(roomAnchor(first)),
      }
      if (pings.length) room.areaPing = Math.round(pings.reduce((s, v) => s + v, 0) * 100) / 100
      return room
    }
    const at = interiorPoint(face.clear)
    return {
      id: newRoomId(),
      name: '未命名空間',
      type: 'other',
      polygon,
      edges,
      labelAt: toPt(at),
    }
  })
  const lostRooms = prev.filter((_, i) => !used.has(i)).map((r) => r.name)
  return {
    plan: { ...plan, rooms },
    diagnostics: { danglingWallIds: res.danglingWallIds, collapsedFaces, lostRooms },
  }
}

const toPt = (p: P) => ({ x: Math.round(p[0]), y: Math.round(p[1]) })

/** Normalize walls and re-derive rooms. Run after every committed edit, undo and load. */
export function derivePlan(plan: PlanV1): { plan: PlanV1; diagnostics: DeriveDiagnostics } {
  const n = normalizeWalls(plan)
  const d = deriveRooms(n.plan)
  return { plan: d.plan, diagnostics: { ...d.diagnostics, droppedShort: n.droppedShort } }
}
