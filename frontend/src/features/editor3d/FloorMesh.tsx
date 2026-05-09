import React, { useMemo } from 'react'
import * as THREE from 'three'

interface FloorMeshProps {
  roomId: string
  polygon: [number, number][]
  floorColor: string
  ceilingColor: string
  ceilingHeight: number
}

/**
 * FloorMesh – renders a flat floor polygon for a room.
 * The polygon is in 2D (x, y) cm coordinates; we map x→X, y→Z at Y=0.
 */
export default function FloorMesh({
  roomId,
  polygon,
  floorColor,
  ceilingColor,
  ceilingHeight,
}: FloorMeshProps) {
  const floorGeo = useMemo(() => {
    if (polygon.length < 3) return null
    const shape = new THREE.Shape()
    shape.moveTo(polygon[0][0], polygon[0][1])
    for (let i = 1; i < polygon.length; i++) {
      shape.lineTo(polygon[i][0], polygon[i][1])
    }
    shape.closePath()

    const geo = new THREE.ShapeGeometry(shape)
    // ShapeGeometry lies in XY plane; rotate so it lies in XZ (floor)
    geo.applyMatrix4(new THREE.Matrix4().makeRotationX(-Math.PI / 2))
    return geo
  }, [polygon])

  const ceilingGeo = useMemo(() => {
    if (polygon.length < 3) return null
    const shape = new THREE.Shape()
    shape.moveTo(polygon[0][0], polygon[0][1])
    for (let i = 1; i < polygon.length; i++) {
      shape.lineTo(polygon[i][0], polygon[i][1])
    }
    shape.closePath()

    const geo = new THREE.ShapeGeometry(shape)
    geo.applyMatrix4(new THREE.Matrix4().makeRotationX(Math.PI / 2))
    return geo
  }, [polygon])

  if (!floorGeo || !ceilingGeo) return null

  return (
    <group key={roomId}>
      {/* Floor */}
      <mesh geometry={floorGeo} receiveShadow position={[0, 0, 0]}>
        <meshStandardMaterial
          color={floorColor}
          roughness={0.7}
          metalness={0.05}
        />
      </mesh>

      {/* Ceiling */}
      <mesh geometry={ceilingGeo} position={[0, ceilingHeight, 0]}>
        <meshStandardMaterial
          color={ceilingColor}
          roughness={0.9}
          metalness={0}
          side={THREE.BackSide}
        />
      </mesh>
    </group>
  )
}
