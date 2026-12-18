/**
 * Elevation sheet as a standalone SVG string: A3 landscape (420 × 297 paper mm), drawing at the
 * largest standard scale that fits, key plan with a viewing arrow, assumptions and title block.
 */
import type { PlanV1 } from '../plan/types.gen'
import { pt } from '../plan/derive'
import { type P, add, scale, sub } from '../plan/geom'
import { DIM_GAP, type Dim, type ElevationDrawing } from './elevation'

export const SHEET = { w: 420, h: 297 }
const AREA = { x: 15, y: 18, w: 285, h: 225 }
const KEY = { x: 310, y: 18, w: 95, h: 95 }
const SCALES = [20, 25, 30, 50, 75, 100, 150, 200]
const FONT = `"Noto Sans TC","PingFang TC","Microsoft JhengHei",sans-serif`
export const STAMP = '示意圖，尺寸及高度須現場確認'

export function esc(s: string): string {
  return s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;')
}

const f = (n: number) => (Math.round(n * 100) / 100).toString()

const topExtent = (d: ElevationDrawing) => Math.max(d.height, ...d.furniture.map((f) => f.y1 + DIM_GAP))
export function chooseScale(d: ElevationDrawing): number {
  const wx = d.width + 3.2 * DIM_GAP
  const hy = topExtent(d) + 3.2 * DIM_GAP
  return (
    SCALES.find((s) => wx / s <= AREA.w && hy / s <= AREA.h) ?? Math.ceil(Math.max(wx / AREA.w, hy / AREA.h))
  )
}

export interface SheetOptions {
  projectName: string
  date: string
}

