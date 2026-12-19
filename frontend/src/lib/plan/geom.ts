/** Small 2D helpers in plan coordinates (mm, +x right, +y down). Mirrors backend/app/plan/geometry.py. */

export type P = readonly [number, number]

export const sub = (a: P, b: P): P => [a[0] - b[0], a[1] - b[1]]
export const add = (a: P, b: P): P => [a[0] + b[0], a[1] + b[1]]
export const scale = (a: P, k: number): P => [a[0] * k, a[1] * k]
export const dot = (a: P, b: P): number => a[0] * b[0] + a[1] * b[1]
export const cross = (a: P, b: P): number => a[0] * b[1] - a[1] * b[0]
export const len = (a: P): number => Math.hypot(a[0], a[1])
export const dist = (a: P, b: P): number => Math.hypot(a[0] - b[0], a[1] - b[1])
export const unit = (a: P): P => {
  const n = len(a)
  return n === 0 ? [0, 0] : [a[0] / n, a[1] / n]
}
/** Normal pointing to the *right* of direction d in y-down plan view. */
export const rightNormal = (d: P): P => [-d[1], d[0]]

/** Python's round(): half to even. Keeps TS derivation bit-identical with the backend. */
export function pyRound(v: number): number {
  const f = Math.floor(v)
  const diff = v - f
  if (Math.abs(diff - 0.5) < 1e-9) return f % 2 === 0 ? f : f + 1
  return Math.round(v)
}

/** Shoelace area. Positive = clockwise on screen (y-down). */
export function signedArea(poly: readonly P[]): number {
  let s = 0
  const n = poly.length
  for (let i = 0; i < n; i++) {
    const [x1, y1] = poly[i]
    const [x2, y2] = poly[(i + 1) % n]
    s += x1 * y2 - x2 * y1
  }
  return s / 2
}

export function lineIntersection(p: P, d: P, q: P, e: P): P | null {
  const den = cross(d, e)
  if (Math.abs(den) < 1e-12) return null
  const t = cross(sub(q, p), e) / den
  return [p[0] + d[0] * t, p[1] + d[1] * t]
}

export function segmentIntersection(a: P, b: P, c: P, d: P, eps = 1e-6): P | null {
  const r = sub(b, a)
  const s = sub(d, c)
  const den = cross(r, s)
  if (Math.abs(den) < 1e-12) return null
  const t = cross(sub(c, a), s) / den
  const u = cross(sub(c, a), r) / den
  if (t >= -eps && t <= 1 + eps && u >= -eps && u <= 1 + eps) return [a[0] + r[0] * t, a[1] + r[1] * t]
  return null
}

function segmentsTouch(a: P, b: P, c: P, d: P): boolean {
  const orient = (p: P, q: P, r: P) => cross(sub(q, p), sub(r, p))
  const onSeg = (p: P, q: P, r: P) =>
    Math.min(p[0], r[0]) - 1e-9 <= q[0] &&
    q[0] <= Math.max(p[0], r[0]) + 1e-9 &&
    Math.min(p[1], r[1]) - 1e-9 <= q[1] &&
    q[1] <= Math.max(p[1], r[1]) + 1e-9
  const o1 = orient(a, b, c)
  const o2 = orient(a, b, d)
  const o3 = orient(c, d, a)
  const o4 = orient(c, d, b)
  if (((o1 > 0 && o2 < 0) || (o1 < 0 && o2 > 0)) && ((o3 > 0 && o4 < 0) || (o3 < 0 && o4 > 0))) return true
  if (Math.abs(o1) < 1e-9 && onSeg(a, c, b)) return true
  if (Math.abs(o2) < 1e-9 && onSeg(a, d, b)) return true
  if (Math.abs(o3) < 1e-9 && onSeg(c, a, d)) return true
  return Math.abs(o4) < 1e-9 && onSeg(c, b, d)
}

