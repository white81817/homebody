/**
 * geometry.ts – all computational geometry helpers for homebody
 */

import type { Wall, Room } from '@/types/floorplan'

// ---------------------------------------------------------------------------
// Unit conversion
// ---------------------------------------------------------------------------

/** Convert cm (world space) to canvas pixels given zoom and pan */
export function cmToCanvas(
  cm: [number, number],
  zoom: number,
  pan: [number, number]
): [number, number] {
  return [cm[0] * zoom + pan[0], cm[1] * zoom + pan[1]]
}

/** Convert canvas pixels back to cm */
export function canvasToCm(
  px: [number, number],
  zoom: number,
  pan: [number, number]
): [number, number] {
  return [(px[0] - pan[0]) / zoom, (px[1] - pan[1]) / zoom]
}

// ---------------------------------------------------------------------------
// Snapping
// ---------------------------------------------------------------------------

export function snapToGrid(point: [number, number], gridSize: number): [number, number] {
  return [
    Math.round(point[0] / gridSize) * gridSize,
    Math.round(point[1] / gridSize) * gridSize,
  ]
}

export function snapToEndpoint(
  point: [number, number],
  walls: Wall[],
  thresholdCm: number
): [number, number] | null {
  let best: [number, number] | null = null
  let bestDist = thresholdCm

  for (const wall of walls) {
    for (const ep of [wall.start, wall.end] as [number, number][]) {
      const d = Math.hypot(point[0] - ep[0], point[1] - ep[1])
      if (d < bestDist) {
        bestDist = d
        best = ep
      }
    }
  }
  return best
}

// ---------------------------------------------------------------------------
// Wall geometry helpers
// ---------------------------------------------------------------------------

export function wallLength(wall: Wall): number {
  const dx = wall.end[0] - wall.start[0]
  const dy = wall.end[1] - wall.start[1]
  return Math.hypot(dx, dy)
}

export function wallAngle(wall: Wall): number {
  return Math.atan2(wall.end[1] - wall.start[1], wall.end[0] - wall.start[0])
}

/** Unit direction vector along the wall */
export function wallDirection(wall: Wall): [number, number] {
  const len = wallLength(wall)
  if (len === 0) return [1, 0]
  return [(wall.end[0] - wall.start[0]) / len, (wall.end[1] - wall.start[1]) / len]
}

/** Unit normal vector (perpendicular, pointing "inward" by right-hand rule) */
export function wallNormal(wall: Wall): [number, number] {
  const [dx, dy] = wallDirection(wall)
  return [-dy, dx]
}

// ---------------------------------------------------------------------------
// Miter joint computation for 2D rendering
// ---------------------------------------------------------------------------

export interface MiterCorner {
  /** The four corner points of the miter-joined wall polygon */
  p0: [number, number]
  p1: [number, number]
  p2: [number, number]
  p3: [number, number]
}

function offsetPoint(p: [number, number], normal: [number, number], dist: number): [number, number] {
  return [p[0] + normal[0] * dist, p[1] + normal[1] * dist]
}

function lineIntersect(
  p1: [number, number],
  d1: [number, number],
  p2: [number, number],
  d2: [number, number]
): [number, number] | null {
  const cross = d1[0] * d2[1] - d1[1] * d2[0]
  if (Math.abs(cross) < 1e-10) return null
  const dx = p2[0] - p1[0]
  const dy = p2[1] - p1[1]
  const t = (dx * d2[1] - dy * d2[0]) / cross
  return [p1[0] + t * d1[0], p1[1] + t * d1[1]]
}

export interface WallQuad {
  /** 4 corner points in 2D: [topLeft, topRight, bottomRight, bottomLeft] */
  corners: [[number, number], [number, number], [number, number], [number, number]]
  wallId: string
}

/**
 * For each wall, compute the 4-corner polygon accounting for miter joints
 * where walls share endpoints.
 */