export function elevationSvg(d: ElevationDrawing, plan: PlanV1, opts: SheetOptions): string {
  const s = chooseScale(d)
  const extW = (d.width + 3.0 * DIM_GAP) / s
  const extH = (topExtent(d) + 3.0 * DIM_GAP) / s
  const ox = AREA.x + (AREA.w - extW) / 2 + (0.4 * DIM_GAP) / s
  const oy = AREA.y + (AREA.h - extH) / 2 + topExtent(d) / s + (0.2 * DIM_GAP) / s
  const X = (x: number) => ox + x / s
  const Y = (y: number) => oy - y / s
  const out: string[] = []
  const line = (x1: number, y1: number, x2: number, y2: number, cls: string) =>
    out.push(`<line class="${cls}" x1="${f(x1)}" y1="${f(y1)}" x2="${f(x2)}" y2="${f(y2)}"/>`)
  const text = (x: number, y: number, t: string, size: number, extra = '') =>
    out.push(`<text x="${f(x)}" y="${f(y)}" font-size="${size}" ${extra}>${esc(t)}</text>`)

  out.push(
    `<svg xmlns="http://www.w3.org/2000/svg" width="${SHEET.w}mm" height="${SHEET.h}mm" viewBox="0 0 ${SHEET.w} ${SHEET.h}" font-family='${FONT}' fill="#1B222C" data-elevation="${esc(d.id)}">`,
    `<style>
text{font-variant-numeric:tabular-nums;font-weight:600}
.frame{fill:none;stroke:#26303D;stroke-width:.5}
.thin{stroke:#26303D;stroke-width:.18;fill:none}
.wall{fill:none;stroke:#26303D;stroke-width:.5}
.floor{stroke:#26303D;stroke-width:.7}
.open{fill:#fff;stroke:#26303D;stroke-width:.3}
.glass{fill:none;stroke:#26303D;stroke-width:.15}
.swing{stroke:#26303D;stroke-width:.18;stroke-dasharray:1.5 1;fill:none}
.dim{stroke:#26303D;stroke-width:.15}
.furn{fill:none;stroke:#3B4553;stroke-width:.25}
.furn-far{fill:none;stroke:#3B4553;stroke-width:.2;stroke-dasharray:1 .8}
.key-room{fill:#eee;stroke:none}
.key-cur{fill:#EBE4D7;stroke:none}
.key-wall{stroke:#26303D;stroke-width:.35}
.key-face{stroke:#6F1710;stroke-width:1}
.arrow{fill:#6F1710}
.dimtext{paint-order:stroke;stroke:white;stroke-width:.65}
</style>`,
    `<rect class="frame" x="8" y="8" width="${SHEET.w - 16}" height="${SHEET.h - 16}"/>`,
  )

  // floor + ceiling lines, face outline
  line(X(-0.3 * DIM_GAP), Y(0), X(d.width + 0.3 * DIM_GAP), Y(0), 'floor')
  out.push(
    `<rect class="wall" x="${f(X(0))}" y="${f(Y(d.height))}" width="${f(d.width / s)}" height="${f(d.height / s)}"/>`,
  )
  text(X(0) - 1, Y(0) + 3.2, 'FL ±0', 2.2, 'text-anchor="end"')
  if (d.ceiling < d.height) {
    line(X(0), Y(d.ceiling), X(d.width), Y(d.ceiling), 'swing')
    text(X(0) - 1, Y(d.ceiling) + 1, 'CH ' + d.ceiling, 2.2, 'text-anchor="end"')
  }

  // openings
  for (const o of d.openings) {
    const x0 = X(o.x0)
    const x1 = X(o.x1)
    const y0 = Y(o.sill)
    const y1 = Y(o.head)
    out.push(
      `<rect class="open" data-opening="${esc(o.id)}" x="${f(x0)}" y="${f(y1)}" width="${f(x1 - x0)}" height="${f(y0 - y1)}"/>`,
    )
    if (o.type === 'window') {
      const i = Math.min(50 / s, (x1 - x0) / 3, (y0 - y1) / 3)
      out.push(
        `<rect class="glass" x="${f(x0 + i)}" y="${f(y1 + i)}" width="${f(x1 - x0 - 2 * i)}" height="${f(y0 - y1 - 2 * i)}"/>`,
      )
      line(x0 - 0.8, y0, x1 + 0.8, y0, 'thin')
    } else if (o.type === 'door') {
      if (o.hinge) {
        const hx = o.hinge === 'left' ? x0 : x1
        const lx = o.hinge === 'left' ? x1 : x0
        out.push(
          `<polyline class="swing" points="${f(lx)},${f(y0)} ${f(hx)},${f((y0 + y1) / 2)} ${f(lx)},${f(y1)}"/>`,
        )
      }
    } else if (o.type === 'sliding_door') {
      const mx = (x0 + x1) / 2
      line(mx, y0, mx, y1, 'glass')
    } else {
      line(x0, y1, x1, y0, 'swing')
    }
    if (o.label) text((x0 + x1) / 2, y1 + 3, o.label, 2.2, 'text-anchor="middle"')
  }

  // furniture outlines
  for (const fu of d.furniture) {
    out.push(
      `<rect class="${fu.against ? 'furn' : 'furn-far'}" x="${f(X(fu.x0))}" y="${f(Y(fu.y1))}" width="${f((fu.x1 - fu.x0) / s)}" height="${f((fu.y1 - fu.y0) / s)}"/>`,
    )
    if (fu.label)
      text(
        X((fu.x0 + fu.x1) / 2),
        Y(fu.y1) + 4,
        (fu.against ? '' : '投影 ') + fu.label,
        2,
        'text-anchor="middle" fill="#3B4553"',
      )
  }

  // dimensions
  for (const dm of d.dims) out.push(dimSvg(dm, X, Y))

  // key plan
  out.push(keyPlanSvg(plan, d))

  // assumptions
  let ay = KEY.y + KEY.h + 8
  text(KEY.x, ay, '假設與注意事項', 3, 'font-weight="bold"')
  ay += 5
  const notes = [
    STAMP,
    ...d.assumptions.slice(0, 18),
    d.assumptions.length > 18 ? `…另 ${d.assumptions.length - 18} 項` : '',
  ]
  for (const n of notes.filter(Boolean)) {
    text(KEY.x, ay, `・${n}`, 2.3)
    ay += 4
    if (ay > 245) break
  }

  // title block
  const tb = { x: 8, y: 250, w: SHEET.w - 16, h: SHEET.h - 258 }
  out.push(`<rect class="frame" x="${tb.x}" y="${tb.y}" width="${tb.w}" height="${tb.h}"/>`)
  line(150, tb.y, 150, tb.y + tb.h, 'thin')
  line(290, tb.y, 290, tb.y + tb.h, 'thin')
  line(355, tb.y, 355, tb.y + tb.h, 'thin')
  text(12, tb.y + 11, opts.projectName, Math.min(5, 130 / opts.projectName.length), 'font-weight="bold"')
  text(12, tb.y + 22, 'Homebody 空間規劃 · 立面圖', 3)
  text(155, tb.y + 14, d.title, Math.min(7, 125 / d.title.length), 'font-weight="bold"')
  text(155, tb.y + 26, `牆面寬 ${d.width}・牆高 ${d.height}・天花板高 ${d.ceiling}`, 3)
  text(295, tb.y + 12, `比例 1:${s}（A3）`, 3.5)
  text(295, tb.y + 22, '單位：mm', 3.5)
  text(360, tb.y + 12, opts.date, 3.5)
  text(360, tb.y + 22, STAMP, 2.4, 'fill="#6F1710"')
  text(360, tb.y + 30, '尺寸以標註為準，勿以比例量取', 2.2)

  out.push('</svg>')
  return out.join('\n')
}

function tick(x: number, y: number): string {
  return `<line class="dim" x1="${f(x - 0.9)}" y1="${f(y + 0.9)}" x2="${f(x + 0.9)}" y2="${f(y - 0.9)}"/>`
}

