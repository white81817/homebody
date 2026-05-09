/**
 * scene.ts – Homebody Three.js headless renderer
 *
 * Runs inside a Puppeteer-controlled browser.
 * Reads `window.__FLOOR_PLAN__` and `window.__RENDER_SETTINGS__`, builds a
 * Three.js scene, renders one frame, then fires `CustomEvent('RENDER_COMPLETE')`
 * with `{ detail: { dataUrl } }`.
 */

import * as THREE from 'three'
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'

// ── Inline floor-plan types (mirrors frontend's types/floorplan.ts) ───────────

interface Wall {
  id: string
  start: [number, number]
  end: [number, number]
  thickness: number   // cm
  height: number      // cm
  materialId: string | null
}

interface Room {
  id: string
  name: string
  polygon?: [number, number][]
  floorMaterialId: string | null
  ceilingMaterialId: string | null
  ceilingHeight: number
}

interface FurnitureItem {
  id: string
  catalogId: string
  position: [number, number]     // cm
  rotation: number               // degrees
  scale: [number, number, number]
  locked: boolean
}

interface FloorPlan {
  walls: Wall[]
  rooms: Room[]
  furniture: FurnitureItem[]
}

interface RenderSettings {
  width: number
  height: number
  quality: 'standard' | 'high'
}

// ── Helper: convert cm to Three.js meters ─────────────────────────────────────

const CM = 0.01  // 1 cm = 0.01 m

// ── Wall mesh ─────────────────────────────────────────────────────────────────

function buildWallMesh(wall: Wall, mat: THREE.Material): THREE.Mesh {
  const sx = wall.start[0] * CM
  const sz = wall.start[1] * CM
  const ex = wall.end[0] * CM
  const ez = wall.end[1] * CM

  const dx = ex - sx
  const dz = ez - sz
  const len = Math.sqrt(dx * dx + dz * dz)

  const width = len
  const depth = wall.thickness * CM
  const height = wall.height * CM

  const geo = new THREE.BoxGeometry(width, height, depth)
  const mesh = new THREE.Mesh(geo, mat)

  // Position at midpoint
  mesh.position.set(
    (sx + ex) / 2,
    height / 2,
    (sz + ez) / 2,
  )

  // Rotate to align with wall direction
  const angle = Math.atan2(dz, dx)
  mesh.rotation.y = -angle

  mesh.castShadow = true
  mesh.receiveShadow = true

  return mesh
}

// ── Floor mesh from room polygon ──────────────────────────────────────────────

function buildFloorMesh(room: Room, mat: THREE.Material): THREE.Mesh | null {
  if (!room.polygon || room.polygon.length < 3) return null

  const shape = new THREE.Shape()
  // Three.js Shape is in XY plane; we rotate to XZ later
  const [fx, fy] = room.polygon[0]
  shape.moveTo(fx * CM, fy * CM)
  for (let i = 1; i < room.polygon.length; i++) {
    const [x, y] = room.polygon[i]
    shape.lineTo(x * CM, y * CM)
  }
  shape.closePath()

  const geo = new THREE.ShapeGeometry(shape)
  const mesh = new THREE.Mesh(geo, mat)

  // ShapeGeometry lies in XY plane; rotate so it lies in XZ plane (Y=0)
  mesh.rotation.x = -Math.PI / 2
  mesh.position.y = 0

  mesh.receiveShadow = true

  return mesh
}

// ── Compute bounding box of all wall points ───────────────────────────────────

function computeSceneCenter(walls: Wall[]): {
  center: THREE.Vector3
  width: number
  depth: number
} {
  if (walls.length === 0) {
    return { center: new THREE.Vector3(0, 0, 0), width: 10, depth: 10 }
  }

  let minX = Infinity, maxX = -Infinity
  let minZ = Infinity, maxZ = -Infinity

  for (const wall of walls) {
    for (const pt of [wall.start, wall.end]) {
      const x = pt[0] * CM
      const z = pt[1] * CM
      if (x < minX) minX = x
      if (x > maxX) maxX = x
      if (z < minZ) minZ = z
      if (z > maxZ) maxZ = z
    }
  }

  const cx = (minX + maxX) / 2
  const cz = (minZ + maxZ) / 2
  const w = maxX - minX || 10
  const d = maxZ - minZ || 10

  return { center: new THREE.Vector3(cx, 0, cz), width: w, depth: d }
}

// ── Material factories ────────────────────────────────────────────────────────

function wallMaterial(): THREE.MeshStandardMaterial {
  return new THREE.MeshStandardMaterial({
    color: new THREE.Color('#F5F0E8'),
    roughness: 0.8,
    metalness: 0.0,
  })
}

