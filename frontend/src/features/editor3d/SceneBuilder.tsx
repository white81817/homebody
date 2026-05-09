import React from 'react'
import { useFloorPlanStore } from '@/store/floorplanStore'
import { useFloorplanTo3D } from './hooks/useFloorplanTo3D'
import WallMesh from './WallMesh'
import FloorMesh from './FloorMesh'
import FurnitureModel from './FurnitureModel'
import type { CatalogDimensions } from '../editor2d/layers/FurnitureFootprintLayer'

interface SceneBuilderProps {
  catalogCache: Map<string, CatalogDimensions>
}

/**
 * SceneBuilder – reads all floor plan data and renders the complete 3D scene.
 * Fine-grained Zustand selectors ensure only the changed mesh re-renders.
 */
export default function SceneBuilder({ catalogCache }: SceneBuilderProps) {
  const wallIds = useFloorPlanStore((s) => s.plan.walls.map((w) => w.id))
  const furnitureIds = useFloorPlanStore((s) => s.plan.furniture.map((f) => f.id))
  const { rooms } = useFloorplanTo3D()

  return (
    <group>
      {/* Walls */}
      {wallIds.map((id) => (
        <WallMesh key={id} wallId={id} />
      ))}

      {/* Floors and ceilings for each detected room */}
      {rooms.map(({ room, floorColor, ceilingColor }) => {
        if (!room.polygon || room.polygon.length < 3) return null
        return (
          <FloorMesh
            key={room.id}
            roomId={room.id}
            polygon={room.polygon}
            floorColor={floorColor}
            ceilingColor={ceilingColor}
            ceilingHeight={room.ceilingHeight}
          />
        )
      })}

      {/* Furniture */}
      {furnitureIds.map((id) => (
        <FurnitureModel key={id} itemId={id} catalogCache={catalogCache} />
      ))}
    </group>
  )
}
