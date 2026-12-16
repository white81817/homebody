/**
 * Minimal ASCII DXF writer (R12 / AC1009 entity subset: LAYER table, LINE, TEXT).
 *
 * - Units are mm ($INSUNITS = 4 for readers that honour it).
 * - Non-ASCII text is written as \U+XXXX escapes; the STANDARD text style points at a CJK
 *   font name so CAD programs that have it render 中文.
 * - Dimensions are exploded into LINE + TEXT (no DIMENSION entities / dimstyles).
 * - Several elevations are laid out side by side in model space.
 */
import type { Dim, ElevationDrawing } from './elevation'
import { DIM_GAP } from './elevation'

export const LAYERS = {
  wall: 'A-WALL',
  open: 'A-OPEN',
  furn: 'A-FURN',
  dims: 'A-DIMS',
  text: 'A-TEXT',
} as const

type Layer = (typeof LAYERS)[keyof typeof LAYERS]

/** Escape text for DXF: non-ASCII → \U+XXXX (astral chars as surrogate pairs). */
export function dxfText(s: string): string {
  let out = ''
  for (let i = 0; i < s.length; i++) {
    const c = s.charCodeAt(i)
    if (c < 128) out += c < 32 ? ' ' : s[i]
    else out += `\\U+${c.toString(16).toUpperCase().padStart(4, '0')}`
  }
  return out
}

const num = (n: number) => {
  const r = Math.round(n * 1000) / 1000
  return Number.isInteger(r) ? r.toFixed(1) : String(r)
}

export class DxfWriter {
  private ents: string[] = []

  line(layer: Layer, x1: number, y1: number, x2: number, y2: number): void {
    this.ents.push('0', 'LINE', '8', layer, '10', num(x1), '20', num(y1), '30', '0.0', '11', num(x2), '21', num(y2), '31', '0.0')
  }

  rect(layer: Layer, x0: number, y0: number, x1: number, y1: number): void {
    this.line(layer, x0, y0, x1, y0)
    this.line(layer, x1, y0, x1, y1)
    this.line(layer, x1, y1, x0, y1)
    this.line(layer, x0, y1, x0, y0)
  }

  /** align: 0 left, 1 centre (baseline), rotation in degrees. */
  text(layer: Layer, x: number, y: number, height: number, value: string, align: 0 | 1 = 0, rotation = 0): void {
    const e = ['0', 'TEXT', '8', layer, '10', num(x), '20', num(y), '30', '0.0', '40', num(height), '1', dxfText(value), '7', 'STANDARD']
    if (rotation) e.push('50', num(rotation))
    if (align) e.push('72', String(align), '11', num(x), '21', num(y), '31', '0.0')
    this.ents.push(...e)
  }

  toString(): string {
    const layers = Object.values(LAYERS)
    const colors: Record<string, number> = { 'A-WALL': 7, 'A-OPEN': 4, 'A-FURN': 3, 'A-DIMS': 1, 'A-TEXT': 7 }
    const head = [
      '0', 'SECTION', '2', 'HEADER',
      '9', '$ACADVER', '1', 'AC1009',
      '9', '$INSUNITS', '70', '4',
      '9', '$DWGCODEPAGE', '3', 'ANSI_950',
      '0', 'ENDSEC',
      '0', 'SECTION', '2', 'TABLES',
      '0', 'TABLE', '2', 'LTYPE', '70', '1',
      '0', 'LTYPE', '2', 'CONTINUOUS', '70', '0', '3', 'Solid line', '72', '65', '73', '0', '40', '0.0',
      '0', 'ENDTAB',
      '0', 'TABLE', '2', 'LAYER', '70', String(layers.length),
      ...layers.flatMap((l) => ['0', 'LAYER', '2', l, '70', '0', '62', String(colors[l]), '6', 'CONTINUOUS']),
      '0', 'ENDTAB',
      '0', 'TABLE', '2', 'STYLE', '70', '1',
      '0', 'STYLE', '2', 'STANDARD', '70', '0', '40', '0.0', '41', '1.0', '50', '0.0', '71', '0', '42', '2.5', '3', 'msjh.ttc', '4', '',
      '0', 'ENDTAB',
      '0', 'ENDSEC',
      '0', 'SECTION', '2', 'ENTITIES',
    ]
    const tail = ['0', 'ENDSEC', '0', 'EOF']
    return [...head, ...this.ents, ...tail].join('\r\n') + '\r\n'
  }
}

