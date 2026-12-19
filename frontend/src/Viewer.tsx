import { cameraStep } from './lib/cameraStep'
import MobileSheet from './MobileSheet'
import { useFinishes } from './lib/three/finishes'
import type { Room } from './lib/plan/types.gen'
import { StylePanel } from './RoomFinishes'
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { Canvas, useThree, useFrame } from '@react-three/fiber'
import { DoubleSide, Plane, Raycaster, Shape, Vector2, Vector3, type Group, type Object3D } from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'
import { Footprints, Box, RotateCcw } from 'lucide-react'
import { type P, add, sub } from './lib/plan/geom'
import { pt } from './lib/plan/derive'
import type { FurnitureInstance, PlanV1, Pt } from './lib/plan/types.gen'
import { buildSpace, spawn, lookout, EYE, type Space } from './lib/plan/space'
import { replaceItem, snap } from './lib/furniture/snap'
import type { Tools } from './Workspace'
import FurnitureModel from './FurnitureModel'
import { FurnitureTools } from './Inspector'

function Slab({
  polygon,
  height,
  color,
  depth = 0,
}: {
  polygon: Pt[]
  height: number
  color: string
  depth?: number
}) {
  const shape = useMemo(() => new Shape(polygon.map((p) => new Vector2(p.x / 1000, -p.y / 1000))), [polygon])
  return (
    <mesh receiveShadow rotation-x={-Math.PI / 2} position-y={height / 1000}>
      {depth ? (
        <extrudeGeometry args={[shape, { depth: depth / 1000, bevelEnabled: false }]} />
      ) : (
        <shapeGeometry args={[shape]} />
      )}
      <meshStandardMaterial color={color} side={DoubleSide} />
    </mesh>
  )
}
type FinishProps = { room: Room; space: Space; height: number; cut: boolean }
function FinishedRoom({ room, space, height, cut }: FinishProps) {
  const group = useFinishes(room, space, height / 1000, cut)
  return <primitive object={group} />
}
export function Architecture({
  space,
  plan,
  walking,
  cut,
}: {
  space: Space
  plan: PlanV1
  walking: boolean
  cut: boolean
}) {
  return (
    <>
      {plan.rooms?.map((r) => (
        <group key={r.id}>
          <Slab
            polygon={r.polygon}
            height={-30}
            depth={30}
            color={
              ['bathroom', 'balcony', 'kitchen'].includes(r.type)
                ? '#bccbc6'
                : r.type.includes('bedroom')
                  ? '#d4b18b'
                  : '#e5cda9'
            }
          />
          {r.finishes && (
            <FinishedRoom
              room={r}
              space={space}
              height={r.ceilingHeight ?? plan.defaults?.ceilingHeight ?? 2800}
              cut={cut}
            />
          )}
          {walking && !r.finishes?.ceiling && (
            <Slab
              polygon={r.polygon}
              height={r.ceilingHeight ?? plan.defaults?.ceilingHeight ?? 2800}
              color="#fffaf0"
            />
          )}
        </group>
      ))}
      {plan.columns?.map((c) => (
        <Slab
          key={c.id}
          polygon={c.polygon}
          height={0}
          depth={cut ? 1200 : (plan.defaults?.wallHeight ?? 3000)}
          color="#f5f2e9"
        />
      ))}
      {space.blocks.map((b, i) => {
        const h = (cut ? Math.min(1200, b.top) : b.top) - b.bottom
        if (h <= 0) return null
        const glass = b.kind === 'glass'
        return (
          <mesh
            key={i}
            castShadow={!glass}
            receiveShadow
            position={[b.center[0] / 1000, (b.bottom + h / 2) / 1000, b.center[1] / 1000]}
            rotation-y={-Math.atan2(b.axis[1], b.axis[0])}
          >
            <boxGeometry args={[b.width / 1000, h / 1000, glass ? 0.018 : b.wall.thickness / 1000]} />
            {glass ? (
              <meshStandardMaterial color="#62b5d3" transparent opacity={0.46} depthWrite={false} />
            ) : (
              <meshStandardMaterial
                color={
                  b.kind === 'threshold' ? '#b89168' : b.wall.kind === 'exterior' ? '#e3e5dc' : '#fff9ef'
                }
              />
            )}
          </mesh>
        )
      })}
    </>
  )
}
function blocked(target: EventTarget | null) {
  return (
    document.querySelector('dialog[open], [role="dialog"]') ||
    (target instanceof HTMLElement && (target.isContentEditable || target.closest('input,textarea,select')))
  )
}

