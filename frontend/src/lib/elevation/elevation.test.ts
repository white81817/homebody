import { describe, expect, it } from 'vitest'
import DxfParser from 'dxf-parser'
import { loadSamplePlan } from '../../test/fixtures'
import { deriveRooms } from '../plan/derive'
import { planElevations, roomElevations } from './elevation'
import { elevationSvg, STAMP } from './svg'
import { elevationsToDxf, parseDxfPairs, dxfText } from './dxf'
import type { FurnitureInstance } from '../plan/types.gen'

const { plan } = deriveRooms(loadSamplePlan())
const master = plan.rooms!.find((r) => r.name === '主臥室')!
const sheets = roomElevations(plan, master)
const top = sheets[0]
const opts = { projectName: '家 <測試> & "客廳"', date: '2026/12/17' }

describe('主臥室', () => {
  it('labels clear faces clockwise from the top', () => {
    expect(sheets.map((d) => [d.letter, d.face.dir])).toEqual([
      ['A', [1, 0]],
      ['B', [0, 1]],
      ['C', [-1, 0]],
      ['D', [0, -1]],
    ])
  })
  it('closes the 1100 + 1800 + 540 width chain in clear coordinates', () => {
    expect(top.width).toBe(3440)
    expect(top.dims.filter((d) => d.orient === 'h').map((d) => d.text)).toEqual(['1100', '1800', '540', '3440'])
    expect(top.openings[0]).toMatchObject({ x0: 1100, x1: 2900, sill: 900, head: 2300 })
    expect(top.dims.filter((d) => d.orient === 'v').map((d) => d.text)).toEqual(
      expect.arrayContaining(['900', '1400', '2300', '3000']),
    )
  })
  it('mirrors a shared door and hinge from the opposite side', () => {
    const doors = planElevations(plan).flatMap((d) => d.openings.filter((o) => o.id === 'o5'))
    expect(doors).toHaveLength(2)
    expect(doors[0]).toMatchObject({ x0: 240, x1: 1140, hinge: 'left', swingsIn: true })
    expect(doors[1]).toMatchObject({ hinge: 'right', swingsIn: false })
  })
  it('dimensions furniture on the right side of the wall only', () => {
    const f: FurnitureInstance = {
      id: 'f',
      catalogId: 'ikea-20351884',
      label: 'KALLAX',
      size: { w: 770, h: 1470, d: 390 },
      rotation: 0,
      at: { x: 700, y: 295 },
    }
    const ds = planElevations({ ...plan, furniture: [f] })
    const a = ds[0]
    expect(a.furniture[0]).toMatchObject({ against: true, x0: 215, x1: 985, y0: 0, y1: 1470 })
    expect(elevationSvg(a, plan, opts)).toContain('KALLAX')
    expect(elevationsToDxf([a])).toContain('KALLAX')
    expect(a.dims.slice(-2).map((d) => d.text)).toEqual(['770', '1470'])
    expect(ds[3].furniture[0].against).toBe(false)
    expect(ds.filter((d) => d.roomId !== master.id).every((d) => !d.furniture.length)).toBe(true)
  })
  it('escapes labels and includes assumptions and an arrow in A3 SVG', () => {
    const svg = elevationSvg(top, plan, opts)
    for (const fragment of [
      '420mm',
      '297mm',
      '&lt;測試&gt; &amp; &quot;客廳&quot;',
      STAMP,
      'keyplan',
      'arrow',
      '預設牆高',
      '1100',
      '540',
      '2300',
    ])
      expect(svg).toContain(fragment)
    expect(svg).not.toMatch(/NaN|Infinity|<測試>/)
  })
})
describe('DXF', () => {
  it('parses as LINE and TEXT with layers, mm units and Chinese escapes', () => {
    const text = elevationsToDxf(sheets, opts.projectName)
    const doc = new DxfParser().parseSync(text)!
    expect(doc.header.$INSUNITS).toBe(4)
    expect(new Set(doc.entities.map((e) => e.type))).toEqual(new Set(['LINE', 'TEXT']))
    expect(doc.entities.some((e) => e.layer === 'A-OPEN')).toBe(true)
    expect(text).toContain(dxfText('主臥室'))
    const pairs = parseDxfPairs(text)
    expect(pairs).toContainEqual([1, '1100'])
    expect(pairs.at(-1)).toEqual([0, 'EOF'])
  })
  it('does not introduce group codes via labels', () => {
    expect(dxfText('家\n0\r\nENDSEC')).toBe('\\U+5BB6 0  ENDSEC')
  })
})
