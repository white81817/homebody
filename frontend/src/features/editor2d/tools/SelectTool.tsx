import { useCallback, useRef } from 'react'
import type React from 'react'
import { useUIStore } from '@/store/uiStore'
import { useFloorPlanStore } from '@/store/floorplanStore'
import { useHistoryStore } from '@/store/historyStore'
import { canvasToCm } from '@/lib/geometry'

interface SelectToolResult {
  onElementClick: (id: string, e: React.MouseEvent) => void
  onFurnitureDragStart: (
    id: string,
    e: React.MouseEvent,
    svgRef: React.RefObject<SVGSVGElement>,
  ) => void
  onWallEndpointDragStart: (
    wallId: string,
    endpoint: 'start' | 'end',
    e: React.MouseEvent,
    svgRef: React.RefObject<SVGSVGElement>,
  ) => void
  onSvgClick: (e: React.MouseEvent<SVGSVGElement>) => void
}

/**
 * useSelectTool – handles selection and furniture dragging in the 2D editor.
 */
export function useSelectTool(
  zoom: number,
  pan: [number, number],
): SelectToolResult {
  const { select, clearSelection, selectedIds } = useUIStore()
  const { updateFurniture, updateWall } = useFloorPlanStore()
  const { pushSnapshot } = useHistoryStore()

  // Track drag state
  const dragging = useRef(false)
  const draggedId = useRef<string | null>(null)
  const dragStartCm = useRef<[number, number]>([0, 0])
  const dragStartPos = useRef<[number, number]>([0, 0])

  const onElementClick = useCallback(
    (id: string, e: React.MouseEvent) => {
      e.stopPropagation()
      select(id, e.shiftKey || e.metaKey)
    },
    [select],
  )

  const onSvgClick = useCallback(
    (e: React.MouseEvent<SVGSVGElement>) => {
      // Only clear if click landed directly on SVG (empty space)
      if (e.target === e.currentTarget) {
        clearSelection()
      }
    },
    [clearSelection],
  )

  const onFurnitureDragStart = useCallback(
    (
      id: string,
      e: React.MouseEvent,
      svgRef: React.RefObject<SVGSVGElement>,
    ) => {
      e.preventDefault()
      e.stopPropagation()

      const furniture = useFloorPlanStore.getState().plan.furniture.find((f) => f.id === id)
      if (!furniture || furniture.locked) return

      // Ensure the item is selected
      if (!selectedIds.includes(id)) {
        select(id)
      }

      dragging.current = true
      draggedId.current = id
      dragStartPos.current = [...furniture.position] as [number, number]

      const rect = svgRef.current?.getBoundingClientRect()
      if (rect) {
        dragStartCm.current = canvasToCm(
          [e.clientX - rect.left, e.clientY - rect.top],
          zoom,
          pan,
        )
      }

      // Push snapshot before starting drag
      pushSnapshot(useFloorPlanStore.getState().plan)

      const onMouseMove = (me: MouseEvent) => {
        if (!dragging.current || !draggedId.current) return
        const rect2 = svgRef.current?.getBoundingClientRect()
        if (!rect2) return
        const currentCm = canvasToCm(
          [me.clientX - rect2.left, me.clientY - rect2.top],
          zoom,
          pan,
        )
        const dx = currentCm[0] - dragStartCm.current[0]
        const dy = currentCm[1] - dragStartCm.current[1]
        const newPos: [number, number] = [
          dragStartPos.current[0] + dx,
          dragStartPos.current[1] + dy,
        ]
        updateFurniture(draggedId.current, { position: newPos })
      }

      const onMouseUp = () => {
        dragging.current = false
        draggedId.current = null
        window.removeEventListener('mousemove', onMouseMove)
        window.removeEventListener('mouseup', onMouseUp)
      }

      window.addEventListener('mousemove', onMouseMove)
      window.addEventListener('mouseup', onMouseUp)
    },
    [zoom, pan, select, selectedIds, updateFurniture, pushSnapshot],
  )

  const onWallEndpointDragStart = useCallback(
    (
      wallId: string,
      endpoint: 'start' | 'end',
      e: React.MouseEvent,
      svgRef: React.RefObject<SVGSVGElement>,
    ) => {
      e.preventDefault()
      e.stopPropagation()

      pushSnapshot(useFloorPlanStore.getState().plan)

      const EPS = 5 // cm tolerance for shared vertex detection
      const walls = useFloorPlanStore.getState().plan.walls
      const draggedWall = walls.find((w) => w.id === wallId)
      if (!draggedWall) return
      const originPt = draggedWall[endpoint]

      // Find all wall endpoints that coincide with the dragged point
      // e.g. other walls whose start or end snaps to the same corner
      const sharedEndpoints: Array<{ id: string; ep: 'start' | 'end' }> = []
      for (const w of walls) {
        for (const ep of ['start', 'end'] as const) {
          const pt = w[ep]
          const dx = pt[0] - originPt[0]
          const dy = pt[1] - originPt[1]
          if (Math.sqrt(dx * dx + dy * dy) < EPS) {
            sharedEndpoints.push({ id: w.id, ep })
          }
        }
      }

      const getPos = (me: MouseEvent): [number, number] => {
        const rect = svgRef.current?.getBoundingClientRect()
        if (!rect) return [0, 0]
        return canvasToCm([me.clientX - rect.left, me.clientY - rect.top], zoom, pan)
      }

      const onMouseMove = (me: MouseEvent) => {
        const pos = getPos(me)
        for (const { id, ep } of sharedEndpoints) {
          updateWall(id, { [ep]: pos })
        }
      }

      const onMouseUp = () => {
        window.removeEventListener('mousemove', onMouseMove)
        window.removeEventListener('mouseup', onMouseUp)
      }

      window.addEventListener('mousemove', onMouseMove)
      window.addEventListener('mouseup', onMouseUp)
    },
    [zoom, pan, updateWall, pushSnapshot],
  )

  return { onElementClick, onFurnitureDragStart, onWallEndpointDragStart, onSvgClick }
}