function useCameraKeys(target?: React.RefObject<Vector3 | null>, exit?: () => void) {
  const { camera } = useThree()
  const keys = useRef(new Set<string>())
  useLayoutEffect(() => {
    const pressed = keys.current
    const clear = () => pressed.clear()
    function key(e: KeyboardEvent) {
      if (e.type === 'keyup') {
        pressed.delete(e.code)
        return
      }
      if (
        (blocked(e.target) || e.isComposing || e.keyCode === 229 || e.altKey || e.ctrlKey || e.metaKey)
      )
        return
      if (e.code === 'Escape') exit?.()
      if (e.code === 'ShiftLeft' || e.code === 'ShiftRight') pressed.add(e.code)
      if (
        !['KeyW', 'KeyA', 'KeyS', 'KeyD', 'ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight'].includes(
          e.code,
        )
      )
        return
      e.preventDefault()
      pressed.add(e.code)
    }
    window.addEventListener('keydown', key)
    window.addEventListener('keyup', key)
    window.addEventListener('blur', clear)
    return () => {
      clear()
      window.removeEventListener('keydown', key)
      window.removeEventListener('keyup', key)
      window.removeEventListener('blur', clear)
    }
  }, [exit])
  useFrame((_, dt) => {
    if (!keys.current.size) return
    if (blocked(document.activeElement)) {
      keys.current.clear()
      return
    }
    const forward = camera.getWorldDirection(new Vector3())
    const [dx, dz] = cameraStep(keys.current, [forward.x, forward.z], dt)
    camera.position.x += dx
    camera.position.z += dz
    if (target?.current) {
      target.current.x += dx
      target.current.z += dz
    }
  })
}

export function Walker({
  space,
  start,
  exit,
  facing,
}: {
  space: Space
  start: P
  exit: () => void
  /** Initial plan direction; defaults to the longest open view from `start`. */
  facing?: P
}) {
  const { camera, gl } = useThree()
  useCameraKeys(undefined, exit)
  useLayoutEffect(() => {
    const canvas = gl.domElement
    camera.position.set(start[0] / 1000, EYE / 1000, start[1] / 1000)
    // Forward in plan coordinates is (-sin(yaw), -cos(yaw)); face the longest open view.
    const [dx, dy] = facing ?? lookout(space, start)
    camera.rotation.set(0, Math.atan2(-dx, -dy), 0, 'YXZ')
    function look(e: PointerEvent) {
      if (!(e.buttons & 1)) return
      camera.rotation.y -= e.movementX * 0.004
      camera.rotation.x = Math.min(1.45, Math.max(-1.45, camera.rotation.x - e.movementY * 0.004))
    }
    const capture = (e: PointerEvent) => canvas.setPointerCapture(e.pointerId)
    canvas.addEventListener('pointerdown', capture)
    canvas.addEventListener('pointermove', look)
    return () => {
      canvas.removeEventListener('pointerdown', capture)
      canvas.removeEventListener('pointermove', look)
    }
  }, [gl, camera, start, space, facing])
  return null
}

