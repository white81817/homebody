import { expect, it } from 'vitest'
import { loadSamplePlan } from '../../test/fixtures'
import { calibrate, calibrateArea, interiorArea, PING_M2 } from './edit'
import { outputIssues, scaleConfirmed } from './issues'

it('requires an explicit scale even on a legacy plan with good printed dimensions', () => {
  const p = loadSamplePlan()
  expect(p.extraction!.needsCalibration).toBe(false)
  expect(scaleConfirmed(p)).toBe(false)
  const room = p.rooms!.find((r) => r.type === 'bedroom')!
  const rooms = [room.id]
  const measured = interiorArea(p, rooms)
  const next = calibrateArea(p, measured * 4, rooms)
  expect(next.source?.transform.mmPerPx).toBe(20)
  expect(interiorArea(next, rooms)).toBeCloseTo(measured * 4)
  expect(outputIssues(next)).toEqual([])
  expect(scaleConfirmed(JSON.parse(JSON.stringify(next)))).toBe(true)
  expect(interiorArea(p, [p.rooms!.find((r) => r.type === 'balcony')!.id])).toBeGreaterThan(0)
  expect(
    interiorArea({
      ...p,
      rooms: [{ ...room, name: '工作陽臺', type: 'utility' }],
    }),
  ).toBeGreaterThan(0)
  expect(calibrateArea(p, 0)).toBe(p)
  expect(calibrateArea(p, 1, ['missing'])).toBe(p)
  expect(calibrateArea(p, Infinity)).toBe(p)
})

it('supports both confirmation methods for scans without an image', () => {
  const p = { ...loadSamplePlan(), source: null, extraction: null }
  expect(scaleConfirmed(p)).toBe(false)
  const next = calibrateArea(p, 20 * PING_M2)
  expect(next.scaleConfirmation).toBe('user_area')
  expect(interiorArea(next) / PING_M2).toBeCloseTo(20, 1)
  expect(outputIssues(next)).toEqual([])
  expect(scaleConfirmed(calibrate(p, [0, 0], [1000, 0], 1000))).toBe(true)
})
