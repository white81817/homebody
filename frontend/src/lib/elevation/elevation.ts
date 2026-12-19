/**
 * Renderer-agnostic elevation drawings (立面圖), one per room wall face.
 *
 * Coordinates: x = mm from the viewer's left end of the face, y = mm above the finished floor.
 * Text is plain mm without a unit suffix (TW drawing convention); the title block says 單位：mm.
 */
import type { FurnitureInstance, Opening, PlanV1, Room } from '../plan/types.gen'
import { type P, pointInPolygon, add, dot, scale, sub } from '../plan/geom'
import { pt, wallDir } from '../plan/derive'
import { type WallFace, roomFaces } from './faces'

export interface ElevOpening {
  id: string
  type: Opening['type']
  label?: string
  x0: number
  x1: number
  sill: number
  head: number
  /** Hinge jamb as seen by the viewer (doors with a known swing). */
  hinge?: 'left' | 'right'
  /** True when the leaf swings toward the viewer (into this room). */
  swingsIn?: boolean
  assumed: string[]
}

/** Furniture outline projected on the face (F2; empty until the plan carries furniture). */
export interface ElevFurniture {
  id: string
  label: string
  x0: number
  x1: number
  y0: number
  y1: number
  /** Back of the item is against this face (≤ 300 mm) vs. a farther item seen in projection. */
  against: boolean
}

export interface Dim {
  orient: 'h' | 'v'
  /** Measured points along the dimension axis (x for 'h', y for 'v'). */
  from: number
  to: number
  /** Where the dimension line sits: y (for 'h', negative = below floor) or x (for 'v'). */
  at: number
  text: string
}

export interface ElevationDrawing {
  id: string
  roomId: string
  roomName: string
  letter: string
  title: string
  width: number
  height: number
  ceiling: number
  openings: ElevOpening[]
  furniture: ElevFurniture[]
  dims: Dim[]
  assumptions: string[]
  face: WallFace
}

/** Paper-independent dimension spacing in drawing mm (scaled by the sheet). */
export const DIM_GAP = 350

const OPENING_NAMES: Record<Opening['type'], string> = {
  door: '門',
  sliding_door: '推拉門',
  window: '窗',
  opening: '開口',
}

