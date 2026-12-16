import { it, expect } from 'vitest'
import { loadSamplePlan } from '../../test/fixtures'
import { deriveRooms } from './derive'
import {
  addWall,
  calibrate,
  deleteWall,
  moveNode,
  moveWall,
  moveOpeningTo,
  updateOpening,
  updateRoom,
} from './edit'
import { buildSpace, spawn, walk, lookout } from './space'
import { outputIssues } from './issues'

const plan = deriveRooms(loadSamplePlan()).plan
const space = buildSpace(plan)
it('cuts a sill and lintel with full-width glass at W1', () => {
  expect(
    space.blocks.filter((b) => b.wall.id === 'w1' && b.width === 1800).map((b) => [b.bottom, b.top, b.kind]),
  ).toEqual([
    [0, 900, 'solid'],
    [2300, 3000, 'solid'],
    [900, 2300, 'glass'],
  ])
})
it('spawns in 玄關 and walks through the shared portal', () => {
  const start = spawn(space, plan.rooms!)!
  expect(start[0]).toBeLessThan(1800)
  expect(walk(space, start, [2400, 0])[0]).toBeCloseTo(start[0] + 2400)
  expect(walk(space, [2850, 3000], [0, 1200])).toEqual([2850, 4200])
})
it('starts walk mode facing through the 玄關 door into the living room', () => {
  const start = spawn(space, plan.rooms!)!
  const [dx] = lookout(space, start)
  // 玄關 is a closet-sized room on the west side; the only long view is east through its door.
  expect(dx).toBeGreaterThan(0.7)
  expect(walk(space, start, [dx * 3000, 0])[0]).toBeGreaterThan(start[0] + 2000)
})
it('blocks walls, exterior exits, windows and jambs even at high speed', () => {
  expect(walk(space, [500, 4350], [-2000, 0])[0]).toBeGreaterThanOrEqual(350)
  expect(walk(space, [2200, 1200], [0, -5000])[1]).toBeGreaterThanOrEqual(350)
  expect(walk(space, [2450, 3000], [0, 1200])[1]).toBeLessThan(3600)
  expect(walk(space, [600, 350], [500, -500])).toEqual([expect.closeTo(1100), 350])
})
it.each([{ height: 1700 }, { sill: 10 }, { type: 'window' as const }, { width: 490 }])(
  'blocks unsafe portal %o',
  (patch) => {
    const next = buildSpace(updateOpening(plan, 'o5', patch))
    expect(walk(next, [2650, 3000], [0, 1200])[1]).toBeLessThan(3600)
  },
)
it('moves door offset and swing with its host on translation', () => {
  const moved = moveWall(plan, 'w10', [100, 600])
  expect(moved.openings!.find((o) => o.id === 'o5')).toEqual(plan.openings!.find((o) => o.id === 'o5'))
})
it('rebuilds collision on opening movement', () => {
  const s = buildSpace(moveOpeningTo(plan, 'o5', [2300, 3600]))
  expect(walk(s, [2850, 3000], [0, 1200])[1]).toBeLessThan(3600)
  expect(walk(s, [2300, 3000], [0, 1200])[1]).toBe(4200)
})
it('rescales registration and furniture centers while preserving dimensions', () => {
  const f = { at: { x: 500, y: 600 }, size: { w: 700, d: 500, h: 2100 }, id: 'f1', catalogId: 'c', rotation: 0 }
  const old = {
    ...plan,
    furniture: [f],
    extraction: {
      provider: 'mock' as const,
      at: '',
      model: '',
      imageSha256: '',
      promptVersion: '',
      needsCalibration: true,
    },
  }
  expect(outputIssues(old)[0].code).toBe('NEEDS_CALIBRATION')
  const p = calibrate(old, [0, 0], [1000, 0], 2000)
  expect(outputIssues(p)).toEqual([])
  expect(p.source!.transform).toEqual({ mmPerPx: 20, originPx: old.source!.transform.originPx })
  expect(p.furniture![0]).toEqual({ ...f, at: { x: 1000, y: 1200 } })
  expect(p.openings![0]).toMatchObject({ width: 3600, offset: 2400, sill: 900 })
})
it('keeps manual room labels across wall splits, movement and deletion', () => {
  const p = updateRoom(plan, 'r1', { name: '書房', ceilingHeight: 2600 })
  const split = addWall(p, [0, 2500], [3600, 2500])
  expect(split.rooms).toHaveLength(8)
  const divider = split.walls!.find((w) => w.a.y === 2500 && w.b.y === 2500)!
  const moved = moveNode(split, [0, 2500], [0, 2600])
  expect(moved.rooms![0]).toMatchObject({ name: '書房', ceilingHeight: 2600, type: 'study' })
  expect(deleteWall(moved, divider.id).rooms).toHaveLength(7)
})
