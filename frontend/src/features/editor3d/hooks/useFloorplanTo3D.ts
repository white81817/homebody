import { useMemo } from 'react'
import { useFloorPlanStore } from '@/store/floorplanStore'
import type { Wall, Room, FurnitureItem } from '@/types/floorplan'
import { buildWallQuads, detectRooms, type WallQuad3D } from '@/lib/geometry'

export interface ProcessedWall {
  wall: Wall
  quads: WallQuad3D
  color: string
}

export interface ProcessedRoom {
  room: Room
  floorColor: string
  ceilingColor: string
}

export interface ProcessedFurniture {
  item: FurnitureItem
}

interface SceneData {
  walls: ProcessedWall[]
  rooms: ProcessedRoom[]
  furniture: ProcessedFurniture[]
}

const DEFAULT_WALL_COLOR = '#E8E4DC'
const DEFAULT_FLOOR_COLOR = '#D4B896'
const DEFAULT_CEILING_COLOR = '#F5F0EA'

/**
 * useFloorplanTo3D – subscribes to the floor plan store and returns
 * processed 3D scene data, memoised so expensive geometry re-runs only
 * when the relevant data changes.
 */
export function useFloorplanTo3D(): SceneData {
  const walls = useFloorPlanStore((s) => s.plan.walls)
  const furniture = useFloorPlanStore((s) => s.plan.furniture)
  const materials = useFloorPlanStore((s) => s.plan.materials)
  const storedRooms = useFloorPlanStore((s) => s.plan.rooms)

  const processedWalls = useMemo<ProcessedWall[]>(
    () =>
      walls.map((wall) => ({
        wall,
        quads: buildWallQuads(wall),
        color: DEFAULT_WALL_COLOR,
      })),
    [walls],
  )

  const detectedRooms = useMemo(() => {
    if (storedRooms.length > 0) return storedRooms
    return detectRooms(walls)
  }, [walls, storedRooms])

  const processedRooms = useMemo<ProcessedRoom[]>(
    () =>
      detectedRooms
        .filter((r) => r.polygon && r.polygon.length >= 3)
        .map((room) => {
          const floorMat = materials.find(
            (m) => m.targetId === room.id && m.targetSurface === 'floor',
          )
          const ceilMat = materials.find(
            (m) => m.targetId === room.id && m.targetSurface === 'ceiling',
          )
          return {
            room,
            floorColor: floorMat ? '#C4A882' : DEFAULT_FLOOR_COLOR,
            ceilingColor: ceilMat ? '#EEEBE5' : DEFAULT_CEILING_COLOR,
          }
        }),
    [detectedRooms, materials],
  )

  const processedFurniture = useMemo<ProcessedFurniture[]>(
    () => furniture.map((item) => ({ item })),
    [furniture],
  )

  return {
    walls: processedWalls,
    rooms: processedRooms,
    furniture: processedFurniture,
  }
}