export function buildElevation(
  plan: PlanV1,
  room: Room,
  face: WallFace,
  furniture: FurnitureInstance[] = plan.furniture ?? [],
): ElevationDrawing {
  const ceiling = room.ceilingHeight ?? plan.defaults?.ceilingHeight ?? 2800
  const walls = new Map((plan.walls ?? []).map((w) => [w.id, w]))
  const assumptions: string[] = []
  const hosts = face.spans.map((s) => walls.get(s.wallId))
  const defaultHeight = plan.defaults?.wallHeight ?? 3000
  const heights = hosts.map((w) => w?.height ?? defaultHeight)
  const height = heights.length ? Math.max(...heights) : defaultHeight
  if (new Set(heights).size > 1) assumptions.push('分段牆高不同，外框標示最高點')
  if (hosts.some((w) => w?.height == null)) assumptions.push(`預設牆高 ${defaultHeight}`)
  if (room.ceilingHeight == null) assumptions.push(`天花板高度 ${ceiling}（預設值）`)
  assumptions.push('牆厚 ' + [...new Set(hosts.map((w) => w?.thickness))].join('、') + '，請複核')
  if (plan.scan?.approximate) assumptions.push('概略掃描，請複核所有牆線')
  if (ceiling > height) assumptions.push('天花板高於此牆面')

  const openings: ElevOpening[] = []
  for (const span of face.spans) {
    const w = walls.get(span.wallId)
    if (!w) continue
    const a = pt(w.a)
    const wd = wallDir(w)
    for (const o of plan.openings ?? []) {
      if (o.wallId !== w.id) continue
      const j0 = add(a, scale(wd, o.offset))
      const j1 = add(a, scale(wd, o.offset + o.width))
      const t0 = dot(sub(j0, face.start), face.dir)
      const t1 = dot(sub(j1, face.start), face.dir)
      const x0 = Math.max(0, Math.min(t0, t1))
      const x1 = Math.min(face.width, Math.max(t0, t1))
      if (x1 - x0 < 1) continue // opening belongs to the part of the wall seen from another room
      if (openings.some((e) => e.id === o.id)) continue
      const head = o.sill + o.height
      const el: ElevOpening = {
        id: o.id,
        type: o.type,
        label: o.label ?? undefined,
        x0: Math.round(x0),
        x1: Math.round(x1),
        sill: o.sill,
        head,
        assumed: o.assumed ?? [],
      }
      if (o.swing && o.type === 'door') {
        const hingeP = o.swing.hinge === 'a' ? j0 : j1
        const th = dot(sub(hingeP, face.start), face.dir)
        el.hinge = Math.abs(th - x0) <= Math.abs(th - x1) ? 'left' : 'right'
        el.swingsIn = o.swing.side === span.side
      }
      openings.push(el)
      const name = o.label || OPENING_NAMES[o.type]
      if (t0 < -1 || t1 < -1 || Math.max(t0, t1) > face.width + 1)
        assumptions.push(name + ' 超出淨牆面，僅標可見寬度')
      if (o.type === 'door' && !o.swing) assumptions.push(name + ' 開向未確認')
      const assumed = o.assumed ?? []
      if (assumed.length) {
        assumptions.push(
          `${name} ${assumed.map((k) => ({ height: '高度', sill: '底部離地', swing: '開向', width: '寬度' })[k]).join('、')}為預設值`,
        )
      }
      if (head > ceiling) assumptions.push(`${name} 高於天花板`)
    }
  }
  openings.sort((p, q) => p.x0 - q.x0)

  const furn: ElevFurniture[] = []
  const poly = room.polygon.map(pt)
  for (const f of furniture) {
    if (!pointInPolygon(pt(f.at), poly)) continue
    const r = projectFurniture(f, face)
    if (r) furn.push(r)
  }

  const dims: Dim[] = []
  // 1. bottom chain: face ends + every jamb
  const stations = [...new Set([0, face.width, ...openings.flatMap((o) => [o.x0, o.x1])])].sort((p, q) => p - q)
  if (stations.length > 2) {
    for (let i = 0; i + 1 < stations.length; i++) {
      dims.push({
        orient: 'h',
        from: stations[i],
        to: stations[i + 1],
        at: -DIM_GAP,
        text: String(stations[i + 1] - stations[i]),
      })
    }
  }
  // 2. overall width
  dims.push({
    orient: 'h',
    from: 0,
    to: face.width,
    at: stations.length > 2 ? -2 * DIM_GAP : -DIM_GAP,
    text: String(face.width),
  })
  // 3. wall height on the right (outermost)
  dims.push({ orient: 'v', from: 0, to: height, at: face.width + 2.2 * DIM_GAP, text: String(height) })
  // 4. per opening, on its centre line: sill height (floor → sill) and opening height (sill → head)
  for (const o of openings) {
    const cx = Math.round((o.x0 + o.x1) / 2)
    if (o.sill > 0) dims.push({ orient: 'v', from: 0, to: o.sill, at: cx, text: String(o.sill) })
    dims.push({ orient: 'v', from: o.sill, to: o.head, at: cx, text: String(o.head - o.sill) })
  }
  // 5. head heights chained on the right (head of every opening, measured from the floor)
  const heads = [...new Set(openings.map((o) => o.head))].sort((p, q) => p - q)
  heads.forEach((h, i) => {
    dims.push({
      orient: 'v',
      from: 0,
      to: h,
      at: face.width + DIM_GAP * (1 + i / Math.max(1, heads.length)),
      text: String(h),
    })
  })
  // furniture: width and height of items against the face
  for (const f of furn.filter((x) => x.against)) {
    dims.push({ orient: 'h', from: f.x0, to: f.x1, at: f.y1 + DIM_GAP / 2, text: String(f.x1 - f.x0) })
    dims.push({
      orient: 'v',
      from: f.y0,
      to: f.y1,
      at: f.x0 + Math.min(120, (f.x1 - f.x0) / 4),
      text: String(f.y1 - f.y0),
    })
  }

  if (furn.some((f) => !f.against)) assumptions.push('虛線家具為投影')
  return {
    ceiling,
    id: face.id,
    roomId: room.id,
    roomName: room.name,
    letter: face.letter,
    title: `${room.name} 立面 ${face.letter}`,
    width: face.width,
    height,
    openings,
    furniture: furn,
    dims,
    assumptions: [...new Set(assumptions)],
    face,
  }
}

/** Project a furniture footprint onto a face (front elevation outline). */
export function projectFurniture(f: FurnitureInstance, face: WallFace): ElevFurniture | null {
  const th = (f.rotation * Math.PI) / 180
  // local corners: x across width, y = depth (back at -d/2 faces -y at rotation 0)
  const hw = f.size.w / 2
  const hd = f.size.d / 2
  const corners: P[] = [
    [-hw, -hd],
    [hw, -hd],
    [hw, hd],
    [-hw, hd],
  ].map(([x, y]) => [
    f.at.x + x * Math.cos(th) - y * Math.sin(th),
    f.at.y + x * Math.sin(th) + y * Math.cos(th),
  ])
  const ts = corners.map((c) => dot(sub(c, face.start), face.dir))
  const ds = corners.map((c) => dot(sub(c, face.start), face.normal))
  const x0 = Math.max(0, Math.min(...ts))
  const x1 = Math.min(face.width, Math.max(...ts))
  if (x1 - x0 < 1) return null
  const near = Math.min(...ds)
  if (near < -50) return null
  return {
    id: f.id,
    label: f.label ?? '',
    x0: Math.round(x0),
    x1: Math.round(x1),
    y0: f.elevation ?? 0,
    y1: (f.elevation ?? 0) + f.size.h,
    against: near <= 300 && dot([-Math.sin(th), Math.cos(th)], face.normal) >= Math.cos(Math.PI / 12) - 1e-8,
  }
}

export function roomElevations(
  plan: PlanV1,
  room: Room,
  furniture: FurnitureInstance[] = plan.furniture ?? [],
): ElevationDrawing[] {
  return roomFaces(room).map((f) => buildElevation(plan, room, f, furniture))
}

export function planElevations(
  plan: PlanV1,
  furniture: FurnitureInstance[] = plan.furniture ?? [],
): ElevationDrawing[] {
  return (plan.rooms ?? []).flatMap((r) => roomElevations(plan, r, furniture))
}