function dimSvg(dm: Dim, X: (x: number) => number, Y: (y: number) => number): string {
  const parts: string[] = []
  if (dm.orient === 'h') {
    const y = Y(dm.at)
    const x1 = X(dm.from)
    const x2 = X(dm.to)
    const yRef = Y(dm.at < 0 ? 0 : dm.at - DIM_GAP / 2)
    parts.push(`<line class="dim" x1="${f(x1 - 1)}" y1="${f(y)}" x2="${f(x2 + 1)}" y2="${f(y)}"/>`)
    parts.push(
      `<line class="dim" x1="${f(x1)}" y1="${f(yRef + (dm.at < 0 ? 1 : 0))}" x2="${f(x1)}" y2="${f(y + 1)}"/>`,
    )
    parts.push(
      `<line class="dim" x1="${f(x2)}" y1="${f(yRef + (dm.at < 0 ? 1 : 0))}" x2="${f(x2)}" y2="${f(y + 1)}"/>`,
    )
    parts.push(tick(x1, y), tick(x2, y))
    const small = Math.abs(x2 - x1) < 7
    parts.push(
      `<text class="dimtext" x="${f((x1 + x2) / 2)}" y="${f(y - (small ? 2.6 : 0.8))}" font-size="2.5" text-anchor="middle">${esc(dm.text)}</text>`,
    )
  } else {
    const x = X(dm.at)
    const y1 = Y(dm.from)
    const y2 = Y(dm.to)
    parts.push(`<line class="dim" x1="${f(x)}" y1="${f(y1 + 1)}" x2="${f(x)}" y2="${f(y2 - 1)}"/>`)
    parts.push(tick(x, y1), tick(x, y2))
    const cy = (y1 + y2) / 2
    parts.push(
      `<text class="dimtext" x="${f(x - 0.8)}" y="${f(cy)}" font-size="2.5" text-anchor="middle" transform="rotate(-90 ${f(x - 0.8)} ${f(cy)})">${esc(dm.text)}</text>`,
    )
  }
  return parts.join('')
}

export function keyPlanSvg(plan: PlanV1, d: ElevationDrawing, box = KEY): string {
  const walls = plan.walls ?? []
  if (!walls.length) return ''
  const xs = walls.flatMap((w) => [w.a.x, w.b.x])
  const ys = walls.flatMap((w) => [w.a.y, w.b.y])
  const minX = Math.min(...xs) - 300
  const minY = Math.min(...ys) - 300
  const spanX = Math.max(...xs) + 300 - minX
  const spanY = Math.max(...ys) + 300 - minY
  const k = Math.min(box.w / spanX, (box.h - 6) / spanY)
  const tx = box.x + (box.w - spanX * k) / 2
  const ty = box.y + 6 + (box.h - 6 - spanY * k) / 2
  const M = (p: P): P => [tx + (p[0] - minX) * k, ty + (p[1] - minY) * k]
  const out: string[] = [
    `<g class="keyplan">`,
    `<text x="${box.x}" y="${box.y + 3}" font-size="3" font-weight="bold">索引圖</text>`,
  ]
  for (const r of plan.rooms ?? []) {
    const pts = r.polygon.map((p) => M(pt(p)).map(f).join(',')).join(' ')
    out.push(`<polygon class="${r.id === d.roomId ? 'key-cur' : 'key-room'}" points="${pts}"/>`)
  }
  for (const w of walls) {
    const [x1, y1] = M(pt(w.a))
    const [x2, y2] = M(pt(w.b))
    out.push(`<line class="key-wall" x1="${f(x1)}" y1="${f(y1)}" x2="${f(x2)}" y2="${f(y2)}"/>`)
  }
  const [fx1, fy1] = M(d.face.start)
  const [fx2, fy2] = M(d.face.end)
  out.push(`<line class="key-face" x1="${f(fx1)}" y1="${f(fy1)}" x2="${f(fx2)}" y2="${f(fy2)}"/>`)
  // arrow: from inside the room toward the face midpoint
  const mid = scale(add(d.face.start, d.face.end), 0.5)
  const tip = M(add(mid, scale(d.face.normal, 250)))
  const tail = M(add(mid, scale(d.face.normal, 1200)))
  const dir = sub(tip, tail)
  const L = Math.hypot(dir[0], dir[1]) || 1
  const u: P = [dir[0] / L, dir[1] / L]
  const n: P = [-u[1], u[0]]
  const h1 = add(tip, add(scale(u, -2.2), scale(n, 1.3)))
  const h2 = add(tip, add(scale(u, -2.2), scale(n, -1.3)))
  out.push(
    `<line class="key-face" x1="${f(tail[0])}" y1="${f(tail[1])}" x2="${f(tip[0])}" y2="${f(tip[1])}" style="stroke-width:.5"/>`,
  )
  out.push(
    `<polygon class="arrow" points="${f(tip[0])},${f(tip[1])} ${f(h1[0])},${f(h1[1])} ${f(h2[0])},${f(h2[1])}"/>`,
  )
  out.push(
    `<text x="${f(tail[0])}" y="${f(tail[1] + 3.5)}" font-size="3" text-anchor="middle" fill="#6F1710">${esc(d.letter)}</text>`,
  )
  out.push('</g>')
  return out.join('\n')
}
