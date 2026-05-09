import React, { memo } from 'react'

interface DraftLayerProps {
  draftStart: [number, number] | null
  draftEnd: [number, number] | null
  zoom: number
}

/**
 * DraftLayer – shows the in-progress wall being drawn:
 * a dashed line from start to current mouse position,
 * with circles at start and end points.
 */
const DraftLayer = memo(function DraftLayer({
  draftStart,
  draftEnd,
  zoom,
}: DraftLayerProps) {
  if (!draftStart || !draftEnd) return null

  const strokeWidth = 2 / zoom
  const dotRadius = 4 / zoom
  const dashArray = `${6 / zoom},${3 / zoom}`

  const [sx, sy] = draftStart
  const [ex, ey] = draftEnd

  const len = Math.hypot(ex - sx, ey - sy)
  const fontSize = Math.max(7, Math.min(13, 11 / zoom))
  const midX = (sx + ex) / 2
  const midY = (sy + ey) / 2

  let label = ''
  if (len >= 1) {
    label = len >= 100 ? `${(len / 100).toFixed(2)} m` : `${Math.round(len)} cm`
  }

  return (
    <g data-layer="draft" style={{ pointerEvents: 'none' }}>
      {/* Draft line */}
      <line
        x1={sx} y1={sy}
        x2={ex} y2={ey}
        stroke="#3B82F6"
        strokeWidth={strokeWidth}
        strokeDasharray={dashArray}
        strokeLinecap="round"
      />

      {/* Start endpoint */}
      <circle cx={sx} cy={sy} r={dotRadius} fill="#3B82F6" />

      {/* End endpoint (cursor) */}
      <circle cx={ex} cy={ey} r={dotRadius} fill="white" stroke="#3B82F6" strokeWidth={strokeWidth} />
      <circle cx={ex} cy={ey} r={dotRadius * 0.4} fill="#3B82F6" />

      {/* Length label */}
      {label && (
        <g transform={`translate(${midX}, ${midY - 8 / zoom})`}>
          <rect
            x={-label.length * fontSize * 0.3 - 4 / zoom}
            y={-fontSize * 0.7 - 2 / zoom}
            width={label.length * fontSize * 0.6 + 8 / zoom}
            height={fontSize + 4 / zoom}
            rx={3 / zoom}
            fill="rgba(59,130,246,0.9)"
          />
          <text
            x={0}
            y={0}
            textAnchor="middle"
            dominantBaseline="middle"
            fontSize={fontSize}
            fill="white"
            fontFamily="system-ui, monospace, sans-serif"
            fontWeight="600"
          >
            {label}
          </text>
        </g>
      )}
    </g>
  )
})

export default DraftLayer