export function computeMiterJoints(walls: Wall[]): Map<string, WallQuad> {
  const result = new Map<string, WallQuad>()

  // Build adjacency: endpoint (serialized) -> walls touching it
  const epMap = new Map<string, Wall[]>()
  for (const wall of walls) {
    for (const ep of [wall.start, wall.end]) {
      const key = `${Math.round(ep[0])},${Math.round(ep[1])}`
      if (!epMap.has(key)) epMap.set(key, [])
      epMap.get(key)!.push(wall)
    }
  }

  for (const wall of walls) {
    const half = wall.thickness / 2
    const dir = wallDirection(wall)
    const norm = wallNormal(wall)

    // Default corners without miter
    let p0 = offsetPoint(wall.start, norm, half)
    let p1 = offsetPoint(wall.end, norm, half)
    let p2 = offsetPoint(wall.end, norm, -half)
    let p3 = offsetPoint(wall.start, norm, -half)

    // Try to compute miter at start
    const startKey = `${Math.round(wall.start[0])},${Math.round(wall.start[1])}`
    const startNeighbors = (epMap.get(startKey) || []).filter((w) => w.id !== wall.id)
    if (startNeighbors.length === 1) {
      const nb = startNeighbors[0]
      const nbNorm = wallNormal(nb)
      const nbHalf = nb.thickness / 2

      const myTopStart = offsetPoint(wall.start, norm, half)
      const nbTopLine = offsetPoint(nb.start, nbNorm, nbHalf)
      const nbTopDir = wallDirection(nb)
      const topIntersect = lineIntersect(myTopStart, dir, nbTopLine, nbTopDir)
      if (topIntersect) p0 = topIntersect

      const myBotStart = offsetPoint(wall.start, norm, -half)
      const nbBotLine = offsetPoint(nb.start, nbNorm, -nbHalf)
      const botIntersect = lineIntersect(myBotStart, dir, nbBotLine, nbTopDir)
      if (botIntersect) p3 = botIntersect
    }

    // Try to compute miter at end
    const endKey = `${Math.round(wall.end[0])},${Math.round(wall.end[1])}`
    const endNeighbors = (epMap.get(endKey) || []).filter((w) => w.id !== wall.id)
    if (endNeighbors.length === 1) {
      const nb = endNeighbors[0]
      const nbNorm = wallNormal(nb)
      const nbHalf = nb.thickness / 2

      const myTopEnd = offsetPoint(wall.end, norm, half)
      const nbTopLine = offsetPoint(nb.start, nbNorm, nbHalf)
      const nbTopDir = wallDirection(nb)
      const topIntersect = lineIntersect(myTopEnd, dir, nbTopLine, nbTopDir)
      if (topIntersect) p1 = topIntersect

      const myBotEnd = offsetPoint(wall.end, norm, -half)
      const nbBotLine = offsetPoint(nb.start, nbNorm, -nbHalf)
      const botIntersect = lineIntersect(myBotEnd, dir, nbBotLine, nbTopDir)
      if (botIntersect) p2 = botIntersect
    }

    result.set(wall.id, {
      corners: [p0, p1, p2, p3],
      wallId: wall.id,
    })
  }

  return result
}

// ---------------------------------------------------------------------------
// 3D wall quads for BufferGeometry
// ---------------------------------------------------------------------------

export interface Wall3DQuad {
  /** 4 vertices [x,y,z] forming one face of the wall */
  vertices: [[number, number, number], [number, number, number], [number, number, number], [number, number, number]]
  normal: [number, number, number]
  /** UV coordinates for the 4 vertices */
  uvs: [[number, number], [number, number], [number, number], [number, number]]
}

export interface WallQuad3D {
  quads: Wall3DQuad[]
}

/**
 * Build 3D quad faces for a wall (front, back, top, start cap, end cap)
 * Y axis is up in Three.js; wall runs along XZ plane.
 * 2D coords: x → X, y → Z
 */