export function Orbit({ tools, center, span }: { tools: Tools; center: P; span: number }) {
  const { camera, gl, size } = useThree()
  const target = useRef<Vector3 | null>(null)
  useCameraKeys(target)
  const furniture = useRef<Group>(null)
  const [preview, show] = useState<FurnitureInstance>()
  const onCommit = useRef(tools.commit)
  useLayoutEffect(() => {
    onCommit.current = tools.commit
  })
  const { plan, select, selection } = tools
  useLayoutEffect(() => {
    const orbit = new OrbitControls(camera, gl.domElement)
    const distance = span * Math.max(1, size.height / size.width)
    camera.position.set(center[0] + distance * 0.38, distance * 1.26, center[1] + distance * 0.94)
    target.current = orbit.target
    orbit.target.set(center[0], 1, center[1])
    orbit.maxPolarAngle = Math.PI * 0.49
    orbit.minDistance = 0.4
    orbit.update()
    return () => orbit.dispose()
  }, [camera, gl, center, span, size.width, size.height])
  useEffect(() => {
    const el = gl.domElement
    const ray = new Raycaster(),
      floor = new Plane(new Vector3(0, 1, 0), 0)
    let drag: { id: number; item: FurnitureInstance; start: P; offset: P } | undefined
    function project(e: PointerEvent): P | undefined {
      const r = el.getBoundingClientRect()
      ray.setFromCamera(
        new Vector2((2 * (e.clientX - r.left)) / r.width - 1, 1 - (2 * (e.clientY - r.top)) / r.height),
        camera,
      )
      const p = ray.ray.intersectPlane(floor, new Vector3())
      if (p) return [p.x * 1000, p.z * 1000]
    }
    function down(e: PointerEvent) {
      if (e.button !== 0 || drag) return
      const p = project(e)
      if (!p) return
      let obj: Object3D | null = ray.intersectObjects(furniture.current!.children, true)[0]?.object
      while (obj && !obj.userData.itemId) obj = obj.parent
      const item = plan.furniture?.find((f) => f.id === obj?.userData.itemId)
      select(item?.id ?? '')
      if (!item) return
      if (window.matchMedia?.('(max-width: 790px)').matches)
        window.dispatchEvent(new CustomEvent('homebody:open-sheet'))
      // Capture before OrbitControls starts rotating the scene.
      e.stopImmediatePropagation()
      el.setPointerCapture(e.pointerId)
      drag = { item, id: e.pointerId, start: p, offset: sub(pt(item.at), p) }
    }
    function move(e: PointerEvent) {
      if (!drag || drag.id !== e.pointerId) return
      const { item, start, offset } = drag
      const p = project(e)
      const next =
        p && Math.hypot(...sub(start, p)) > 5 && Math.max(...p.map(Math.abs)) < 900000
          ? snap(item, add(p, offset), plan.walls ?? [], e.shiftKey)
          : undefined
      if (e.type === 'pointermove') {
        show(next)
        return
      }
      drag = undefined
      show(undefined)
      if (e.type === 'pointerup' && next) onCommit.current(replaceItem(plan, next))
    }
    el.addEventListener('pointerdown', down, true)
    el.addEventListener('pointermove', move)
    el.addEventListener('pointerup', move)
    el.addEventListener('pointercancel', move)
    return () => {
      el.removeEventListener('pointerdown', down, true)
      el.removeEventListener('pointermove', move)
      el.removeEventListener('pointerup', move)
      el.removeEventListener('pointercancel', move)
    }
  }, [camera, gl, plan, select])
  return (
    <group ref={furniture}>
      {plan.furniture?.map((f) => (
        <FurnitureModel
          projectId={tools.plan.id}
          key={f.id}
          item={preview?.id === f.id ? preview : f}
          selected={selection === f.id}
        />
      ))}
    </group>
  )
}
function framing(walls: PlanV1['walls']) {
  const points = (walls ?? []).flatMap((w) => [w.a, w.b])
  const xs = points.map((p) => p.x / 1000),
    zs = points.map((p) => p.y / 1000)
  const x = Math.min(...xs),
    z = Math.min(...zs),
    w = Math.max(...xs) - x,
    d = Math.max(...zs) - z
  return { center: [x + w / 2, z + d / 2] as P, span: Math.max(w, d, 4) }
}
export default function Viewer(tools: Tools) {
  const { plan } = tools
  const selected = plan.furniture?.find((f) => f.id === tools.selection)
  const [walking, setWalking] = useState(false)
  const [cut, setCut] = useState(false)
  const [reset, restart] = useState(0)
  const space = useMemo(() => buildSpace(plan), [plan])
  const start = useMemo(() => spawn(space, plan.rooms ?? []), [space, plan.rooms])
  const { center, span } = useMemo(() => framing(plan.walls), [plan.walls])
  const exit = useMemo(() => () => setWalking(false), [])
  const inside = walking && !!start
  useEffect(() => {
    function command(e: Event) {
      if ((e as CustomEvent).detail === 'fit') restart((n) => n + 1)
    }
    window.addEventListener('homebody:view-command', command)
    return () => window.removeEventListener('homebody:view-command', command)
  }, [])
  return (
    <div className="viewer" data-walking={inside}>
      <Canvas
        shadows
        dpr={[1, 2]}
        camera={{ fov: 52, near: 0.025, far: 4000 }}
        fallback={<p>此瀏覽器不支援 WebGL，請啟用硬體加速。</p>}
        onCreated={({ gl, scene, camera }) => {
          // Lets end-to-end tests inspect the rendered scene graph.
          Object.assign(gl.domElement, {
            __homebodyScene: scene,
            __homebodyCamera: camera,
          })
        }}
      >
        <color attach="background" args={['#e5e8ed']} />
        <hemisphereLight intensity={inside ? 2.25 : 1.85} color="#fffdf7" groundColor="#d4d2cc" />
        <directionalLight
          position={[center[0] + 5, 14, center[1] + 4]}
          intensity={inside ? 0.65 : 1.9}
          castShadow={!inside}
          shadow-mapSize={[2048, 2048]}
          shadow-camera-left={-span}
          shadow-camera-right={span}
          shadow-camera-top={span}
          shadow-camera-bottom={-span}
          shadow-normalBias={0.02}
        />
        <Architecture plan={plan} space={space} walking={inside} cut={!inside && cut} />
        {inside ? (
          <>
            <Walker key={reset} space={space} start={start} exit={exit} />
            {plan.furniture?.map((f) => (
              <FurnitureModel projectId={tools.plan.id} key={f.id} item={f} selected={false} />
            ))}
          </>
        ) : (
          <Orbit key={reset} tools={tools} center={center} span={span} />
        )}
      </Canvas>
      <div className="bar">
        <button className={!inside ? 'active' : ''} onClick={exit}>
          <Box />
          環視
        </button>
        <button className={inside ? 'active' : ''} disabled={!start} onClick={() => setWalking(true)}>
          <Footprints />
          漫遊
        </button>
        {!inside && (
          <label>
            <input type="checkbox" checked={cut} onChange={(e) => setCut(e.target.checked)} /> 矮牆
          </label>
        )}
        <button title="重設視角 (0)" onClick={() => restart(reset + 1)}>
          <RotateCcw />
        </button>
      </div>
      {!inside && (
        <MobileSheet context={selected?.id} name={selected?.label}>
          <StylePanel {...tools} />
          <FurnitureTools {...tools} appearance />
        </MobileSheet>
      )}
      <div className="hint">
        {inside
          ? '方向鍵／WASD 移動視角（可穿牆） · 按住滑鼠拖曳轉頭 · Esc 結束漫遊'
          : !start
            ? '方向鍵／WASD 移動視角（可穿牆） · 沒有足夠空間開始漫遊'
            : '方向鍵／WASD 移動視角（可穿牆） · 拖曳環視 · 滾輪縮放 · 拖曳家具移動，選取後可旋轉'}
      </div>
    </div>
  )
}
