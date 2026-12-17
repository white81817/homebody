import { describe, expect, it } from 'vitest'
import { loadSamplePlan, rng } from '../../test/fixtures'
import { type GraphWall, derivePlan, findFaces, normalizeWalls, pt } from './derive'
import { type P, canonicalPolygon, signedArea } from './geom'
import type { PlanV1, Wall } from './types.gen'
import { outputIssues } from './issues'

const canon = (poly: readonly P[]) => JSON.stringify(canonicalPolygon(poly))
const roomsByName = (plan: PlanV1) =>
  Object.fromEntries((plan.rooms ?? []).map((r) => [r.name, [r.type, canon(r.polygon.map(pt))]]))

/** Port of backend/tests/test_rooms.py::faces_of (walls already meet at endpoints or are split by normalizeWalls). */
function facesOf(walls: [P, P, number][]) {
  const plan: PlanV1 = {
    id: 't',
    name: 't',
    meta: { createdAt: '', updatedAt: '' },
    walls: walls.map(([a, b, t], i) => ({ id: `w${i + 1}`, a: { x: a[0], y: a[1] }, b: { x: b[0], y: b[1] }, thickness: t, kind: 'interior' })),
  }
  const n = normalizeWalls(plan).plan
  const res = findFaces((n.walls ?? []).map((w) => ({ id: w.id, a: pt(w.a), b: pt(w.b), thickness: w.thickness })))
  return { polys: res.faces.map((f) => canon(f.clear)).sort(), res }
}

const RECT: [P, P, number][] = [
  [[0, 0], [6000, 0], 200],
  [[6000, 0], [6000, 4000], 200],
  [[0, 4000], [6000, 4000], 200],
  [[0, 0], [0, 4000], 200],
]
const DIVIDER: [P, P, number] = [[3000, 0], [3000, 4000], 100]
const LEFT = canon([[100, 100], [2950, 100], [2950, 3900], [100, 3900]])
const RIGHT = canon([[3050, 100], [5900, 100], [5900, 3900], [3050, 3900]])

describe('findFaces — backend/tests/test_rooms.py parity', () => {
  it('divider touching unsplit walls gives two rooms', () => {
    expect(facesOf([...RECT, DIVIDER]).polys).toEqual([LEFT, RIGHT].sort())
  })

  it('split T joints and rotated edge lists are identical', () => {
    const split: [P, P, number][] = [
      [[0, 0], [3000, 0], 200],
      [[3000, 0], [6000, 0], 200],
      [[6000, 0], [6000, 4000], 200],
      [[3000, 4000], [6000, 4000], 200],
      [[0, 4000], [3000, 4000], 200],
      [[0, 0], [0, 4000], 200],
      DIVIDER,
    ]
    for (let k = 0; k < split.length; k++) {
      const rotated = [...split.slice(k), ...split.slice(0, k)]
      expect(facesOf(rotated).polys).toEqual([LEFT, RIGHT].sort())
    }
  })

  it('rectangle subdivided into 17 edges is one room', () => {
    const w: [P, P, number][] = []
    const xs = [0, 1000, 2000, 3000, 4000, 5000, 6000]
    const ys = [0, 1000, 2000, 3000, 4000]
    for (let i = 0; i + 1 < xs.length; i++) {
      w.push([[xs[i], 0], [xs[i + 1], 0], 200])
      w.push([[xs[i], 4000], [xs[i + 1], 4000], 200])
    }
    for (let i = 0; i + 1 < ys.length; i++) w.push([[6000, ys[i]], [6000, ys[i + 1]], 200])
    w.push([[0, 0], [0, 4000], 200])
    expect(w).toHaveLength(17)
    expect(facesOf(w).polys).toEqual([canon([[100, 100], [5900, 100], [5900, 3900], [100, 3900]])])
  })

  it('wall order and direction do not matter', () => {
    const walls: [P, P, number][] = [...RECT, DIVIDER, [[3000, 2000], [6000, 2000], 100]]
    const ref = facesOf(walls).polys
    expect(ref).toHaveLength(3)
    const r = rng(3)
    for (let i = 0; i < 20; i++) {
      const w = [...walls].sort(() => r() - 0.5).map(([a, b, t]) => (r() < 0.5 ? [b, a, t] : [a, b, t]) as [P, P, number])
      expect(facesOf(w).polys).toEqual(ref)
    }
  })

  it('dangling stub is pruned and reported', () => {
    const { polys, res } = facesOf([...RECT, [[3000, 0], [3000, 1500], 100]])
    expect(polys).toEqual([canon([[100, 100], [5900, 100], [5900, 3900], [100, 3900]])])
    expect(res.danglingWallIds).toHaveLength(1)
  })

  it('open shape has no room', () => {
    const { polys, res } = facesOf(RECT.slice(0, 3))
    expect(polys).toEqual([])
    expect(res.danglingWallIds).toHaveLength(3)
  })

  it('L-shaped room and edge sides', () => {
    const walls: GraphWall[] = [
      { id: 't', a: [0, 0], b: [4000, 0], thickness: 200 },
      { id: 'r1', a: [4000, 0], b: [4000, 2000], thickness: 200 },
      { id: 'm', a: [2000, 2000], b: [4000, 2000], thickness: 200 },
      { id: 'r2', a: [2000, 2000], b: [2000, 4000], thickness: 200 },
      { id: 'b', a: [0, 4000], b: [2000, 4000], thickness: 200 },
      { id: 'l', a: [0, 0], b: [0, 4000], thickness: 200 },
    ]
    const res = findFaces(walls)
    expect(res.faces).toHaveLength(1)
    const f = res.faces[0]
    expect(canon(f.clear)).toBe(canon([[100, 100], [3900, 100], [3900, 1900], [1900, 1900], [1900, 3900], [100, 3900]]))
    expect(signedArea(f.clear)).toBeGreaterThan(0)
    const sides = Object.fromEntries(f.clearEdges.filter((e) => e).map((e) => [e!.wallId, e!.side]))
    expect(sides.t).toBe('right')
    expect(sides.l).toBe('left')
  })
})

