import { create } from 'zustand'
import type { EditorTool, ViewMode } from '@/types/floorplan'

export interface BackgroundImage {
  url: string       // object URL
  opacity: number   // 0-1
  scale: number     // cm per pixel
  offsetX: number   // cm
  offsetY: number   // cm
}

interface UIState {
  activeTool: EditorTool
  viewMode: ViewMode
  selectedIds: string[]
  hoveredId: string | null
  zoom: number           // for 2D editor, 1 = 100%
  pan: [number, number]  // 2D editor offset in px
  showGrid: boolean
  showMeasurements: boolean
  showFurniture: boolean
  activePanel: 'catalog' | 'materials' | 'renders' | 'settings' | null
  isSaving: boolean
  lastSavedAt: Date | null
  backgroundImage: BackgroundImage | null

  setTool: (tool: EditorTool) => void
  setViewMode: (mode: ViewMode) => void
  select: (id: string, multi?: boolean) => void
  clearSelection: () => void
  setHovered: (id: string | null) => void
  setZoom: (zoom: number) => void
  setPan: (pan: [number, number]) => void
  toggleGrid: () => void
  toggleMeasurements: () => void
  toggleFurniture: () => void
  setActivePanel: (panel: UIState['activePanel']) => void
  setIsSaving: (saving: boolean) => void
  setLastSavedAt: (date: Date) => void
  setBackgroundImage: (img: BackgroundImage | null) => void
  updateBackgroundImage: (updates: Partial<BackgroundImage>) => void
}

export const useUIStore = create<UIState>((set, get) => ({
  activeTool: 'select',
  viewMode: '2d',
  selectedIds: [],
  hoveredId: null,
  zoom: 1,
  pan: [0, 0],
  showGrid: true,
  showMeasurements: true,
  showFurniture: true,
  activePanel: null,
  isSaving: false,
  lastSavedAt: null,
  backgroundImage: null,

  setTool: (tool) => set({ activeTool: tool }),

  setViewMode: (mode) => set({ viewMode: mode }),

  select: (id, multi = false) => {
    const { selectedIds } = get()
    if (multi) {
      if (selectedIds.includes(id)) {
        set({ selectedIds: selectedIds.filter((sid) => sid !== id) })
      } else {
        set({ selectedIds: [...selectedIds, id] })
      }
    } else {
      set({ selectedIds: [id] })
    }
  },

  clearSelection: () => set({ selectedIds: [] }),

  setHovered: (id) => set({ hoveredId: id }),

  setZoom: (zoom) => {
    const clamped = Math.max(0.1, Math.min(10, zoom))
    set({ zoom: clamped })
  },

  setPan: (pan) => set({ pan }),

  toggleGrid: () => set((state) => ({ showGrid: !state.showGrid })),

  toggleMeasurements: () =>
    set((state) => ({ showMeasurements: !state.showMeasurements })),

  toggleFurniture: () =>
    set((state) => ({ showFurniture: !state.showFurniture })),

  setActivePanel: (panel) => {
    const { activePanel } = get()
    // Toggle off if same panel clicked
    set({ activePanel: activePanel === panel ? null : panel })
  },

  setIsSaving: (saving) => set({ isSaving: saving }),

  setLastSavedAt: (date) => set({ lastSavedAt: date }),

  setBackgroundImage: (img) => set({ backgroundImage: img }),

  updateBackgroundImage: (updates) =>
    set((state) => ({
      backgroundImage: state.backgroundImage
        ? { ...state.backgroundImage, ...updates }
        : null,
    })),
}))
