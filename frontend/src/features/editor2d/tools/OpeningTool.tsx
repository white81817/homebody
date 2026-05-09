import { useState, useCallback } from 'react'
import type React from 'react'
import { useFloorPlanStore } from '@/store/floorplanStore'
import { useHistoryStore } from '@/store/historyStore'
import { canvasToCm, wallLength } from '@/lib/geometry'
import type { Opening } from '@/types/floorplan'

interface OpeningToolResult {
  hoveredWallId: string | null
  previewPosition: number | null  // 0..1 along hovered wall
  onWallClick: (wallId: string, e: React.MouseEvent, svgRef: React.RefObject<SVGSVGElement>) => void
  onWallMouseMove: (wallId: string, e: React.MouseEvent, svgRef: React.RefObject<SVGSVGElement>) => void
  onSvgMouseLeave: () => void
}

const DEFAULT_WIDTHS: Record<Opening['type'], number> = {
  door: 90,
  window: 120,
  archway: 150,
}

const DEFAULT_SILL_HEIGHTS: Record<Opening['type'], number> = {
  door: 0,
  window: 90,
  archway: 0,
}

const DEFAULT_HEIGHTS: Record<Opening['type'], number> = {
  door: 210,
  window: 120,
  archway: 240,
}

/**
 * useOpeningTool – manages hover preview and click-to-place for
 * doors, windows, and archways on walls.
 */
export function useOpeningTool(
  type: Opening['type'],
  zoom: number,
  pan: [number, number],
): OpeningToolResult {
  const { plan, addOpening } = useFloorPlanStore()
  const { pushSnapshot } = useHistoryStore()

  const [hoveredWallId, setHoveredWallId] = useState<string | null>(null)
  const [previewPosition, setPreviewPosition] = useState<number | null>(null)

  /** Project a screen-space event onto the closest point along a wall, return t in [0,1] */
  const getPositionOnWall = useCallback(
    (
      wallId: string,
      e: React.MouseEvent,
      svgRef: React.RefObject<SVGSVGElement>,
    ): number => {
      const wall = plan.walls.find((w) => w.id === wallId)
      if (!wall) return 0.5

      const rect = svgRef.current?.getBoundingClientRect()
      if (!rect) return 0.5

      const clickCm = canvasToCm(
        [e.clientX - rect.left, e.clientY - rect.top],
        zoom,
        pan,
      )

      const len = wallLength(wall)
      if (len === 0) return 0.5

      const dx = wall.end[0] - wall.start[0]
      const dy = wall.end[1] - wall.start[1]
      const t =
        ((clickCm[0] - wall.start[0]) * dx + (clickCm[1] - wall.start[1]) * dy) /
        (len * len)

      return Math.max(0.05, Math.min(0.95, t))
    },
    [plan.walls, zoom, pan],
  )

  const onWallMouseMove = useCallback(
    (wallId: string, e: React.MouseEvent, svgRef: React.RefObject<SVGSVGElement>) => {
      e.stopPropagation()
      setHoveredWallId(wallId)
      const t = getPositionOnWall(wallId, e, svgRef)
      setPreviewPosition(t)
    },
    [getPositionOnWall],
  )

  const onWallClick = useCallback(
    (wallId: string, e: React.MouseEvent, svgRef: React.RefObject<SVGSVGElement>) => {
      e.stopPropagation()
      const wall = plan.walls.find((w) => w.id === wallId)
      if (!wall) return

      const t = getPositionOnWall(wallId, e, svgRef)

      pushSnapshot(useFloorPlanStore.getState().plan)
      addOpening({
        wallId,
        type,
        position: t,
        width: DEFAULT_WIDTHS[type],
        height: DEFAULT_HEIGHTS[type],
        sillHeight: DEFAULT_SILL_HEIGHTS[type],
        modelId: null,
      })
    },
    [plan.walls, type, getPositionOnWall, addOpening, pushSnapshot],
  )

  const onSvgMouseLeave = useCallback(() => {
    setHoveredWallId(null)
    setPreviewPosition(null)
  }, [])

  return { hoveredWallId, previewPosition, onWallClick, onWallMouseMove, onSvgMouseLeave }
}