describe('derivePlan — golden against backend/fixtures/sample_2r2l.expected.json', () => {
  const expected = loadSamplePlan()

  it('re-deriving the expected plan reproduces its rooms exactly', () => {
    const { plan, diagnostics } = derivePlan(expected)
    expect(roomsByName(plan)).toEqual(roomsByName(expected))
    expect((plan.rooms ?? []).map((r) => [r.id, r.name, r.type, r.areaPing])).toEqual(
      (expected.rooms ?? []).map((r) => [r.id, r.name, r.type, r.areaPing]),
    )
    expect(plan.walls).toEqual(expected.walls)
    expect(plan.openings).toEqual(expected.openings)
    expect(diagnostics.danglingWallIds).toEqual([])
    expect(diagnostics.lostRooms).toEqual([])
    expect(outputIssues(plan).map(i=>i.code)).toEqual(['NEEDS_CALIBRATION'])
  })

  it('room edges reference the right wall sides (backend test_room_edges_reference_the_right_wall_sides)', () => {
    const { plan } = derivePlan(expected)
    const walls = new Map((plan.walls ?? []).map((w) => [w.id, w]))
    const master = plan.rooms!.find((r) => r.name === '主臥室')!
    expect(master.edges).toHaveLength(master.polygon.length)
    master.edges!.forEach((e, i) => {
      expect(e).not.toBeNull()
      const p = master.polygon[i]
      const q = master.polygon[(i + 1) % master.polygon.length]
      const w = walls.get(e!.wallId)!
      if (p.y === q.y) expect(Math.abs(p.y - w.a.y)).toBe(w.thickness / 2)
      else expect(Math.abs(p.x - w.a.x)).toBe(w.thickness / 2)
    })
    const top = master.edges!.find((_, i) => master.polygon[i].y === 100)!
    expect(walls.get(top.wallId)!.a.y).toBe(0)
    expect(top.side).toBe('right')
    const bath = plan.rooms!.find((r) => r.name === '衛浴')!
    const ms = Object.fromEntries(master.edges!.map((e) => [e!.wallId, e!.side]))
    const bs = Object.fromEntries(bath.edges!.filter(Boolean).map((e) => [e!.wallId, e!.side]))
    const common = Object.keys(ms).filter((k) => k in bs)
    expect(common.length).toBeGreaterThan(0)
    for (const k of common) expect(ms[k]).not.toBe(bs[k])
  })

  it.each([0, 1, 2, 3, 4, 5, 6, 7])('shuffled + reversed walls give the same rooms (seed %i)', (seed) => {
    const r = rng(seed)
    const walls = [...(expected.walls ?? [])]
      .sort(() => r() - 0.5)
      .map((w): Wall => (r() < 0.5 ? { ...w, a: w.b, b: w.a } : w))
    // reversing a wall must keep its openings in place: re-host them via absolute coordinates
    const plan = derivePlan({ ...expected, walls, openings: [] }).plan
    expect(roomsByName(plan)).toEqual(roomsByName(expected))
  })

  it('merging walls back into unsplit runs gives the same rooms', () => {
    // replace the split top exterior (w1,w3,w5) with one 9600 mm wall: normalizeWalls must split it again
    const walls = (expected.walls ?? []).filter((w) => !['w1', 'w3', 'w5'].includes(w.id))
    walls.push({ id: 'w99', a: { x: 0, y: 0 }, b: { x: 9600, y: 0 }, thickness: 200, kind: 'exterior' })
    const plan = derivePlan({ ...expected, walls, openings: [] }).plan
    expect(roomsByName(plan)).toEqual(roomsByName(expected))
  })
})
