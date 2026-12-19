// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { create, act } from '@react-three/test-renderer'
import { Box3, type Camera, type Mesh, type MeshStandardMaterial, Vector3 } from 'three'
import { readFileSync } from 'node:fs'
import { Architecture, Walker, Orbit } from './Viewer'
import { buildSpace } from './lib/plan/space'
import { api } from './lib/api'
import type { CatalogItem, FurnitureInstance, PlanV1 } from './lib/plan/types.gen'

vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true)
const plan: PlanV1 = JSON.parse(readFileSync('../backend/fixtures/sample_2r2l.expected.json', 'utf8'))
const space = buildSpace(plan)
afterEach(() => {
  vi.restoreAllMocks()
})
it('builds actual room slabs, wall sections and walk ceilings', async () => {
  const scene = await create(<Architecture plan={plan} space={space} walking cut={false} />)
  const meshes = scene.scene.findAllByType('Mesh')
  expect(meshes.length).toBe(space.blocks.length + 14)
  const bounds = new Box3().setFromObject(meshes[0].instance)
  expect(bounds.min.x).toBeCloseTo(0.1)
  expect(bounds.max.z).toBeCloseTo(3.54)
  expect(bounds.max.y).toBeCloseTo(0)
  await scene.unmount()
})
it('moves the first-person camera through walls and beyond the floor, resets keys on blur and exits', async () => {
  let camera!: Camera
  const exit = vi.fn()
  const scene = await create(<Walker space={space} start={[2850, 4300]} facing={[0, -1]} exit={exit} />, {
    onCreated: (s) => {
      camera = s.camera
    },
  })
  window.dispatchEvent(new KeyboardEvent('keydown', { code: 'KeyW' }))
  await scene.advanceFrames(20, 0.1)
  expect(camera.position.toArray()).toEqual([2.85, 1.6, expect.closeTo(-1.7)])
  window.dispatchEvent(new Event('blur'))
  await scene.advanceFrames(20, 0.1)
  expect(camera.position.z).toBeCloseTo(-1.7)
  window.dispatchEvent(new KeyboardEvent('keydown', { code: 'Escape' }))
  expect(exit).toHaveBeenCalled()
  await scene.unmount()
})
it('uses the saved snapshot and clockwise plan rotation in the orbit scene', async () => {
  vi.spyOn(api, 'item').mockResolvedValue({ model: { kind: 'parametric', primitive: 'sofa' } } as CatalogItem)
  const f = {
    id: 'chair',
    catalogId: 'test',
    at: { x: 1200, y: 800 },
    rotation: 90,
    size: { w: 2000, h: 850, d: 900 },
  }
  const tools = { plan: { ...plan, furniture: [f] }, selection: '', select: vi.fn(), commit: vi.fn() }
  let camera!: Camera, canvas!: HTMLCanvasElement
  const scene = await create(<Orbit tools={tools} center={[4, 4]} span={10} />, {
    onCreated: (s) => {
      camera = s.camera
      canvas = s.gl.domElement
    },
  })
  await act(async () => {
    await Promise.resolve()
  })
  const item = scene.scene.find((node) => node.instance.userData.itemId === f.id)
  expect(item.children.length).toBeGreaterThan(2)
  const bounds = new Box3().setFromObject(item.instance)
  expect(bounds.getSize(new Vector3()).toArray()).toEqual([
    expect.closeTo(0.9),
    expect.closeTo(0.85),
    expect.closeTo(2),
  ])
  expect(item.instance.position.toArray()).toEqual([1.2, 0, 0.8])
  camera.updateMatrixWorld()
  const point = new Vector3(1.2, 0.4, 0.8).project(camera)
  canvas.getBoundingClientRect = () => new DOMRect(0, 0, 800, 600)
  canvas.setPointerCapture = vi.fn()
  function pointer(type: string, dx: number) {
    canvas.dispatchEvent(
      new MouseEvent(type, { clientX: 400 * (1 + point.x) + dx, clientY: 300 * (1 - point.y), button: 0 }),
    )
  }
  await act(async () => {
    pointer('pointerdown', 0)
    pointer('pointermove', 45)
    pointer('pointerup', 45)
  })
  expect(tools.select).toHaveBeenCalledWith(f.id)
  expect(tools.commit).toHaveBeenCalledTimes(1)
  expect(tools.commit.mock.calls[0][0].furniture[0].at.x).toBeGreaterThan(f.at.x)
  await scene.unmount()
})

