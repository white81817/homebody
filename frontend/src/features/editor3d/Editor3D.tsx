import React, { useRef, useEffect, Suspense } from 'react'
import { Canvas, useThree, useFrame } from '@react-three/fiber'
import {
  ContactShadows,
  Environment,
  Html,
} from '@react-three/drei'
import * as THREE from 'three'
import Lighting from './Lighting'
import SceneBuilder from './SceneBuilder'
import type { CatalogDimensions } from '../editor2d/layers/FurnitureFootprintLayer'

interface Editor3DProps {
  catalogCache?: Map<string, CatalogDimensions>
}

/**
 * FPSControls – first-person style mouse + scroll controls.
 * Left drag  = look around (rotate camera in-place)
 * Right drag = pan (translate camera laterally)
 * Scroll     = dolly (move camera forward/backward along look direction)
 */
const CAM_STORAGE_KEY = 'homebody_3d_camera'

function saveCameraState(camera: THREE.Camera, euler: THREE.Euler) {
  try {
    localStorage.setItem(CAM_STORAGE_KEY, JSON.stringify({
      px: camera.position.x, py: camera.position.y, pz: camera.position.z,
      ex: euler.x, ey: euler.y,
    }))
  } catch {}
}

function FPSControls() {
  const { camera, gl } = useThree()
  const lookEuler = useRef(new THREE.Euler(0, 0, 0, 'YXZ'))
  const isDragging = useRef<'look' | 'pan' | null>(null)
  const lastMouse = useRef<[number, number]>([0, 0])

  const LOOK_SPEED = 0.004
  const PAN_SPEED = 1.5
  const DOLLY_SPEED = 150

  useEffect(() => {
    // Restore camera from localStorage, or use initial orientation
    try {
      const saved = localStorage.getItem(CAM_STORAGE_KEY)
      if (saved) {
        const { px, py, pz, ex, ey } = JSON.parse(saved)
        camera.position.set(px, py, pz)
        lookEuler.current.x = ex
        lookEuler.current.y = ey
        camera.rotation.copy(lookEuler.current)
        return
      }
    } catch {}
    lookEuler.current.setFromQuaternion(camera.quaternion, 'YXZ')
  }, [camera])

  useEffect(() => {
    const el = gl.domElement

    const onMouseDown = (e: MouseEvent) => {
      if (e.button === 0) isDragging.current = 'look'
      else if (e.button === 2) isDragging.current = 'pan'
      lastMouse.current = [e.clientX, e.clientY]
      e.preventDefault()
    }

    const onMouseMove = (e: MouseEvent) => {
      if (!isDragging.current) return
      const dx = e.clientX - lastMouse.current[0]
      const dy = e.clientY - lastMouse.current[1]
      lastMouse.current = [e.clientX, e.clientY]

      if (isDragging.current === 'look') {
        lookEuler.current.y -= dx * LOOK_SPEED
        lookEuler.current.x -= dy * LOOK_SPEED
        lookEuler.current.x = Math.max(-Math.PI / 2 + 0.05, Math.min(Math.PI / 2 - 0.05, lookEuler.current.x))
        camera.rotation.copy(lookEuler.current)
      } else if (isDragging.current === 'pan') {
        const dir = new THREE.Vector3()
        camera.getWorldDirection(dir)
        const right = new THREE.Vector3().crossVectors(dir, camera.up).normalize()
        camera.position.addScaledVector(right, -dx * PAN_SPEED)
        camera.position.addScaledVector(camera.up, dy * PAN_SPEED)
      }
    }

    const onMouseUp = () => {
      if (isDragging.current) saveCameraState(camera, lookEuler.current)
      isDragging.current = null
    }

    const onWheel = (e: WheelEvent) => {
      e.preventDefault()
      const dir = new THREE.Vector3()
      camera.getWorldDirection(dir)
      const delta = e.deltaY > 0 ? -1 : 1
      camera.position.addScaledVector(dir, delta * DOLLY_SPEED)
      saveCameraState(camera, lookEuler.current)
    }

    const onContextMenu = (e: Event) => e.preventDefault()

    // Save on page hide (tab switch / close)
    const onVisibilityChange = () => {
      if (document.visibilityState === 'hidden') saveCameraState(camera, lookEuler.current)
    }

    el.addEventListener('mousedown', onMouseDown)
    window.addEventListener('mousemove', onMouseMove)
    window.addEventListener('mouseup', onMouseUp)
    el.addEventListener('mouseleave', onMouseUp)
    el.addEventListener('wheel', onWheel, { passive: false })
    el.addEventListener('contextmenu', onContextMenu)
    document.addEventListener('visibilitychange', onVisibilityChange)

    return () => {
      el.removeEventListener('mousedown', onMouseDown)
      window.removeEventListener('mousemove', onMouseMove)
      window.removeEventListener('mouseup', onMouseUp)
      el.removeEventListener('mouseleave', onMouseUp)
      el.removeEventListener('wheel', onWheel)
      el.removeEventListener('contextmenu', onContextMenu)
      document.removeEventListener('visibilitychange', onVisibilityChange)
    }
  }, [camera, gl])

  return null
}