function floorMaterial(): THREE.MeshStandardMaterial {
  return new THREE.MeshStandardMaterial({
    color: new THREE.Color('#C8B89A'),
    roughness: 0.9,
    metalness: 0.0,
  })
}

function ceilingMaterial(): THREE.MeshStandardMaterial {
  return new THREE.MeshStandardMaterial({
    color: new THREE.Color('#FAFAF8'),
    roughness: 1.0,
    metalness: 0.0,
  })
}

// ── Build ceiling mesh ────────────────────────────────────────────────────────

function buildCeilingMesh(room: Room, mat: THREE.Material): THREE.Mesh | null {
  if (!room.polygon || room.polygon.length < 3) return null

  const shape = new THREE.Shape()
  const [fx, fy] = room.polygon[0]
  shape.moveTo(fx * CM, fy * CM)
  for (let i = 1; i < room.polygon.length; i++) {
    const [x, y] = room.polygon[i]
    shape.lineTo(x * CM, y * CM)
  }
  shape.closePath()

  const geo = new THREE.ShapeGeometry(shape)
  const mesh = new THREE.Mesh(geo, mat)

  mesh.rotation.x = Math.PI / 2  // face downward
  mesh.position.y = room.ceilingHeight * CM

  return mesh
}

// ── Load furniture GLB ────────────────────────────────────────────────────────

function loadFurnitureGlb(
  loader: GLTFLoader,
  item: FurnitureItem,
  glbUrl: string,
): Promise<THREE.Group> {
  return new Promise((resolve, reject) => {
    loader.load(
      glbUrl,
      (gltf) => {
        const group = gltf.scene
        group.position.set(
          item.position[0] * CM,
          0,
          item.position[1] * CM,
        )
        group.rotation.y = (item.rotation * Math.PI) / 180
        group.scale.set(item.scale[0], item.scale[1], item.scale[2])

        group.traverse((child) => {
          if ((child as THREE.Mesh).isMesh) {
            child.castShadow = true
            child.receiveShadow = true
          }
        })

        resolve(group)
      },
      undefined,
      (err) => reject(err),
    )
  })
}

// ── Build full scene and render ───────────────────────────────────────────────

