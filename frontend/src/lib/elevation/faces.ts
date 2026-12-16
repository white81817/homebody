/**
 * Wall faces (立面) per room, from the derived clear polygon + edge→wall references.
 *
 * A face is a maximal run of consecutive, parallel, same-direction polygon edges (collinear
 * pieces of split walls, and small thickness jogs < JOG_MM are absorbed). Faces are lettered
 * A, B, C, … clockwise, starting from the face whose inward normal points most toward +y
 * (i.e. the wall at the top of the plan; the viewer looks toward the top of the plan).
 *
 * Drawing axis: the viewer stands in the room facing the wall; left→right in the drawing is
 * the polygon edge direction (clockwise polygons in y-down have the room on the right).
 */
import type { PlanV1, Room } from '../plan/types.gen'
import { type P, cross, dist, dot, sub, unit } from '../plan/geom'
import { pt } from '../plan/derive'

export const JOG_MM = 200
export const MIN_FACE_MM = 300

export interface FaceSpan {
  wallId: string
  side: 'left' | 'right'
  /** Polygon edge endpoints (clear face, plan mm). */
  p: P
  q: P
}

export interface WallFace {
  id: string
  roomId: string
  letter: string
  /** Start (viewer's left) and end (viewer's right) in plan mm, on the clear face. */
  start: P
  end: P
  dir: P
  /** Inward normal (into the room). */
  normal: P
  width: number
  spans: FaceSpan[]
}

const LETTERS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'

export function roomFaces(room: Room): WallFace[] {
  const poly = room.polygon.map(pt)
  const n = poly.length
  const edges = room.edges ?? []
  type Run = { start: P; end: P; dir: P; spans: FaceSpan[] }
  const runs: Run[] = []
  for (let i = 0; i < n; i++) {
    const p = poly[i]
    const q = poly[(i + 1) % n]
    const L = dist(p, q)
    if (L < 1e-6) continue
    const d = unit(sub(q, p))
    const e = edges[i] ?? null
    const prev = runs[runs.length - 1]
    if (prev && dot(prev.dir, d) > 0.9998 && Math.abs(cross(prev.dir, sub(p, prev.end))) < JOG_MM) {
      prev.end = q
      if (e) prev.spans.push({ wallId: e.wallId, side: e.side, p, q })
      continue
    }
    if (!e && L < JOG_MM) continue // short jog between two thicknesses: absorbed
    runs.push({ start: p, end: q, dir: d, spans: e ? [{ wallId: e.wallId, side: e.side, p, q }] : [] })
  }
  // merge the wrap-around run (polygon may start in the middle of a straight side)
  if (runs.length > 1) {
    const first = runs[0]
    const last = runs[runs.length - 1]
    if (dot(first.dir, last.dir) > 0.9998 && Math.abs(cross(last.dir, sub(first.start, last.end))) < JOG_MM) {
      last.end = first.end
      last.spans.push(...first.spans)
      runs.shift()
    }
  }
  const kept = runs.filter((r) => dot(sub(r.end, r.start), r.dir) >= MIN_FACE_MM)
  if (!kept.length) return []
  // inward normal of a clockwise (y-down) polygon edge is the right normal: (-dy, dx)
  const normalOf = (d: P): P => [-d[1], d[0]]
  let startIdx = 0
  let best = -Infinity
  kept.forEach((r, i) => {
    const ny = normalOf(r.dir)[1]
    // most +y; ties → the leftmost face
    if (ny > best + 1e-9 || (Math.abs(ny - best) <= 1e-9 && r.start[0] < kept[startIdx].start[0])) {
      best = ny
      startIdx = i
    }
  })
  const ordered = [...kept.slice(startIdx), ...kept.slice(0, startIdx)]
  return ordered.map((r, i) => {
    const letter = i < LETTERS.length ? LETTERS[i] : `Z${i - LETTERS.length + 1}`
    return {
      id: `${room.id}-${letter}`,
      roomId: room.id,
      letter,
      start: r.start,
      end: r.end,
      dir: r.dir,
      normal: normalOf(r.dir),
      width: Math.round(dot(sub(r.end, r.start), r.dir)),
      spans: r.spans,
    }
  })
}

export function planFaces(plan: PlanV1): WallFace[] {
  return (plan.rooms ?? []).flatMap(roomFaces)
}