/**
 * WASDControls – keyboard movement in camera-facing horizontal plane.
 * W/A/S/D or arrows = horizontal movement · Q/E = up/down
 */
function WASDControls() {
  const { camera } = useThree()
  const keys = useRef<Record<string, boolean>>({})
  const speed = 8 // cm per frame at 60fps

  useEffect(() => {
    const onDown = (e: KeyboardEvent) => {
      const tag = (e.target as Element).tagName
      if (tag === 'INPUT' || tag === 'TEXTAREA') return
      keys.current[e.code] = true
    }
    const onUp = (e: KeyboardEvent) => { keys.current[e.code] = false }
    window.addEventListener('keydown', onDown)
    window.addEventListener('keyup', onUp)
    return () => {
      window.removeEventListener('keydown', onDown)
      window.removeEventListener('keyup', onUp)
    }
  }, [])

  useFrame(() => {
    const k = keys.current
    const anyPressed =
      k['KeyW'] || k['KeyS'] || k['KeyA'] || k['KeyD'] ||
      k['ArrowUp'] || k['ArrowDown'] || k['ArrowLeft'] || k['ArrowRight'] ||
      k['KeyQ'] || k['KeyE']
    if (!anyPressed) return

    const forward = new THREE.Vector3()
    camera.getWorldDirection(forward)
    forward.y = 0
    forward.normalize()

    const right = new THREE.Vector3()
    right.crossVectors(forward, new THREE.Vector3(0, 1, 0)).normalize()

    const move = new THREE.Vector3()
    if (k['KeyW'] || k['ArrowUp']) move.addScaledVector(forward, speed)
    if (k['KeyS'] || k['ArrowDown']) move.addScaledVector(forward, -speed)
    if (k['KeyA'] || k['ArrowLeft']) move.addScaledVector(right, -speed)
    if (k['KeyD'] || k['ArrowRight']) move.addScaledVector(right, speed)
    if (k['KeyQ']) move.y -= speed
    if (k['KeyE']) move.y += speed

    camera.position.add(move)
  })

  return null
}

export default function Editor3D({ catalogCache = new Map() }: Editor3DProps) {
  return (
    <div className="relative w-full h-full bg-slate-900">
      <Canvas
        shadows
        camera={{ position: [0, 500, 800], fov: 50, near: 1, far: 50000 }}
        gl={{ antialias: true, toneMapping: 4 /* ACESFilmicToneMapping */ }}
        onCreated={({ gl }) => {
          gl.shadowMap.enabled = true
          gl.shadowMap.type = 2 /* PCFSoftShadowMap */
        }}
      >
        <Suspense
          fallback={
            <Html center>
              <div className="text-white text-sm bg-black/60 px-3 py-2 rounded-lg">
                載入場景中...
              </div>
            </Html>
          }
        >
          <Lighting />
          <SceneBuilder catalogCache={catalogCache} />

          <ContactShadows
            position={[0, 0, 0]}
            opacity={0.4}
            scale={2000}
            blur={2}
            far={300}
            resolution={512}
            color="#000000"
          />

          <Environment preset="apartment" />

          <FPSControls />
          <WASDControls />
        </Suspense>
      </Canvas>

      {/* Controls hint */}
      <div className="absolute bottom-4 left-4 bg-black/50 backdrop-blur-sm text-white/70 text-xs px-3 py-2 rounded-lg pointer-events-none leading-relaxed">
        <div>🖱 左鍵拖曳 環顧四周 · 右鍵拖曳 平移 · 滾輪 前進/後退</div>
        <div>⌨ W/A/S/D 前後左右移動 · Q/E 上下移動</div>
      </div>

      {/* Attribution */}
      <div className="absolute bottom-4 right-4 text-white/30 text-[10px] pointer-events-none">
        3D models provided by{' '}
        <a
          href="https://poly.pizza"
          target="_blank"
          rel="noopener noreferrer"
          className="underline pointer-events-auto hover:text-white/60"
        >
          Poly Pizza
        </a>
      </div>
    </div>
  )
}
