import { expect, it } from 'vitest'
import { angle, clashes, snap } from './snap'
import type { FurnitureInstance, Wall } from '../plan/types.gen'
const w: Wall = { id: 'w', a: { x: 0, y: 0 }, b: { x: 3000, y: 0 }, thickness: 200, kind: 'interior' }
const f: FurnitureInstance = {
  id: 'f',
  catalogId: 's',
  at: { x: 500, y: 320 },
  size: { w: 600, d: 400, h: 800 },
  rotation: 0,
}
it('snaps 15° turns and supports free rotation', () => {
  expect(angle(-16)).toBe(345)
  expect(angle(7.6)).toBe(15)
  expect(angle(361, true)).toBe(1)
})
it('aligns the back at the clear face independent of wall direction', () => {
  const placed = snap({ ...f, rotation: 15 }, [500, 450], [{ ...w, a: w.b, b: w.a }])
  expect(placed).toMatchObject({ at: { x: 500, y: 300 }, rotation: 0 })
  expect(clashes(placed, [w])).toBe(false)
  expect(clashes({ ...placed, rotation: 45 }, [w])).toBe(true)
  expect(snap({ ...f, rotation: 180 }, [500, -350], [w]).at.y).toBe(-300)
})
it('respects finite extents, distance, angle and Shift', () => {
  expect(snap(f, [3100, 320], [w]).at.y).toBe(320)
  expect(snap(f, [500, 451], [w]).at.y).toBe(451)
  expect(snap({ ...f, rotation: 16 }, [500, 320], [w]).at.y).toBe(320)
  expect(snap(f, [500, 320], [w], true).at.y).toBe(320)
})