const TEXT_H = 100 // mm in model space (≈ 2 mm at 1:50)

function drawDim(w: DxfWriter, dm: Dim, ox: number): void {
  if (dm.orient === 'h') {
    const y = dm.at
    const x1 = ox + dm.from
    const x2 = ox + dm.to
    w.line(LAYERS.dims, x1 - 50, y, x2 + 50, y)
    const yRef = dm.at < 0 ? -50 : dm.at - DIM_GAP / 2
    w.line(LAYERS.dims, x1, yRef, x1, y - 50)
    w.line(LAYERS.dims, x2, yRef, x2, y - 50)
    w.line(LAYERS.dims, x1 - 40, y - 40, x1 + 40, y + 40)
    w.line(LAYERS.dims, x2 - 40, y - 40, x2 + 40, y + 40)
    w.text(LAYERS.dims, (x1 + x2) / 2, y + 40, TEXT_H, dm.text, 1)
  } else {
    const x = ox + dm.at
    w.line(LAYERS.dims, x, dm.from - 50, x, dm.to + 50)
    w.line(LAYERS.dims, x - 40, dm.from - 40, x + 40, dm.from + 40)
    w.line(LAYERS.dims, x - 40, dm.to - 40, x + 40, dm.to + 40)
    w.text(LAYERS.dims, x - 40, (dm.from + dm.to) / 2, TEXT_H, dm.text, 1, 90)
  }
}

export function elevationsToDxf(drawings: ElevationDrawing[], projectName = ''): string {
  const w = new DxfWriter()
  let ox = 0
  for (const d of drawings) {
    w.line(LAYERS.wall, ox - 300, 0, ox + d.width + 300, 0)
    w.rect(LAYERS.wall, ox, 0, ox + d.width, d.height)
    for (const o of d.openings) {
      w.rect(LAYERS.open, ox + o.x0, o.sill, ox + o.x1, o.head)
      if (o.type === 'window' && o.x1-o.x0>100 && o.head-o.sill>100) w.rect(LAYERS.open, ox + o.x0 + 50, o.sill + 50, ox + o.x1 - 50, o.head - 50)
      if (o.type === 'door' && o.hinge) {
        const hx = ox + (o.hinge === 'left' ? o.x0 : o.x1)
        const lx = ox + (o.hinge === 'left' ? o.x1 : o.x0)
        const my = (o.sill + o.head) / 2
        w.line(LAYERS.open, lx, o.sill, hx, my)
        w.line(LAYERS.open, hx, my, lx, o.head)
      }
      if (o.type === 'sliding_door') w.line(LAYERS.open, ox + (o.x0 + o.x1) / 2, o.sill, ox + (o.x0 + o.x1) / 2, o.head)
      if (o.label) w.text(LAYERS.text, ox + (o.x0 + o.x1) / 2, o.head - 150, TEXT_H, o.label, 1)
    }
    for (const f of d.furniture) {
      w.rect(LAYERS.furn, ox + f.x0, f.y0, ox + f.x1, f.y1)
      if (f.label) w.text(LAYERS.furn, ox + (f.x0 + f.x1) / 2, (f.y0 + f.y1) / 2, TEXT_H, (f.against?'':'投影 ')+f.label, 1)
    }
    for (const dm of d.dims) drawDim(w, dm, ox)
    w.text(LAYERS.text, ox, d.height + 300, TEXT_H * 2, d.title + "  CH " + d.ceiling)
    w.text(LAYERS.text, ox, d.height + 600, TEXT_H, `${projectName} 單位：mm 示意圖，尺寸及高度須現場確認`)
    ox += d.width + 3 * DIM_GAP + 1500
  }
  return w.toString()
}

/** Parse DXF group-code pairs (used by tests and as a sanity check). */
export function parseDxfPairs(src: string): [number, string][] {
  const lines = src.split(/\r?\n/)
  const out: [number, string][] = []
  for (let i = 0; i + 1 < lines.length; i += 2) {
    const code = Number(lines[i].trim())
    if (!Number.isInteger(code)) throw new Error(`bad group code at line ${i + 1}: ${lines[i]}`)
    out.push([code, lines[i + 1]])
  }
  return out
}
