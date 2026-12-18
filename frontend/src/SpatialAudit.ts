import { add, sub, dot, scale, rightNormal, unit, dist, pointInPolygon, type P } from './lib/plan/geom'
import type { PlanV1, Pt } from './lib/plan/types.gen'

export type Severity = 'critical' | 'warning' | 'info'
export type AuditIssue = {
  id: string
  code: string
  severity: Severity
  itemId: string | null
  roomId: string | null
  title: string
  detail: string
  suggestion: string
}
export type AuditResult = {
  score: number
  issueCount: number
  criticalCount: number
  warningCount: number
  infoCount: number
  issues: AuditIssue[]
}

const xy = (p: Pt): P => [p.x, p.y]
const box = (c: P, u: P, w: number, d: number) => ({
  c,
  u,
  v: rightNormal(u),
  w,
  d,
})
type Box = ReturnType<typeof box>
const segment = (a: P, b: P, d = 0) => box(scale(add(a, b), 0.5), unit(sub(b, a)), dist(a, b), d)
const radius = (b: Box, n: P) => (Math.abs(dot(b.u, n)) * b.w + Math.abs(dot(b.v, n)) * b.d) / 2
function hit(a: Box, b: Box, pad = 0) {
  const delta = sub(a.c, b.c)
  if (Math.max(Math.abs(delta[0]), Math.abs(delta[1])) > (a.w + a.d + b.w + b.d) / 2 + pad) return false
  return [a.u, a.v, b.u, b.v].every((n) => Math.abs(dot(delta, n)) < radius(a, n) + radius(b, n) + pad - 1e-6)
}
function pointGap(p: P, b: Box) {
  const delta = sub(p, b.c)
  return Math.hypot(
    Math.max(0, Math.abs(dot(delta, b.u)) - b.w / 2),
    Math.max(0, Math.abs(dot(delta, b.v)) - b.d / 2),
  )
}
function vertexGap(a: Box, b: Box) {
  let d = Infinity
  for (const i of [-0.5, 0.5])
    for (const j of [-0.5, 0.5])
      d = Math.min(d, pointGap(add(add(a.c, scale(a.u, i * a.w)), scale(a.v, j * a.d)), b))
  return d
}
function bounds(ps: P[]) {
  const x = ps.map((p) => p[0]),
    y = ps.map((p) => p[1])
  return box(
    [(Math.min(...x) + Math.max(...x)) / 2, (Math.min(...y) + Math.max(...y)) / 2],
    [1, 0],
    Math.max(...x) - Math.min(...x),
    Math.max(...y) - Math.min(...y),
  )
}
function site(plan: PlanV1) {
  const walls = new Map(plan.walls?.map((w) => [w.id, w]))
  const solid = Array.from(walls.values(), (w) => segment(xy(w.a), xy(w.b), w.thickness))
  for (const c of plan.columns ?? []) solid.push(bounds(c.polygon.map(xy)))
  const doors: Box[] = []
  const swings: { zone: Box; hinge: P; reach: number }[] = []
  for (const o of plan.openings ?? []) {
    const wall = walls.get(o.wallId)
    if (!wall || o.type === 'window') continue
    const w = o.width,
      t = wall.thickness,
      u = unit(sub(xy(wall.b), xy(wall.a))),
      c = add(xy(wall.a), scale(u, o.offset + w / 2))
    doors.push(box(c, u, Math.min(1600, Math.max(800, w)), t + 1600))
    if (o.type !== 'door') continue
    if (!o.swing) {
      doors.push(box(c, u, w, t + 2 * w))
      continue
    }
    const n = scale(rightNormal(u), o.swing.side === 'right' ? 1 : -1)
    swings.push({
      zone: box(add(c, scale(n, (t + w) / 2)), u, w, w),
      hinge: add(add(c, scale(u, o.swing.hinge === 'a' ? -w / 2 : w / 2)), scale(n, t / 2)),
      reach: w,
    })
  }
  return { solid, doors, swings }
}
// Built-in catalogue primitives relevant to circulation.
const primitives: Record<string, string> = {
  'sofa-2': 'sofa',
  'sofa-3': 'sofa',
  'sofa-l': 'sectional',
  'coffee-table': 'coffee',
  'tv-console': 'tv',
  'dining-4': 'table',
  'dining-6': 'table',
  'dining-chair': 'chair',
  'bed-single': 'bed',
  'bed-double': 'bed',
  'bed-queen': 'bed',
  'vanity-desk': 'vanity',
  desk: 'desk',
  'office-chair': 'office',
  'kitchen-counter': 'counter',
  island: 'island',
  'bar-stool': 'stool',
  'sofa-4': 'sofa',
  'sofa-left': 'sectional',
  'sofa-arc': 'sofa',
  'sofa-module': 'sofa',
  'coffee-round': 'coffee',
  'coffee-long': 'coffee',
  'coffee-nest': 'coffee',
  'side-table': 'coffee',
  'tv-low': 'tv',
  'screen-55': 'tv_screen',
  'screen-65': 'tv_screen',
  'screen-75': 'tv_screen',
  'rug-medium': 'rug',
  'rug-large': 'rug',
  'floor-light': 'lamp',
  'fig-tree': 'plant',
  'dining-2': 'table',
  'dining-square': 'table',
  'dining-round': 'table',
  'dining-8': 'table',
  'dining-extend': 'table',
  'dining-island': 'table',
  'oak-chair': 'chair',
  'bed-king': 'bed',
  'desk-120': 'desk',
  'desk-140': 'desk',
  'desk-160': 'desk',
  'desk-220': 'desk',
  'desk-corner': 'desk',
  'study-chair': 'chair',
  'counter-short': 'counter',
  'counter-corner': 'counter',
  'prep-island': 'island',
  'entry-console': 'desk',
  'entry-mat': 'rug',
}
const kind = (id: string) =>
  id.includes('rug')
    ? 'rug'
    : /^(nightstand|side-table)/.test(id)
      ? 'side'
      : (primitives[id] ?? id.split('-')[0])
