import React, { memo, useCallback } from 'react'
import type { Wall } from '@/types/floorplan'

interface WallHandleLayerProps {
  walls: Wall[]
  selectedIds: string[]
  zoom: number
  onEndpointDragStart: (
    wallId: string,
    endpoint: 'start' | 'end',
    e: React.MouseEvent,
  ) => void
}

/**
 * Renders drag handles at the endpoints of selected walls.
 * Dragging a handle moves that wall endpoint.
 */
const WallHandleLayer = memo(function WallHandleLayer({
  walls,
  selectedIds,
  zoom,
  onEndpointDragStart,
}: WallHandleLayerProps) {
  const r = Math.max(3, 5 / zoom)
  const strokeW = 1.5 / zoom

  const selectedWalls = walls.filter((w) => selectedIds.includes(w.id))

  return (
    <g data-layer="wall-handles" style={{ pointerEvents: 'all' }}>
      {selectedWalls.map((wall) =>
        (['start', 'end'] as const).map((ep) => {
          const [px, py] = wall[ep]
          return (
            <circle
              key={`${wall.id}-${ep}`}
              cx={px}
              cy={py}
              r={r}
              fill="white"
              stroke="#3B82F6"
              strokeWidth={strokeW}
              style={{ cursor: 'grab' }}
              onMouseDown={(e) => {
                e.stopPropagation()
                onEndpointDragStart(wall.id, ep, e)
              }}
            />
          )
        }),
      )}
    </g>
  )
})

export default WallHandleLayer
