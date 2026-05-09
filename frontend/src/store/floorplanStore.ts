import { create } from 'zustand'
import { immer } from 'zustand/middleware/immer'
import { subscribeWithSelector } from 'zustand/middleware'
import { v4 as uuidv4 } from 'uuid'
import type { FloorPlan, Wall, Opening, FurnitureItem } from '@/types/floorplan'

// ── Default plan ──────────────────────────────────────────────────────────────

const defaultPlan = (): FloorPlan => ({
  id: uuidv4(),
  version: 1,
  meta: {
    name: '未命名專案',
    unit: 'metric',
    gridSize: 10,
    createdAt: new Date().toISOString(),
    updatedAt: new Date().toISOString(),
  },
  walls: [],
  rooms: [],
  openings: [],
  furniture: [],
  materials: [],
})

// ── State interface ───────────────────────────────────────────────────────────

interface FloorPlanState {
  plan: FloorPlan
  isDirty: boolean

  // Wall actions
  addWall: (start: [number, number], end: [number, number]) => string
  updateWall: (id: string, updates: Partial<Wall>) => void
  deleteWall: (id: string) => void

  // Opening actions
  addOpening: (opening: Omit<Opening, 'id'>) => string
  updateOpening: (id: string, updates: Partial<Opening>) => void
  deleteOpening: (id: string) => void

  // Furniture actions
  addFurniture: (item: Omit<FurnitureItem, 'id'>) => string
  updateFurniture: (id: string, updates: Partial<FurnitureItem>) => void
  deleteFurniture: (id: string) => void
  moveFurniture: (id: string, position: [number, number]) => void
  rotateFurniture: (id: string, rotation: number) => void

  // Material actions
  assignMaterial: (
    targetId: string,
    targetSurface: 'wall' | 'floor' | 'ceiling',
    materialId: string,
  ) => void

  // Plan management
  loadPlan: (plan: FloorPlan) => void
  resetPlan: () => void
  markClean: () => void

  // Getters (computed)
  getWall: (id: string) => Wall | undefined
  getWallOpenings: (wallId: string) => Opening[]
  getFurniture: (id: string) => FurnitureItem | undefined
}

// ── Store ─────────────────────────────────────────────────────────────────────

export const useFloorPlanStore = create<FloorPlanState>()(
  subscribeWithSelector(
    immer((set, get) => ({
      plan: defaultPlan(),
      isDirty: false,

      // ── Wall actions ──────────────────────────────────────────────────────

      addWall: (start, end) => {
        const id = uuidv4()
        set((state) => {
          state.plan.walls.push({
            id,
            start,
            end,
            thickness: 15,
            height: 270,
            materialId: null,
          })
          state.plan.meta.updatedAt = new Date().toISOString()
          state.isDirty = true
        })
        return id
      },

      updateWall: (id, updates) => {
        set((state) => {
          const wall = state.plan.walls.find((w) => w.id === id)
          if (wall) {
            Object.assign(wall, updates)
            state.plan.meta.updatedAt = new Date().toISOString()
            state.isDirty = true
          }
        })
      },

      deleteWall: (id) => {
        set((state) => {
          state.plan.walls = state.plan.walls.filter((w) => w.id !== id)
          // Also remove openings that reference this wall
          state.plan.openings = state.plan.openings.filter((o) => o.wallId !== id)
          state.plan.meta.updatedAt = new Date().toISOString()
          state.isDirty = true
        })
      },

      // ── Opening actions ───────────────────────────────────────────────────

      addOpening: (opening) => {
        const id = uuidv4()
        set((state) => {
          state.plan.openings.push({ id, ...opening })
          state.plan.meta.updatedAt = new Date().toISOString()
          state.isDirty = true
        })
        return id
      },

      updateOpening: (id, updates) => {
        set((state) => {
          const opening = state.plan.openings.find((o) => o.id === id)
          if (opening) {
            Object.assign(opening, updates)
            state.plan.meta.updatedAt = new Date().toISOString()
            state.isDirty = true
          }
        })
      },

      deleteOpening: (id) => {
        set((state) => {
          state.plan.openings = state.plan.openings.filter((o) => o.id !== id)
          state.plan.meta.updatedAt = new Date().toISOString()
          state.isDirty = true
        })
      },

      // ── Furniture actions ─────────────────────────────────────────────────

      addFurniture: (item) => {
        const id = uuidv4()
        set((state) => {
          state.plan.furniture.push({ id, ...item })
          state.plan.meta.updatedAt = new Date().toISOString()
          state.isDirty = true
        })
        return id
      },

      updateFurniture: (id, updates) => {
        set((state) => {
          const item = state.plan.furniture.find((f) => f.id === id)
          if (item) {
            Object.assign(item, updates)
            state.plan.meta.updatedAt = new Date().toISOString()
            state.isDirty = true
          }
        })
      },

      deleteFurniture: (id) => {
        set((state) => {
          state.plan.furniture = state.plan.furniture.filter((f) => f.id !== id)
          state.plan.meta.updatedAt = new Date().toISOString()
          state.isDirty = true
        })
      },

      moveFurniture: (id, position) => {
        set((state) => {
          const item = state.plan.furniture.find((f) => f.id === id)
          if (item && !item.locked) {
            item.position = position
            state.plan.meta.updatedAt = new Date().toISOString()
            state.isDirty = true
          }
        })
      },

      rotateFurniture: (id, rotation) => {
        set((state) => {
          const item = state.plan.furniture.find((f) => f.id === id)
          if (item && !item.locked) {
            item.rotation = rotation
            state.plan.meta.updatedAt = new Date().toISOString()
            state.isDirty = true
          }
        })
      },

      // ── Material actions ──────────────────────────────────────────────────

      assignMaterial: (targetId, targetSurface, materialId) => {
        set((state) => {
          const existing = state.plan.materials.find(
            (m) => m.targetId === targetId && m.targetSurface === targetSurface,
          )
          if (existing) {
            existing.materialId = materialId
          } else {
            state.plan.materials.push({
              id: uuidv4(),
              targetId,
              targetSurface,
              materialId,
            })
          }
          state.plan.meta.updatedAt = new Date().toISOString()
          state.isDirty = true
        })
      },

      // ── Plan management ───────────────────────────────────────────────────

      loadPlan: (plan) => {
        set((state) => {
          state.plan = plan
          state.isDirty = false
        })
      },

      resetPlan: () => {
        set((state) => {
          state.plan = defaultPlan()
          state.isDirty = false
        })
      },

      markClean: () => {
        set((state) => {
          state.isDirty = false
        })
      },

      // ── Getters ───────────────────────────────────────────────────────────

      getWall: (id) => {
        return get().plan.walls.find((w) => w.id === id)
      },

      getWallOpenings: (wallId) => {
        return get().plan.openings.filter((o) => o.wallId === wallId)
      },

      getFurniture: (id) => {
        return get().plan.furniture.find((f) => f.id === id)
      },
    })),
  ),
)