it('keeps every built-in parametric model inside the saved footprint, including retired products', async () => {
  const { default: FurnitureModel } = await import('./FurnitureModel')
  const items: CatalogItem[] = ['catalog', 'legacy_catalog'].flatMap((file) =>
    JSON.parse(readFileSync('../backend/fixtures/' + file + '.json', 'utf8')),
  )
  vi.spyOn(api, 'item').mockImplementation(async (id) => items.find((i) => i.id === id)!)
  const scene = await create(
    <group>
      {items.map(({ id }) => (
        <FurnitureModel
          key={id}
          item={{
            id,
            catalogId: id,
            rotation: 0,
            at: { x: 0, y: 0 },
            size: { w: 1300, d: 750, h: 950 },
            color: '#123abc',
          }}
          selected={false}
        />
      ))}
    </group>,
  )
  await act(async () => {
    await Promise.resolve()
  })
  for (const { id, model } of items) {
    const node = scene.scene.find((n) => n.instance.userData.itemId === id)
    const painted = node.findAllByType('Mesh').some((part) => {
      const material = (part.instance as Mesh).material as MeshStandardMaterial
      return material.color.getHexString() === '123abc'
    })
    expect(painted, id).toBe(true)
    const bounds = new Box3().setFromObject(node.instance)
    expect(bounds.min.toArray(), id).toEqual([
      expect.closeTo(-0.65),
      expect.closeTo(0),
      expect.closeTo(-0.375),
    ])
    expect(bounds.max.toArray(), id).toEqual([
      expect.closeTo(0.65),
      expect.closeTo(0.95),
      expect.closeTo(0.375),
    ])
    if (model.kind === 'parametric' && model.primitive !== 'box')
      expect(node.children.length, id).toBeGreaterThan(1)
  }
  await scene.unmount()
})

it('changes only the primary finish and restores its default PBR values', async () => {
  const { default: FurnitureModel } = await import('./FurnitureModel')
  vi.spyOn(api, 'item').mockResolvedValue({
    model: { kind: 'parametric', primitive: 'chair' },
  } as CatalogItem)
  const item = {
    id: 'chair',
    catalogId: 'finish-test',
    rotation: 0,
    at: { x: 0, y: 0 },
    size: { w: 500, d: 550, h: 800 },
  }
  const model = (appearance: Partial<FurnitureInstance>) => (
    <FurnitureModel item={{ ...item, ...appearance }} selected={false} />
  )
  const scene = await create(model({}))
  const surfaces = () =>
    scene.scene.findAllByType('Mesh').map((node) => {
      const m = (node.instance as Mesh).material as MeshStandardMaterial
      return [m.color.getHexString(), m.roughness, m.metalness, m.opacity, m.transparent, m.depthWrite]
    })
  const initial = surfaces()
  expect(initial[0]).toEqual(['f1e9dc', 0.85, 0, 1, false, true])
  await scene.update(model({ color: '#123456' }))
  expect(surfaces()[0]).toEqual(['123456', 0.85, 0, 1, false, true])
  await scene.update(model({ material: 'metal' }))
  expect(surfaces()[0]).toEqual(['a3a7a6', 0.3, 0.85, 1, false, true])
  await scene.update(model({ color: '#6F1710', material: 'glass' }))
  expect(surfaces()[0]).toEqual(['6f1710', 0.05, 0, 0.4, true, false])
  expect(surfaces().at(-1)).toEqual(initial.at(-1))
  await scene.update(model({}))
  expect(surfaces()).toEqual(initial)
  await scene.unmount()
})
