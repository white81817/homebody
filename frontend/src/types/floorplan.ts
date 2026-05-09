export interface FloorPlan {
  id: string
  version: number
  meta: FloorPlanMeta
  walls: Wall[]
  rooms: Room[]
  openings: Opening[]
  furniture: FurnitureItem[]
  materials: MaterialAssignment[]
}

export interface FloorPlanMeta {
  name: string
  unit: 'metric' | 'imperial'
  gridSize: number   // cm per grid cell
  createdAt: string
  updatedAt: string
}

export interface Wall {
  id: string
  start: [number, number]   // cm from origin
  end: [number, number]
  thickness: number          // cm, default 15
  height: number             // cm, default 270
  materialId: string | null
}

export interface Room {
  id: string
  name: string
  wallIds: string[]
  floorMaterialId: string | null
  ceilingMaterialId: string | null
  ceilingHeight: number
  area?: number               // computed, cm²
  polygon?: [number, number][] // computed polygon points
}

export interface Opening {
  id: string
  wallId: string
  type: 'door' | 'window' | 'archway'
  position: number    // 0..1 along wall length
  width: number       // cm
  height: number      // cm
  sillHeight: number  // cm from floor
  modelId: string | null
}

export interface FurnitureItem {
  id: string
  catalogId: string
  position: [number, number]      // cm
  rotation: number                 // degrees around Y axis
  scale: [number, number, number]
  locked: boolean
}

export interface MaterialAssignment {
  id: string
  targetId: string
  targetSurface: 'wall' | 'floor' | 'ceiling'
  materialId: string
}

// UI types
export type EditorTool = 'select' | 'wall' | 'door' | 'window' | 'furniture' | 'measure'
export type ViewMode = '2d' | '3d' | 'split'

export interface Point2D {
  x: number
  y: number
}

export interface Rect {
  x: number
  y: number
  width: number
  height: number
}
