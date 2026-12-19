import type { PlanV1, Room, Wall } from './types.gen'
import { pt, wallDir, wallLength } from './derive'
import {
  type P,
  add,
  sub,
  scale,
  dot,
  rightNormal,
  len,
  closestOnSegment,
  pointInPolygon,
  interiorPoint,
  signedArea,
} from './geom'

export const RADIUS = 250,
  EYE = 1600,
  CLEARANCE = 1800

// All geometry stays in plan mm through collision detection. The renderer
// converts these same oriented rectangles to metres at the scene boundary.
export interface Block {
  wall: Wall
  center: P
  axis: P
  width: number
  bottom: number
  top: number
  kind: 'solid' | 'glass' | 'threshold'
  passable: boolean
}
export function buildSpace(plan: PlanV1) {
  const blocks: Block[] = []
  const floors = (plan.rooms ?? [])
    .filter((room) => (room.ceilingHeight ?? plan.defaults?.ceilingHeight ?? 2800) >= CLEARANCE)
    .map((room) => ({ room, poly: room.polygon.map(pt) }))
  for (const wall of plan.walls ?? []) {
    const axis = wallDir(wall),
      normal = rightNormal(axis)
    const height = wall.height ?? plan.defaults?.wallHeight ?? 3000
    function block(left: number, right: number, bottom: number, top: number, kind: Block['kind'] = 'solid') {
      if (right <= left || top <= bottom) return
      const center = add(pt(wall.a), scale(axis, (left + right) / 2))
      const passable =
        kind === 'threshold' &&
        height >= CLEARANCE &&
        right - left >= 2 * RADIUS &&
        [-1, 1].every((side) => {
          const beyond = add(center, scale(normal, side * (wall.thickness / 2 + 2)))
          return floors.some(({ poly }) => pointInPolygon(beyond, poly))
        })
      blocks.push({ wall, center, axis, width: right - left, bottom, top, kind, passable })
    }
    let last = 0
    const holes = (plan.openings ?? []).filter((o) => o.wallId === wall.id).sort((a, b) => a.offset - b.offset)
    for (const o of holes) {
      const end = o.offset + o.width,
        head = o.sill + o.height
      block(last, o.offset, 0, height)
      block(o.offset, end, 0, o.sill)
      block(o.offset, end, head, height)
      if (o.type === 'window') block(o.offset, end, o.sill, head, 'glass')
      else if (!o.sill) block(o.offset, end, -30, 0, 'threshold')
      last = end
    }
    block(last, wallLength(wall), 0, height)
  }
  const obstacles = blocks.filter((b) => b.bottom < CLEARANCE && !b.passable)
  const portals = blocks.filter((b) => b.passable)
  const columns = (plan.columns ?? []).map((c) => c.polygon.map(pt))
  function clear(p: P) {
    if (obstacles.some((b) => distanceToBlock(p, b) < RADIUS)) return false
    if (
      columns.some(
        (poly) =>
          pointInPolygon(p, poly) ||
          poly.some((a, i) => closestOnSegment(p, a, poly[(i + 1) % poly.length]).d < RADIUS),
      )
    )
      return false
    return floors.some(({ poly }) => pointInPolygon(p, poly)) || portals.some((b) => distanceToBlock(p, b) <= 1)
  }
  return { blocks, clear }
}
function distanceToBlock(p: P, b: Block) {
  const delta = sub(p, b.center)
  return Math.hypot(
    Math.max(0, Math.abs(dot(delta, b.axis)) - b.width / 2),
    Math.max(0, Math.abs(dot(delta, rightNormal(b.axis))) - b.wall.thickness / 2),
  )
}
export type Space = ReturnType<typeof buildSpace>
export function spawn(space: Space, rooms: Room[]) {
  const priority = (r: Room) => (r.type === 'entrance' ? Infinity : signedArea(r.polygon.map(pt)))
  for (const room of [...rooms].sort((a, b) => priority(b) - priority(a))) {
    const poly = room.polygon.map(pt)
    const mid = interiorPoint(poly)
    if (space.clear(mid)) return mid
    const xs = poly.map((p) => p[0]),
      ys = poly.map((p) => p[1])
    const x = Math.min(...xs),
      y = Math.min(...ys)
    const dx = (Math.max(...xs) - x) / 16,
      dy = (Math.max(...ys) - y) / 16
    for (let i = 1; i < 16; i++)
      for (let j = 1; j < 16; j++) {
        const p: P = [x + i * dx, y + j * dy]
        if (pointInPolygon(p, poly) && space.clear(p)) return p
      }
  }
}
// Substeps prevent tunnelling across thin walls. Try each axis for sliding.
export function walk(space: Space, p: P, delta: P) {
  const count = Math.ceil(len(delta) / 50)
  if (!count) return p
  const step = scale(delta, 1 / count)
  for (let i = 0; i < count; i++) {
    const next = add(p, step)
    if (space.clear(next)) p = next
    else if (space.clear([next[0], p[1]])) p = [next[0], p[1]]
    else if (space.clear([p[0], next[1]])) p = [p[0], next[1]]
  }
  return p
}
/**
 * Plan direction with the longest walkable line of sight from `p` (24 samples), so walk mode
 * starts looking into the home instead of at the nearest wall.
 */
export function lookout(space: Space, p: P): P {
  let best: P = [0, -1],
    reach = -1
  for (let i = 0; i < 24; i++) {
    const a = (i / 24) * 2 * Math.PI
    const d: P = [Math.cos(a), Math.sin(a)]
    let r = 0
    while (r < 30000 && space.clear(add(p, scale(d, r + 100)))) r += 100
    if (r > reach) [best, reach] = [d, r]
  }
  return best
}