export function isSimplePolygon(poly: readonly P[]): boolean {
  const n = poly.length
  if (n < 3) return false
  for (let i = 0; i < n; i++) if (dist(poly[i], poly[(i + 1) % n]) < 1e-9) return false
  for (let i = 0; i < n; i++) {
    const a = poly[i]
    const b = poly[(i + 1) % n]
    for (let j = i + 1; j < n; j++) {
      if ((j + 1) % n === i || (i + 1) % n === j) continue
      if (segmentsTouch(a, b, poly[j], poly[(j + 1) % n])) return false
    }
  }
  return true
}

export function pointInPolygon(pt: P, poly: readonly P[]): boolean {
  const [x, y] = pt
  let inside = false
  const n = poly.length
  for (let i = 0; i < n; i++) {
    const [x1, y1] = poly[i]
    const [x2, y2] = poly[(i + 1) % n]
    if (y1 > y !== y2 > y) {
      const xi = x1 + ((y - y1) * (x2 - x1)) / (y2 - y1)
      if (x < xi) inside = !inside
    }
  }
  return inside
}

export function removeCollinear(poly: readonly P[], eps = 1e-6): P[] {
  const pts = [...poly]
  let changed = true
  while (changed && pts.length > 3) {
    changed = false
    for (let i = 0; i < pts.length; i++) {
      const p0 = pts[(i - 1 + pts.length) % pts.length]
      const p1 = pts[i]
      const p2 = pts[(i + 1) % pts.length]
      if (
        dist(p0, p1) < eps ||
        Math.abs(cross(sub(p1, p0), sub(p2, p1))) < eps * Math.max(1, dist(p0, p1) * dist(p1, p2))
      ) {
        pts.splice(i, 1)
        changed = true
        break
      }
    }
  }
  return pts
}

/** Collinear-free, clockwise-on-screen, starting at the min (y, x) vertex. */
export function canonicalPolygon(poly: readonly P[]): P[] {
  let pts = removeCollinear(poly)
  if (signedArea(pts) < 0) pts = [...pts].reverse()
  let start = 0
  for (let i = 1; i < pts.length; i++) {
    if (pts[i][1] < pts[start][1] || (pts[i][1] === pts[start][1] && pts[i][0] < pts[start][0])) start = i
  }
  return [...pts.slice(start), ...pts.slice(0, start)]
}

/** A point guaranteed inside a simple polygon (centroid if inside, else a scanline midpoint). */
export function interiorPoint(poly: readonly P[]): P {
  const a = signedArea(poly)
  if (Math.abs(a) > 1e-9) {
    let cx = 0
    let cy = 0
    for (let i = 0; i < poly.length; i++) {
      const [x1, y1] = poly[i]
      const [x2, y2] = poly[(i + 1) % poly.length]
      const f = x1 * y2 - x2 * y1
      cx += (x1 + x2) * f
      cy += (y1 + y2) * f
    }
    const c: P = [cx / (6 * a), cy / (6 * a)]
    if (pointInPolygon(c, poly)) return c
  }
  const ys = poly.map((p) => p[1])
  const y = (Math.min(...ys) + Math.max(...ys)) / 2 + 0.5
  const xs: number[] = []
  for (let i = 0; i < poly.length; i++) {
    const [x1, y1] = poly[i]
    const [x2, y2] = poly[(i + 1) % poly.length]
    if (y1 > y !== y2 > y) xs.push(x1 + ((y - y1) * (x2 - x1)) / (y2 - y1))
  }
  xs.sort((p, q) => p - q)
  return xs.length >= 2 ? [(xs[0] + xs[1]) / 2, y] : poly[0]
}

/** Distance from p to segment ab and the closest point. */
export function closestOnSegment(p: P, a: P, b: P): { point: P; t: number; d: number } {
  const ab = sub(b, a)
  const l2 = dot(ab, ab)
  const t = l2 === 0 ? 0 : Math.max(0, Math.min(1, dot(sub(p, a), ab) / l2))
  const point: P = [a[0] + ab[0] * t, a[1] + ab[1] * t]
  return { point, t, d: dist(p, point) }
}