export function buildWallQuads(wall: Wall): WallQuad3D {
  const sx = wall.start[0]
  const sz = wall.start[1]
  const ex = wall.end[0]
  const ez = wall.end[1]
  const h = wall.height
  const half = wall.thickness / 2

  const len = wallLength(wall)
  const dir = wallDirection(wall)
  const nx = -dir[1]  // normal X (in XZ plane)
  const nz = dir[0]   // normal Z (in XZ plane)

  // Front face (positive normal direction)
  const frontBL: [number, number, number] = [sx + nx * half, 0, sz + nz * half]
  const frontBR: [number, number, number] = [ex + nx * half, 0, ez + nz * half]
  const frontTR: [number, number, number] = [ex + nx * half, h, ez + nz * half]
  const frontTL: [number, number, number] = [sx + nx * half, h, sz + nz * half]

  // Back face
  const backBL: [number, number, number] = [ex - nx * half, 0, ez - nz * half]
  const backBR: [number, number, number] = [sx - nx * half, 0, sz - nz * half]
  const backTR: [number, number, number] = [sx - nx * half, h, sz - nz * half]
  const backTL: [number, number, number] = [ex - nx * half, h, ez - nz * half]

  // Top face
  const topFL: [number, number, number] = [sx + nx * half, h, sz + nz * half]
  const topFR: [number, number, number] = [ex + nx * half, h, ez + nz * half]
  const topBR: [number, number, number] = [ex - nx * half, h, ez - nz * half]
  const topBL: [number, number, number] = [sx - nx * half, h, sz - nz * half]

  // Start cap
  const startBF: [number, number, number] = [sx + nx * half, 0, sz + nz * half]
  const startBB: [number, number, number] = [sx - nx * half, 0, sz - nz * half]
  const startTB: [number, number, number] = [sx - nx * half, h, sz - nz * half]
  const startTF: [number, number, number] = [sx + nx * half, h, sz + nz * half]

  // End cap
  const endBF: [number, number, number] = [ex + nx * half, 0, ez + nz * half]
  const endBB: [number, number, number] = [ex - nx * half, 0, ez - nz * half]
  const endTB: [number, number, number] = [ex - nx * half, h, ez - nz * half]
  const endTF: [number, number, number] = [ex + nx * half, h, ez + nz * half]

  const uvRect = (w: number, hh: number): [[number,number],[number,number],[number,number],[number,number]] =>
    [[0, 0], [w, 0], [w, hh], [0, hh]]

  const quads: Wall3DQuad[] = [
    {
      vertices: [frontBL, frontBR, frontTR, frontTL],
      normal: [nx, 0, nz],
      uvs: uvRect(len, h),
    },
    {
      vertices: [backBL, backBR, backTR, backTL],
      normal: [-nx, 0, -nz],
      uvs: uvRect(len, h),
    },
    {
      vertices: [topFL, topFR, topBR, topBL],
      normal: [0, 1, 0],
      uvs: uvRect(len, wall.thickness),
    },
    {
      vertices: [startBF, startBB, startTB, startTF],
      normal: [-dir[0], 0, -dir[1]],
      uvs: uvRect(wall.thickness, h),
    },
    {
      vertices: [endBF, endBB, endTB, endTF],
      normal: [dir[0], 0, dir[1]],
      uvs: uvRect(wall.thickness, h),
    },
  ]

  return { quads }
}

// ---------------------------------------------------------------------------
// Room detection
// ---------------------------------------------------------------------------

/**
 * Detect closed rooms from a set of walls using a graph-based approach.
 * Returns Room objects with computed polygon points.
 */
