import { expect, it } from 'vitest'
import { pinchStep } from './pinch'
import { snapSheet } from './sheet'
const box = { x: 0, y: 0, w: 820, h: 410 }
it('anchors the old midpoint at the new midpoint in a letterboxed viewport', () => {
  expect(
    pinchStep(
      [
        [0, 0],
        [100, 0],
      ],
      [
        [-30, 10],
        [170, 10],
      ],
      box,
      410,
      800,
    ),
  ).toEqual({ x: 235, y: 92.5, w: 410, h: 205 })
})
it('pans without changing scale', () => {
  expect(
    pinchStep(
      [
        [0, 0],
        [100, 0],
      ],
      [
        [5, -4],
        [105, -4],
      ],
      box,
      410,
      800,
    ),
  ).toEqual({ ...box, x: -10, y: 8 })
})
it('clamps zoom and ignores coincident fingers', () => {
  const zoom = (d: number) =>
    pinchStep(
      [
        [0, 0],
        [100, 0],
      ],
      [
        [0, 0],
        [d, 0],
      ],
      box,
      410,
      800,
    )
  expect(zoom(0)).toEqual(box)
  expect(zoom(1000).w).toBeCloseTo(820 * 0.35)
  expect(zoom(0.01).w).toBe(820 * 600)
})
it('toggles on taps and steps between sheet heights on swipes', () => {
  expect(snapSheet('peek', 1)).toBe('half')
  expect(snapSheet('half', 0)).toBe('peek')
  expect(snapSheet('half', -40)).toBe('full')
  expect(snapSheet('full', 50)).toBe('half')
  expect(snapSheet('half', 50)).toBe('peek')
})
