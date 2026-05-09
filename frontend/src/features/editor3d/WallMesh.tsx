import React, { useRef, useMemo, useEffect } from 'react'
import * as THREE from 'three'
import { useFloorPlanStore } from '@/store/floorplanStore'
import { useUIStore } from '@/store/uiStore'
import { buildWallQuads, type Wall3DQuad } from '@/lib/geometry'

interface WallMeshProps {
  wallId: string
}

/**
 * Converts quad data to flat Float32Arrays for BufferGeometry.
 * Each quad is split into 2 triangles.
 */
function quadsToBuffers(quads: Wall3DQuad[]): {
  positions: Float32Array
  normals: Float32Array
  uvs: Float32Array
} {
  const tris = quads.length * 2  // 2 triangles per quad
  const pos: number[] = []
  const nrm: number[] = []
  const uv: number[] = []

  for (const quad of quads) {
    const [v0, v1, v2, v3] = quad.vertices
    const [n0, n1, n2] = quad.normal
    const [u0, u1, u2, u3] = quad.uvs

    // Triangle 1: v0, v1, v2
    pos.push(...v0, ...v1, ...v2)
    nrm.push(n0, n1, n2, n0, n1, n2, n0, n1, n2)
    uv.push(...u0, ...u1, ...u2)

    // Triangle 2: v0, v2, v3
    pos.push(...v0, ...v2, ...v3)
    nrm.push(n0, n1, n2, n0, n1, n2, n0, n1, n2)
    uv.push(...u0, ...u2, ...u3)
  }

  return {
    positions: new Float32Array(pos),
    normals: new Float32Array(nrm),
    uvs: new Float32Array(uv),
  }
}

export default function WallMesh({ wallId }: WallMeshProps) {
  const wall = useFloorPlanStore((s) => s.plan.walls.find((w) => w.id === wallId))
  const selectedIds = useUIStore((s) => s.selectedIds)
  const select = useUIStore((s) => s.select)

  const geoRef = useRef<THREE.BufferGeometry>(null)

  const isSelected = selectedIds.includes(wallId)

  const buffers = useMemo(() => {
    if (!wall) return null
    const { quads } = buildWallQuads(wall)
    return quadsToBuffers(quads)
  }, [wall])

  useEffect(() => {
    if (!geoRef.current || !buffers) return
    const geo = geoRef.current
    geo.setAttribute('position', new THREE.BufferAttribute(buffers.positions, 3))
    geo.setAttribute('normal', new THREE.BufferAttribute(buffers.normals, 3))
    geo.setAttribute('uv', new THREE.BufferAttribute(buffers.uvs, 2))
    geo.computeBoundingSphere()
  }, [buffers])

  if (!wall || !buffers) return null

  return (
    <mesh
      castShadow
      receiveShadow
      onClick={(e) => { e.stopPropagation(); select(wallId) }}
    >
      <bufferGeometry ref={geoRef} />
      <meshStandardMaterial
        color={isSelected ? '#93C5FD' : '#E8E4DC'}
        roughness={0.85}
        metalness={0}
        emissive={isSelected ? '#1D4ED8' : '#000000'}
        emissiveIntensity={isSelected ? 0.08 : 0}
        side={THREE.DoubleSide}
      />
    </mesh>
  )
}
