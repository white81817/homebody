import React, { memo } from 'react'

interface GridLayerProps {
  gridSize: number      // cm per minor grid cell
  zoom: number
  pan: [number, number]
  viewWidth: number     // px
  viewHeight: number    // px
}

/**
 * GridLayer – renders a background grid with minor lines every gridSize cm
 * and major lines every 100 cm (1 m).
 *
 * We render lines in cm-space (no zoom/pan transform needed since the parent
 * SVG carries the viewBox). The lines are clipped to the visible viewport.
 */
const GridLayer = memo(function GridLayer({
  gridSize,
  zoom,
  pan,
  viewWidth,
  viewHeight,
}: GridLayerProps) {
  // Compute visible cm range
  const left = -pan[0] / zoom
  const top = -pan[1] / zoom
  const right = left + viewWidth / zoom
  const bottom = top + viewHeight / zoom

  const majorSize = 100 // cm per major grid line (1 metre)

  // Snap to grid boundaries
  const startX = Math.floor(left / gridSize) * gridSize
  const endX = Math.ceil(right / gridSize) * gridSize
  const startY = Math.floor(top / gridSize) * gridSize
  const endY = Math.ceil(bottom / gridSize) * gridSize

  const minorLines: React.ReactNode[] = []
  const majorLines: React.ReactNode[] = []

  for (let x = startX; x <= endX; x += gridSize) {
    const isMajor = Math.round(x) % majorSize === 0
    const line = (
      <line
        key={`vx${x}`}
        x1={x}
        y1={top}
        x2={x}
        y2={bottom}
        stroke={isMajor ? '#CBD5E1' : '#E2E8F0'}
        strokeWidth={isMajor ? 1 / zoom : 0.5 / zoom}
      />
    )
    if (isMajor) majorLines.push(line)
    else minorLines.push(line)
  }

  for (let y = startY; y <= endY; y += gridSize) {
    const isMajor = Math.round(y) % majorSize === 0
    const line = (
      <line
        key={`hy${y}`}
        x1={left}
        y1={y}
        x2={right}
        y2={y}
        stroke={isMajor ? '#CBD5E1' : '#E2E8F0'}
        strokeWidth={isMajor ? 1 / zoom : 0.5 / zoom}
      />
    )
    if (isMajor) majorLines.push(line)
    else minorLines.push(line)
  }

  // Origin cross
  const crossSize = 8 / zoom
  const origin = (
    <g key="origin">
      <line
        x1={-crossSize} y1={0} x2={crossSize} y2={0}
        stroke="#94A3B8" strokeWidth={1.5 / zoom}
      />
      <line
        x1={0} y1={-crossSize} x2={0} y2={crossSize}
        stroke="#94A3B8" strokeWidth={1.5 / zoom}
      />
    </g>
  )

  return (
    <g data-layer="grid" style={{ pointerEvents: 'none' }}>
      {minorLines}
      {majorLines}
      {origin}
    </g>
  )
})

export default GridLayer
