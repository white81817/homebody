import { create } from 'zustand'
import type { FloorPlan } from '@/types/floorplan'
import { useFloorPlanStore } from './floorplanStore'

const MAX_HISTORY = 50

interface HistoryState {
  past: FloorPlan[]
  future: FloorPlan[]
  canUndo: boolean
  canRedo: boolean

  pushSnapshot: (plan: FloorPlan) => void
  undo: () => void
  redo: () => void
  clear: () => void
}

export const useHistoryStore = create<HistoryState>((set, get) => ({
  past: [],
  future: [],
  canUndo: false,
  canRedo: false,

  pushSnapshot: (plan) => {
    set((state) => {
      // Deep-clone the plan to avoid mutating history
      const snapshot: FloorPlan = JSON.parse(JSON.stringify(plan))
      const newPast = [...state.past, snapshot]
      // Trim to MAX_HISTORY
      if (newPast.length > MAX_HISTORY) {
        newPast.splice(0, newPast.length - MAX_HISTORY)
      }
      return {
        past: newPast,
        future: [],          // clear redo stack on new action
        canUndo: newPast.length > 0,
        canRedo: false,
      }
    })
  },

  undo: () => {
    const { past, future } = get()
    if (past.length === 0) return

    const currentPlan = useFloorPlanStore.getState().plan
    const currentSnapshot: FloorPlan = JSON.parse(JSON.stringify(currentPlan))

    const previous = past[past.length - 1]
    const newPast = past.slice(0, past.length - 1)

    set({
      past: newPast,
      future: [currentSnapshot, ...future],
      canUndo: newPast.length > 0,
      canRedo: true,
    })

    // Restore plan in floorplanStore
    useFloorPlanStore.getState().loadPlan(previous)
  },

  redo: () => {
    const { past, future } = get()
    if (future.length === 0) return

    const currentPlan = useFloorPlanStore.getState().plan
    const currentSnapshot: FloorPlan = JSON.parse(JSON.stringify(currentPlan))

    const next = future[0]
    const newFuture = future.slice(1)

    set({
      past: [...past, currentSnapshot],
      future: newFuture,
      canUndo: true,
      canRedo: newFuture.length > 0,
    })

    // Restore plan in floorplanStore
    useFloorPlanStore.getState().loadPlan(next)
  },

  clear: () => {
    set({
      past: [],
      future: [],
      canUndo: false,
      canRedo: false,
    })
  },
}))
