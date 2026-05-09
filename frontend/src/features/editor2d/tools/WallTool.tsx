import { useState, useCallback } from 'react'
import type React from 'react'
import { useFloorPlanStore } from '@/store/floorplanStore'
import { useHistoryStore } from '@/store/historyStore'
import { useSnap } from '../hooks/useSnap'
import { canvasToCm } from '@/lib/geometry'

interface WallToolResult {
  draftStart: [number, number] | null
  draftEnd: [number, number] | null
  reset: () => void
  onSvgClick: (e: React.MouseEvent<SVGSVGElement>) => void
  onSvgMouseMove: (e: React.MouseEvent<SVGSVGElement>) => void
}

/**
 * useWallTool – manages the two-click wall drawing workflow.
 * First click sets start point; second click finalises the wall,
 * then chains by using the end point as the new start.
 */
export function useWallTool(
  zoom: number,
  pan: [number, number],
  svgRef: React.RefObject<SVGSVGElement>,
): WallToolResult {
  const { plan, addWall } = useFloorPlanStore()
  const { pushSnapshot } = useHistoryStore()
  const gridSize = plan.meta.gridSize
  const { snapPoint } = useSnap(plan.walls, gridSize, zoom)

  const [draftStart, setDraftStart] = useState<[number, number] | null>(null)
  const [draftEnd, setDraftEnd] = useState<[number, number] | null>(null)

  /** Get the cm coordinate from a mouse event relative to the SVG element */
  const eventToCm = useCallback(
    (e: React.MouseEvent<SVGSVGElement>): [number, number] => {
      const rect = svgRef.current?.getBoundingClientRect()
      if (!rect) return [0, 0]
      const px: [number, number] = [e.clientX - rect.left, e.clientY - rect.top]
      const raw = canvasToCm(px, zoom, pan)
      return snapPoint(raw)
    },
    [svgRef, zoom, pan, snapPoint],
  )

  const onSvgMouseMove = useCallback(
    (e: React.MouseEvent<SVGSVGElement>) => {
      if (!draftStart) return
      setDraftEnd(eventToCm(e))
    },
    [draftStart, eventToCm],
  )

  const onSvgClick = useCallback(
    (e: React.MouseEvent<SVGSVGElement>) => {
      const pt = eventToCm(e)

      if (!draftStart) {
        // First click – set start point
        setDraftStart(pt)
        setDraftEnd(pt)
      } else {
        // Second click – create wall if long enough
        const dx = pt[0] - draftStart[0]
        const dy = pt[1] - draftStart[1]
        const len = Math.hypot(dx, dy)

        if (len >= 5) {
          // Snapshot before mutation
          pushSnapshot(useFloorPlanStore.getState().plan)
          addWall(draftStart, pt)
          // Chain: new start = end of just-drawn wall
          setDraftStart(pt)
          setDraftEnd(pt)
        }
      }
    },
    [draftStart, eventToCm, addWall, pushSnapshot],
  )

  const reset = useCallback(() => {
    setDraftStart(null)
    setDraftEnd(null)
  }, [])

  return { draftStart, draftEnd, reset, onSvgClick, onSvgMouseMove }
}
