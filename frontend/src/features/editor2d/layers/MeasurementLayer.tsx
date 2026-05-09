import React, { memo } from 'react'
import type { Wall } from '@/types/floorplan'
import { wallLength, wallAngle, wallNormal } from '@/lib/geometry'

interface MeasurementLayerProps {
  walls: Wall[]
  zoom: number
  showMeasurements: boolean
}

function formatLength(cm: number): string {
  if (cm >= 100) return `${(cm / 100).toFixed(2)} m`
  return `${Math.round(cm)} cm`
}

/**
 * MeasurementLayer – renders wall length labels parallel to the wall
 * centreline, offset to the outside of the wall normal.
 */
const MeasurementLayer = memo(function MeasurementLayer({
  walls,
  zoom,
  showMeasurements,
}: MeasurementLayerProps) {
  if (!showMeasurements) return null

  const labelOffset = 12 / zoom  // px converted to cm-space

  return (
    <g data-layer="measurements" style={{ pointerEvents: 'none' }}>
      {walls.map((wall) => {
        const len = wallLength(wall)
        if (len < 5) return null

        const angle = wallAngle(wall)  // radians
        const norm = wallNormal(wall)

        // Midpoint of centreline
        const mx = (wall.start[0] + wall.end[0]) / 2
        const my = (wall.start[1] + wall.end[1]) / 2

        // Offset outward along normal
        const lx = mx + norm[0] * (wall.thickness / 2 + labelOffset)
        const ly = my + norm[1] * (wall.thickness / 2 + labelOffset)

        const angleDeg = (angle * 180) / Math.PI

        const fontSize = Math.max(7, Math.min(14, 11 / zoom))
        const label = formatLength(len)
        const bgPad = fontSize * 0.25

        return (
          <g key={wall.id} transform={`translate(${lx}, ${ly}) rotate(${angleDeg})`}>
            {/* Background pill */}
            <rect
              x={-label.length * fontSize * 0.3 - bgPad}
              y={-fontSize * 0.7 - bgPad}
              width={label.length * fontSize * 0.6 + bgPad * 2}
              height={fontSize + bgPad * 2}
              rx={3 / zoom}
              fill="rgba(255,255,255,0.85)"
              stroke="#CBD5E1"
              strokeWidth={0.5 / zoom}
            />
            <text
              x={0}
              y={0}
              textAnchor="middle"
              dominantBaseline="middle"
              fontSize={fontSize}
              fill="#475569"
              fontFamily="system-ui, monospace, sans-serif"
              fontWeight="500"
              style={{ userSelect: 'none' }}
            >
              {label}
            </text>
          </g>
        )
      })}
    </g>
  )
})

export default MeasurementLayer
