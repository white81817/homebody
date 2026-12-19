import { useEffect, useLayoutEffect, useState } from 'react'
import { Canvas, useThree } from '@react-three/fiber'
import { Box3, LoadingManager, Mesh, Texture, Vector3, type Group } from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'
import { RotateCcw } from 'lucide-react'
import { useWallet } from './Billing'
import { api } from './lib/api'

function OrbitAsset({ model }: { model: Group }) {
  const { camera, gl, size } = useThree()
  useLayoutEffect(() => {
    const bounds = new Box3().setFromObject(model)
    const center = bounds.getCenter(new Vector3())
    const radius = bounds.getSize(new Vector3()).length() / 2
    const controls = new OrbitControls(camera, gl.domElement)
    const distance = radius * 2.45 * Math.max(1, size.height / size.width)
    camera.position.set(0.6, 0.88, 1).setLength(distance).add(center)
    camera.near = radius / 1000
    camera.far = distance * 100
    camera.updateProjectionMatrix()
    controls.target.copy(center)
    controls.update()
    return () => controls.dispose()
  }, [model, camera, gl, size.width, size.height])
  return <primitive object={model} />
}

function dispose(model: Group) {
  model.traverse((node) => {
    if (!(node instanceof Mesh)) return
    node.geometry.dispose()
    for (const material of [node.material].flat()) {
      for (const value of Object.values(material)) if (value instanceof Texture) value.dispose()
      material.dispose()
    }
  })
}

export default function AssetViewer({ id, assetId }: { id: string; assetId: string }) {
  const { token } = useWallet()
  const [model, setModel] = useState<Group>()
  const [failed, setFailed] = useState(false)
  const [reset, setReset] = useState(0)
  useEffect(() => {
    setFailed(false)
    setModel(undefined)
    const controller = new AbortController()
    const { signal } = controller
    let scene: Group | undefined
    async function load() {
      const blob = await api.asset(id, assetId, signal, token)
      // Parse the private binary in memory. A generated asset must never fetch remote resources.
      const manager = new LoadingManager().setURLModifier((url) => {
        if (!/^(blob:|data:)/.test(url)) throw new Error('External resource')
        return url
      })
      const gltf = await new GLTFLoader(manager).parseAsync(await blob.arrayBuffer(), '')
      scene = gltf.scene
      if (signal.aborted) return dispose(scene)
      const extent = new Box3().setFromObject(scene).getSize(new Vector3()).length()
      if (!Number.isFinite(extent) || !extent) throw new Error('Invalid bounds')
      setModel(scene)
    }
    load().catch(() => {
      if (!signal.aborted) setFailed(true)
    })
    return () => {
      controller.abort()
      if (scene) dispose(scene)
    }
  }, [id, assetId, token])
  if (failed)
    return (
      <section className="card" role="alert">
        無法載入 GLB，請切換至可編輯幾何或重新載入。
      </section>
    )
  if (!model) return <p role="status">載入 AI 3D 模型中…</p>
  return (
    <div className="viewer asset-viewer">
      <Canvas dpr={[1, 2]} camera={{ fov: 52 }} fallback={<p>此瀏覽器不支援 WebGL。</p>}>
        <color attach="background" args={['#e5e8ed']} />
        <hemisphereLight intensity={1.55} color="#fffdf7" groundColor="#b0b6be" />
        <directionalLight position={[-4, 7, 4]} intensity={2.1} />
        <OrbitAsset model={model} key={reset} />
      </Canvas>
      <div className="bar">
        <button onClick={() => setReset((n) => n + 1)}>
          <RotateCcw />
          重設視角
        </button>
      </div>
      <div className="hint">AI 3D 模型 · 拖曳環視 · 滾輪縮放</div>
    </div>
  )
}