export function detectRooms(walls: Wall[]): Room[] {
  if (walls.length < 3) return []

  // Build adjacency graph of endpoints
  const EPS = 5 // cm tolerance for endpoint matching

  interface Node {
    id: string
    point: [number, number]
    neighbors: string[]
  }

  const nodes = new Map<string, Node>()

  function nodeKey(p: [number, number]): string {
    // Round to grid to merge nearby endpoints
    return `${Math.round(p[0] / EPS) * EPS},${Math.round(p[1] / EPS) * EPS}`
  }

  function getOrCreateNode(p: [number, number]): string {
    const key = nodeKey(p)
    if (!nodes.has(key)) {
      nodes.set(key, { id: key, point: p, neighbors: [] })
    }
    return key
  }

  for (const wall of walls) {
    const startKey = getOrCreateNode(wall.start)
    const endKey = getOrCreateNode(wall.end)
    const startNode = nodes.get(startKey)!
    const endNode = nodes.get(endKey)!
    if (!startNode.neighbors.includes(endKey)) startNode.neighbors.push(endKey)
    if (!endNode.neighbors.includes(startKey)) endNode.neighbors.push(startKey)
  }

  // Find all simple cycles using DFS
  const rooms: Room[] = []
  const visited = new Set<string>()
  let roomCounter = 1

  function dfs(
    startId: string,
    currentId: string,
    path: string[],
    depth: number
  ): void {
    if (depth > 12) return // limit cycle length

    const node = nodes.get(currentId)
    if (!node) return

    for (const neighborId of node.neighbors) {
      if (neighborId === startId && path.length >= 3) {
        // Found a cycle
        const polygon = path.map((id) => nodes.get(id)!.point)
        // Calculate signed area to determine winding
        let area = 0
        for (let i = 0; i < polygon.length; i++) {
          const j = (i + 1) % polygon.length
          area += polygon[i][0] * polygon[j][1]
          area -= polygon[j][0] * polygon[i][1]
        }
        const signedArea = area / 2
        if (Math.abs(signedArea) > 100) { // ignore tiny cycles
          const canonicalKey = [...path].sort().join('|')
          if (!visited.has(canonicalKey)) {
            visited.add(canonicalKey)
            // Ensure CCW winding
            const ccwPolygon = signedArea < 0 ? [...polygon].reverse() : polygon
            rooms.push({
              id: `room-detected-${roomCounter++}`,
              name: `房間 ${roomCounter - 1}`,
              wallIds: [],
              floorMaterialId: null,
              ceilingMaterialId: null,
              ceilingHeight: 270,
              area: Math.abs(signedArea),
              polygon: ccwPolygon as [number, number][],
            })
          }
        }
        continue
      }
      if (!path.includes(neighborId)) {
        dfs(startId, neighborId, [...path, neighborId], depth + 1)
      }
    }
  }

  const nodeIds = Array.from(nodes.keys())
  for (const nodeId of nodeIds) {
    dfs(nodeId, nodeId, [nodeId], 0)
  }

  // Remove rooms that are fully contained within another room
  const filteredRooms = rooms.filter((room, i) => {
    if (!room.polygon || room.polygon.length < 3) return false
    const area = room.area || 0
    // Keep only smallest rooms (remove rooms that contain other rooms)
    for (let j = 0; j < rooms.length; j++) {
      if (i === j) continue
      const other = rooms[j]
      if (!other.polygon || !other.area) continue
      if (other.area < area * 0.8) {
        // Check if other is inside this room
        const testPoint = other.polygon[0]
        if (pointInPolygon(testPoint, room.polygon)) {
          return false
        }
      }
    }
    return true
  })

  return filteredRooms
}

function pointInPolygon(point: [number, number], polygon: [number, number][]): boolean {
  const [px, py] = point
  let inside = false
  for (let i = 0, j = polygon.length - 1; i < polygon.length; j = i++) {
    const [xi, yi] = polygon[i]
    const [xj, yj] = polygon[j]
    const intersect =
      yi > py !== yj > py &&
      px < ((xj - xi) * (py - yi)) / (yj - yi) + xi
    if (intersect) inside = !inside
  }
  return inside
}