function minimum(pair: string[]) {
  const has = (...keys: string[]) => keys.some((k) => pair.includes(k))
  if (
    has('rug') ||
    (has('chair', 'office', 'stool') && has('table', 'desk', 'vanity', 'counter', 'island')) ||
    (has('bed', 'sofa', 'sectional') && has('side', 'lamp', 'plant'))
  )
    return 0
  return has('sofa', 'sectional') && has('coffee') ? 350 : 600
}
export function auditPlan(plan: PlanV1): AuditResult {
  const issues: AuditIssue[] = []
  const { solid, doors, swings } = site(plan)
  const rooms = (plan.rooms ?? []).map((r) => {
    const poly = r.polygon.map(xy)
    return {
      id: r.id,
      poly,
      edges: poly.map((p, i) => segment(p, poly[(i + 1) % poly.length])),
    }
  })
  const rows = (plan.furniture ?? []).map((f) => {
    const theta = (f.rotation * Math.PI) / 180,
      c = xy(f.at)
    return {
      f,
      b: box(c, [Math.cos(theta), Math.sin(theta)], f.size.w, f.size.d),
      k: kind(f.catalogId),
      room: rooms.find((r) => pointInPolygon(c, r.poly)),
    }
  })
  rows.forEach(({ f, b, k, room }, i) => {
    function report(
      code: string,
      title: string,
      detail: string,
      suggestion: string,
      severity: Severity = 'critical',
      other = '',
    ) {
      issues.push({
        id: [code, f.id, other].join(':'),
        code,
        title,
        detail: (f.label ? f.label + '｜' : '') + detail,
        suggestion,
        severity,
        itemId: f.id,
        roomId: room?.id ?? null,
      })
    }
    const obstacles = solid.concat(room?.edges ?? [])
    if (!room || obstacles.some((x) => hit(b, x)))
      report('wall_overlap', '家具超出可用範圍', '家具越過房間邊界或碰到牆柱。', '請將家具往室內移。')
    if (doors.some((x) => hit(b, x)) || swings.some((s) => hit(b, s.zone) && pointGap(s.hinge, b) < s.reach))
      report('door_blocked', '門口受阻', '開門或進出空間不足。', '請避開門扇，門前留出至少 80 公分。')
    const front = box(add(b.c, scale(b.v, b.d / 2 + 300)), b.u, b.w, 600)
    if (room && k !== 'rug' && Math.max(b.w, b.d) >= 1200 && obstacles.some((x) => hit(front, x)))
      report('narrow_walkway', '家具前方太窄', '正前方淨寬不足 60 公分。', '請轉向或往後移。', 'warning')
    for (let j = 0; j < i; j++) {
      const { f: g, b: c, k: l, room: s } = rows[j]
      if ((k === 'rug') !== (l === 'rug')) continue
      const same = room && room === s
      if (hit(b, c))
        report(
          'furniture_overlap',
          '家具重疊',
          '兩件家具占用同一處空間。',
          '請移開其中一件。',
          'critical',
          g.id,
        )
      else if (same && hit(b, c, 600)) {
        const m = minimum([k, l]),
          d = Math.min(vertexGap(b, c), vertexGap(c, b))
        if (d < m - 1e-6)
          report(
            'narrow_walkway',
            '家具間距不足',
            '間距只有 ' + (d / 10).toFixed(1) + ' 公分。',
            '建議至少留 ' + m / 10 + ' 公分。',
            'warning',
            g.id,
          )
      }
      if (
        same &&
        [k, l].some((x) => x === 'sofa' || x === 'sectional') &&
        [k, l].some((x) => x === 'tv' || x === 'tv_screen')
      ) {
        const d = dist(b.c, c.c)
        if (d < 1800 || d > 4200)
          report(
            'tv_distance',
            d < 1800 ? '觀看距離過近' : '觀看距離過遠',
            '沙發與電視相距 ' + (d / 1000).toFixed(2) + ' 公尺。',
            '建議調整至 1.8 至 4.2 公尺。',
            d < 1800 ? 'warning' : 'info',
            g.id,
          )
      }
    }
    if (k === 'bed' && b.w >= 1500) {
      for (const x of rows) if (x.f !== f && x.room === room && x.k !== 'rug') obstacles.push(x.b)
      if (
        [-1, 1].every((i) => {
          const side = box(add(b.c, scale(b.u, i * (b.w / 2 + 250))), b.v, b.d, 500)
          return obstacles.some((x) => hit(side, x))
        })
      )
        report(
          'bed_clearance',
          '床側空間不足',
          '床的兩側都不足 50 公分。',
          '請至少留一側方便上下床。',
          'warning',
        )
    }
  })
  const count = (s: Severity) => issues.filter((i) => i.severity === s).length
  const criticalCount = count('critical'),
    warningCount = count('warning'),
    infoCount = count('info')
  return {
    score: Math.max(0, 100 - criticalCount * 18 - warningCount * 7 - infoCount * 3),
    issueCount: issues.length,
    criticalCount,
    warningCount,
    infoCount,
    issues,
  }
}
