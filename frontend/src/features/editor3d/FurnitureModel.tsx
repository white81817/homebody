import React, { Suspense, useEffect } from 'react'
import { useGLTF } from '@react-three/drei'
import * as THREE from 'three'
import { useFloorPlanStore } from '@/store/floorplanStore'
import { useUIStore } from '@/store/uiStore'
import { catalogApi } from '@/lib/api'
import type { CatalogDimensions } from '../editor2d/layers/FurnitureFootprintLayer'

interface FurnitureModelProps {
  itemId: string
  catalogCache: Map<string, CatalogDimensions>
}

function BoxPlaceholder({
  width,
  depth,
  height,
  color,
  isSelected,
  onClick,
}: {
  width: number
  depth: number
  height: number
  color: string
  isSelected: boolean
  onClick: () => void
}) {
  return (
    <mesh
      position={[0, height / 2, 0]}
      castShadow
      receiveShadow
      onClick={(e) => { e.stopPropagation(); onClick() }}
    >
      <boxGeometry args={[width, height, depth]} />
      <meshStandardMaterial
        color={isSelected ? '#93C5FD' : color}
        roughness={0.6}
        metalness={0.1}
        emissive={isSelected ? '#1D4ED8' : '#000000'}
        emissiveIntensity={isSelected ? 0.1 : 0}
      />
    </mesh>
  )
}

function GLBMesh({
  url,
  width,
  depth,
  isSelected,
  onClick,
}: {
  url: string
  width: number
  depth: number
  isSelected: boolean
  onClick: () => void
}) {
  const { scene } = useGLTF(url)

  // Clone the scene so multiple instances don't share the same object
  const cloned = React.useMemo(() => {
    const c = scene.clone(true)
    // Compute bounding box to auto-scale to match catalog dimensions
    const box = new THREE.Box3().setFromObject(c)
    const size = new THREE.Vector3()
    box.getSize(size)
    if (size.x > 0 && size.z > 0) {
      const scaleX = width / size.x
      const scaleZ = depth / size.z
      const s = Math.min(scaleX, scaleZ)
      c.scale.set(s, s, s)
    }
    // Move to sit on floor (y = 0)
    const box2 = new THREE.Box3().setFromObject(c)
    c.position.y -= box2.min.y
    return c
  }, [scene, width, depth])

  // Apply selection highlight
  React.useEffect(() => {
    cloned.traverse((obj) => {
      if ((obj as THREE.Mesh).isMesh) {
        const mesh = obj as THREE.Mesh
        const mat = mesh.material as THREE.MeshStandardMaterial
        if (mat && 'emissive' in mat) {
          mat.emissive.set(isSelected ? '#1D4ED8' : '#000000')
          mat.emissiveIntensity = isSelected ? 0.15 : 0
        }
      }
    })
  }, [cloned, isSelected])

  return (
    <primitive
      object={cloned}
      castShadow
      receiveShadow
      onClick={(e: THREE.Event) => { (e as unknown as React.MouseEvent).stopPropagation(); onClick() }}
    />
  )
}

/**
 * FurnitureModel – renders a furniture item in 3D.
 * Uses real GLB model when model_url is available; falls back to a coloured box.
 * Position is in 2D plan coordinates: x → X, y → Z (Y is up in Three.js).
 */
export default function FurnitureModel({ itemId, catalogCache }: FurnitureModelProps) {
  const item = useFloorPlanStore((s) => s.plan.furniture.find((f) => f.id === itemId))
  const selectedIds = useUIStore((s) => s.selectedIds)
  const select = useUIStore((s) => s.select)

  // Populate cache entry if missing (happens when placing new item from catalog)
  useEffect(() => {
    if (!item) return
    if (catalogCache.has(item.catalogId)) return
    catalogApi.getFurnitureItem(item.catalogId).then((data) => {
      catalogCache.set(item.catalogId, {
        width: data.width_cm,
        depth: data.depth_cm,
        name: data.name,
        modelUrl: data.model_url ?? undefined,
      })
    }).catch(() => {})
  }, [item, catalogCache])

  if (!item) return null

  const dims = catalogCache.get(item.catalogId)
  const w = (dims?.width ?? 80) * item.scale[0]
  const d = (dims?.depth ?? 60) * item.scale[2]
  const h = 80 * item.scale[1]
  const modelUrl = dims?.modelUrl
  const isSelected = selectedIds.includes(itemId)

  const [px, pz] = item.position
  const rotY = (item.rotation * Math.PI) / 180

  const hue = (item.catalogId.charCodeAt(0) * 47) % 360
  const placeholderColor = `hsl(${hue}, 35%, 68%)`

  return (
    <group position={[px, 0, pz]} rotation={[0, rotY, 0]}>
      {modelUrl ? (
        <Suspense
          fallback={
            <BoxPlaceholder
              width={w} depth={d} height={h}
              color={placeholderColor}
              isSelected={isSelected}
              onClick={() => select(itemId)}
            />
          }
        >
          <GLBMesh
            url={modelUrl}
            width={w} depth={d}
            isSelected={isSelected}
            onClick={() => select(itemId)}
          />
        </Suspense>
      ) : (
        <BoxPlaceholder
          width={w} depth={d} height={h}
          color={placeholderColor}
          isSelected={isSelected}
          onClick={() => select(itemId)}
        />
      )}
    </group>
  )
}
