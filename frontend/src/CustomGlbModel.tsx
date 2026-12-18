import { useState, useEffect } from 'react'
import { Box3, Group, LoadingManager, Vector3 } from 'three'
import { api } from './lib/api'

const cache = new Map<string, Promise<Group>>()
export function forgetModel(project: string, id: string) {
  cache.delete(project + '/' + id)
}
async function load(project: string, id: string) {
  const { GLTFLoader } = await import('three/examples/jsm/loaders/GLTFLoader.js')
  const manager = new LoadingManager()
  manager.setURLModifier((url) => {
    if (!url.startsWith('blob:') && !url.startsWith('data:')) throw new Error('模型包含外部連結')
    return url
  })
  const blob = await api.customFurnitureGlbBlob(project, id)
  const { scene } = await new GLTFLoader(manager).parseAsync(await blob.arrayBuffer(), '')
  const bounds = new Box3().setFromObject(scene, true)
  const size = bounds.getSize(new Vector3())
  if (!size.toArray().every((n) => Number.isFinite(n) && n > 0)) throw new Error('模型尺寸無效')
  const center = bounds.getCenter(new Vector3())
  scene.position.sub(center.setY(bounds.min.y))
  // The parent FurnitureModel supplies the editable dimensions in metres.
  const unit = new Group()
  unit.add(scene)
  unit.scale.set(1 / size.x, 1 / size.y, 1 / size.z)
  return unit
}
export default function CustomGlbModel({ projectId, itemId }: { projectId: string; itemId: string }) {
  const [model, set] = useState<Group>()
  useEffect(() => {
    let active = true
    const key = projectId + '/' + itemId
    let pending = cache.get(key)
    if (!pending) {
      pending = load(projectId, itemId)
      if (cache.size >= 20) cache.delete(cache.keys().next().value!)
      cache.set(key, pending)
    }
    pending
      .then((group) => {
        if (active) set(group.clone())
      })
      .catch(() => cache.delete(key))
    return () => {
      active = false
    }
  }, [projectId, itemId])
  return model ? (
    <primitive object={model} />
  ) : (
    <mesh position={[0, 0.5, 0]}>
      <boxGeometry />
      <meshStandardMaterial color="#c8b8a6" />
    </mesh>
  )
}