async function buildScene(floorPlan: FloorPlan, settings: RenderSettings): Promise<string> {
  // ── 1. Renderer ────────────────────────────────────────────────────────────
  const canvas = document.getElementById('canvas') as HTMLCanvasElement
  canvas.width = settings.width
  canvas.height = settings.height

  const renderer = new THREE.WebGLRenderer({
    canvas,
    antialias: settings.quality === 'high',
    preserveDrawingBuffer: true,
  })
  renderer.setSize(settings.width, settings.height)
  renderer.setPixelRatio(1)
  renderer.shadowMap.enabled = true
  renderer.shadowMap.type =
    settings.quality === 'high' ? THREE.PCFSoftShadowMap : THREE.PCFShadowMap
  renderer.toneMapping = THREE.ACESFilmicToneMapping
  renderer.toneMappingExposure = 1.0
  renderer.outputColorSpace = THREE.SRGBColorSpace

  // ── 2. Scene ───────────────────────────────────────────────────────────────
  const scene = new THREE.Scene()
  scene.background = new THREE.Color('#D6E4F0')

  // ── 3. Compute center / camera placement ───────────────────────────────────
  const { center, width: sceneW, depth: sceneD } = computeSceneCenter(floorPlan.walls)
  const maxExtent = Math.max(sceneW, sceneD)

  // ── 4. Camera ──────────────────────────────────────────────────────────────
  const aspect = settings.width / settings.height
  const camera = new THREE.PerspectiveCamera(45, aspect, 0.1, 1000)

  // Position camera at 3/4 view, slightly elevated
  const camDist = maxExtent * 1.5
  const camHeight = maxExtent * 1.2
  camera.position.set(
    center.x + camDist * 0.6,
    camHeight,
    center.z + camDist * 0.8,
  )
  camera.lookAt(center)

  // ── 5. Lights ──────────────────────────────────────────────────────────────

  // Ambient – soft fill
  const ambient = new THREE.AmbientLight(0xffffff, 0.6)
  scene.add(ambient)

  // Key directional light with shadows
  const keyLight = new THREE.DirectionalLight(0xfff8f0, 1.8)
  keyLight.position.set(center.x + maxExtent, maxExtent * 2, center.z + maxExtent)
  keyLight.target.position.copy(center)
  keyLight.castShadow = true

  const shadowCam = keyLight.shadow.camera as THREE.OrthographicCamera
  const shadowRadius = maxExtent * 1.5
  shadowCam.left = -shadowRadius
  shadowCam.right = shadowRadius
  shadowCam.top = shadowRadius
  shadowCam.bottom = -shadowRadius
  shadowCam.near = 0.5
  shadowCam.far = maxExtent * 6
  keyLight.shadow.mapSize.width = settings.quality === 'high' ? 2048 : 1024
  keyLight.shadow.mapSize.height = settings.quality === 'high' ? 2048 : 1024
  keyLight.shadow.bias = -0.001

  scene.add(keyLight)
  scene.add(keyLight.target)

  // Fill light from opposite side
  const fillLight = new THREE.DirectionalLight(0xe8f0ff, 0.5)
  fillLight.position.set(center.x - maxExtent, maxExtent, center.z - maxExtent)
  fillLight.target.position.copy(center)
  scene.add(fillLight)
  scene.add(fillLight.target)

  // Hemisphere sky/ground
  const hemi = new THREE.HemisphereLight(0xb0d0f0, 0x806060, 0.4)
  scene.add(hemi)

  // ── 6. Ground plane ────────────────────────────────────────────────────────
  const groundGeo = new THREE.PlaneGeometry(maxExtent * 4, maxExtent * 4)
  const groundMat = new THREE.MeshStandardMaterial({
    color: new THREE.Color('#8B7355'),
    roughness: 1,
    metalness: 0,
  })
  const ground = new THREE.Mesh(groundGeo, groundMat)
  ground.rotation.x = -Math.PI / 2
  ground.position.y = -0.001
  ground.receiveShadow = true
  scene.add(ground)

  // ── 7. Wall meshes ─────────────────────────────────────────────────────────
  const wallMat = wallMaterial()
  for (const wall of floorPlan.walls) {
    const mesh = buildWallMesh(wall, wallMat)
    scene.add(mesh)
  }

  // ── 8. Floor & ceiling meshes ──────────────────────────────────────────────
  const floorMat = floorMaterial()
  const ceilMat = ceilingMaterial()
  for (const room of floorPlan.rooms) {
    const floorMesh = buildFloorMesh(room, floorMat)
    if (floorMesh) scene.add(floorMesh)

    const ceilMesh = buildCeilingMesh(room, ceilMat)
    if (ceilMesh) scene.add(ceilMesh)
  }

  // ── 9. Furniture GLBs ──────────────────────────────────────────────────────
  const loader = new GLTFLoader()
  const furniturePromises: Promise<void>[] = []

  for (const item of floorPlan.furniture) {
    // Resolve GLB URL – assume items have a __glb_url__ hint injected at runtime,
    // or skip silently if no URL is available.
    const glbUrl = (item as Record<string, unknown>).__glb_url__ as string | undefined
    if (!glbUrl) continue

    const p = loadFurnitureGlb(loader, item, glbUrl)
      .then((group) => {
        scene.add(group)
      })
      .catch((err) => {
        console.warn(`Failed to load GLB for ${item.id}:`, err)
      })

    furniturePromises.push(p)
  }

  // Wait for all GLBs with a 15s ceiling
  await Promise.race([
    Promise.allSettled(furniturePromises),
    new Promise<void>((resolve) => setTimeout(resolve, 15000)),
  ])

  // ── 10. Render one frame ───────────────────────────────────────────────────
  renderer.render(scene, camera)

  // ── 11. Return data URL ────────────────────────────────────────────────────
  const dataUrl = renderer.domElement.toDataURL('image/png')

  renderer.dispose()
  wallMat.dispose()
  floorMat.dispose()
  ceilMat.dispose()
  groundMat.dispose()

  return dataUrl
}

// ── Entry point ───────────────────────────────────────────────────────────────

window.addEventListener('load', async () => {
  const w = window as unknown as Record<string, unknown>

  const floorPlan = w.__FLOOR_PLAN__ as FloorPlan | undefined
  const settings: RenderSettings = (w.__RENDER_SETTINGS__ as RenderSettings | undefined) ?? {
    width: 2048,
    height: 1536,
    quality: 'high',
  }

  if (!floorPlan) {
    window.dispatchEvent(
      new CustomEvent('RENDER_ERROR', {
        detail: { error: '__FLOOR_PLAN__ is not defined on window' },
      }),
    )
    return
  }

  try {
    const dataUrl = await buildScene(floorPlan, settings)
    window.dispatchEvent(
      new CustomEvent('RENDER_COMPLETE', { detail: { dataUrl } }),
    )
  } catch (err) {
    window.dispatchEvent(
      new CustomEvent('RENDER_ERROR', {
        detail: { error: String(err) },
      }),
    )
  }
})
